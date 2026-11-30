#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
SkyRC iMAX B6AC V2 firmware update in ONE command, with safety checks.

Usage:
    python3 firmware_update.py -i newfirmware.bin          # checks + confirmation
    python3 firmware_update.py -i newfirmware.bin --yes    # no confirmation

Checks BEFORE anything is sent:
  - file exists and is not empty
  - size ≤ 65536 (64 KB APROM)
  - valid reset vector at 0x0000 (1st byte = LJMP 0x02) — else REFUSED (--force)
  - display: size, reset vector target, 16-bit sum, diff vs the stock V1.13

Automatic sequence afterwards:
  1. CMD 0x88 → ISP mode (via the SiLabs bridge)
  2. stabilization wait (~10 s)
  3. START + chunks + FIN (exact DFU protocol, NO START retry)
  4. verification: 16-bit sum returned by the LDROM
  5. 'D' → APROM reboot + health check (poll)

On failed verification: the charger STAYS in ISP (no reboot) —
re-run the command as-is after a few seconds.
"""
import argparse
import sys
import time

from i18n import setup, T
setup()

SPIN = ["-", "\\", "|", "/"]
BAR_W = 40


def spinner_wait(seconds, label):
    """Small - | / spinner during a wait of `seconds`."""
    t0 = time.time()
    i = 0
    while time.time() - t0 < seconds:
        sys.stdout.write(f"\r  {label} {SPIN[i % 4]}")
        sys.stdout.flush()
        time.sleep(0.15)
        i += 1
    sys.stdout.write("\r" + " " * (len(label) + 12) + "\r")
    sys.stdout.flush()


def wait_isp_spin(dl, timeout, label=None):
    """wait_isp with a spinner."""
    label = label or T("waiting for ISP mode")
    t0 = time.time()
    i = 0
    while time.time() - t0 < timeout:
        h = dl.open_vid_pid(VID_ISP, PID_ISP)
        if h:
            sys.stdout.write("\r" + " " * (len(label) + 12) + "\r")
            sys.stdout.flush()
            return h
        sys.stdout.write(f"\r  {label} {SPIN[i % 4]}")
        sys.stdout.flush()
        time.sleep(0.15)
        i += 1
    sys.stdout.write("\r" + " " * (len(label) + 12) + "\r")
    sys.stdout.flush()
    return None

# reuse the existing building blocks
from client_b6ac import LibUSBHID, send_usb_update
from flasher_b6ac import (LibUSB, ISPDevice, wait_isp, byte_sum16,
                          VID_ISP, PID_ISP)

ORIGINAL = "B6AC_V2_firmware_V1.13_APROM.bin"


def check_file(path, force):
    """Safety checks. Returns the image or exits."""
    try:
        image = open(path, "rb").read()
    except OSError as e:
        sys.exit(T("✗ cannot read {path}: {e}", path=path, e=e))

    print(T("* file: {path}", path=path))
    if not image:
        sys.exit(T("✗ empty file"))

    # size
    print(T("* size: {n} bytes", n=len(image)))
    if len(image) > 65536:
        sys.exit(T("✗ size > 65536 (64 KB APROM) — REFUSED"))
    if len(image) == 58418:
        print(T("  ↳ standard V1.13 size ✓"))
    else:
        print(T("  ⚠ unusual size (standard = 58418 bytes)"))

    # reset vector
    if len(image) >= 3:
        op = image[0]
        tgt = (image[1] << 8) | image[2]
        print(f"* reset vector @0x0000 : {'LJMP' if op == 0x02 else f'0x{op:02X} (?)'} "
              f"→ 0x{tgt:04X}")
        if op != 0x02 and not force:
            sys.exit(T("✗ first byte is not an LJMP (0x02) — probably not a valid image. "
                       "Use --force to override."))
        if not (0x0003 <= tgt <= 0xFFFD) and not force:
            sys.exit(T("✗ reset vector target outside code range — REFUSED. "
                       "Use --force to override."))

    # sum
    print(T("* 16-bit sum: 0x{s:04X}", s=byte_sum16(image)))

    # diff vs stock
    try:
        orig = open(ORIGINAL, "rb").read()
        if len(orig) == len(image):
            nd = sum(1 for i in range(len(image)) if image[i] != orig[i])
            print(T("* diff vs stock V1.13: {n} bytes changed", n=nd))
        else:
            print(T("* diff vs stock: different sizes ({a} vs {b})",
                    a=len(orig), b=len(image)))
    except OSError:
        pass

    return image


def enter_isp():
    """CMD 0x88 via the SiLabs bridge (normal mode → ISP)."""
    print(T("\n[1/5] entering ISP mode (CMD 0x88)…"))
    try:
        dev = LibUSBHID()
    except OSError as e:
        print(T("  ⚠ SiLabs bridge unavailable ({e}) — the charger may already be "
                "in ISP, continuing", e=e))
        return
    send_usb_update(dev)
    dev.close()


def flash(image, wait):
    """START + chunks + FIN + verification. Returns True if verified."""
    print(T("[3/5] waiting for ISP mode (0x{vid:04X}:0x{pid:04X})…",
            vid=VID_ISP, pid=PID_ISP))
    dl = LibUSB()
    h = wait_isp_spin(dl, 60)
    if not h:
        print(T("✗ ISP mode not detected — replug/power the charger and re-run"))
        dl.close()
        return False
    isp = ISPDevice(dl, h)
    print(T("  ✓ ISP detected — stabilizing…"))
    time.sleep(2)
    size, chk = len(image), byte_sum16(image)

    # START (exact format, NO retry)
    path = b"id#vid_0e6a&pid_030b&mi_00#512&0000&0&0&0#{4d1e55b2-f16f-11cf-88cb-001111000030}"
    start = bytes([0x33, 0, 0]) + size.to_bytes(4, "big") + bytes([0]) + path
    start = start[:64].ljust(64, b"\x00")
    try:
        isp.set_feature(start, timeout=5000)
        print(T("  ✓ START sent (size {n})", n=size))
    except OSError as e:
        print(T("  ✗ START rejected ({e}) — the LDROM is not ready; re-run the command "
                "as-is in ~15 s (never retry the START alone)", e=e))
        isp.close()
        dl.close()
        return False
    time.sleep(0.05)

    # pure 64-byte chunks + progress bar
    t0 = time.time()
    for off in range(0, size, 64):
        isp.set_feature(image[off:off + 64].ljust(64, b"\x00"))
        done = min(off + 64, size)
        pct = done * 100 // size
        filled = pct * BAR_W // 100
        bar = "#" * filled + "." * (BAR_W - filled)
        sys.stdout.write(f"\r  [{bar}] {pct:3d}%")
        sys.stdout.flush()
    print(T("  ✓ {n} chunks sent ({t:.1f}s)", n=(size + 63) // 64, t=time.time()-t0))

    # FIN
    time.sleep(0.05)
    isp.set_feature(bytes([0x22, 0, 0, 0, 0, 0, 0x02, 0]) + b"\x00" * 56)
    print(T("  ✓ FIN sent — verifying…"))
    time.sleep(0.3)

    rep = isp.get_feature(64, 2000) or isp.interrupt_in(1500)
    if not rep or len(rep) < 2:
        print(T("✗ no verification reply — the charger stays in ISP, re-run"))
        isp.close()
        dl.close()
        return False
    rx = (rep[0] << 8) | rep[1]
    print(T("  * LDROM reply: checksum = 0x{rx:04X} (expected 0x{chk:04X})",
            rx=rx, chk=chk))
    ok = (rx == chk)
    isp.close()
    dl.close()
    return ok


def reset_ap():
    print(T("[4/5] reboot APROM ('D')…"))
    dl = LibUSB()
    h = wait_isp_spin(dl, 15, label=T("waiting for ISP (reboot)"))
    if not h:
        print(T("  ⚠ ISP device gone (already rebooted?)"))
        dl.close()
        return
    isp = ISPDevice(dl, h)
    isp.set_feature(bytes([0x44]) + b"\x00" * 63)
    print(T("  ✓ 'D' sent"))
    isp.close()
    dl.close()


def health_check():
    print(T("[5/5] health check…"))
    for _ in range(12):
        try:
            dev = LibUSBHID()
            break
        except OSError:
            for _k in range(13):
                sys.stdout.write(f"\r  {T('waiting for charger')} {SPIN[_k % 4]}")
                sys.stdout.flush()
                time.sleep(0.15)
    else:
        print(T("  ⚠ SiLabs bridge did not reappear — check the charger manually"))
        return
    from client_b6ac import build_poll, checksum_reply, parse_devinfo, CMD_DEVINFO
    dev.write(build_poll(CMD_DEVINFO))
    rep = dev.read(timeout=1500)
    if rep and checksum_reply(rep)[0] and rep[2] == CMD_DEVINFO:
        info = parse_devinfo(rep)
        print(T("  ✓ charger alive: CoreType {core}, raw {raw}",
                core=info['core'], raw=info['raw11_20']))
    else:
        print(T("  ⚠ no reply — re-check in a few seconds"))
    dev.close()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("-i", "--image", required=True, help=T("firmware file (.bin)"))
    ap.add_argument("-y", "--yes", action="store_true", help=T("no confirmation"))
    ap.add_argument("--force", action="store_true",
                    help=T("skip reset vector checks"))
    ap.add_argument("--wait", type=int, default=12,
                    help=T("wait after entering ISP (s, default 12)"))
    ap.add_argument("--no-reset", action="store_true",
                    help=T("do not reboot the APROM"))
    args = ap.parse_args()

    image = check_file(args.image, args.force)

    if not args.yes:
        print()
        ans = input(T("Flash {img} ({n} bytes) ? [y/N] ",
                      img=args.image, n=len(image)))
        if ans.lower() not in ("y", "yes"):
            sys.exit(T("canceled"))

    enter_isp()
    print(T("[2/5] LDROM stabilization ({s} s)…", s=args.wait))
    spinner_wait(args.wait, T("stabilizing"))

    ok = flash(image, args.wait)
    if not ok:
        print(T("\n✗ FLASH NOT VERIFIED — the charger STAYS in ISP mode."))
        print(T("  → re-run the command as-is in 10-30 s (no reboot, no power-cycle)"))
        sys.exit(1)

    print(T("\n✓✓ FLASH VERIFIED — sum 0x%04X confirmed by the LDROM")
          % byte_sum16(image))
    if not args.no_reset:
        reset_ap()
        time.sleep(8)
        health_check()
    else:
        print(T("* --no-reset: the charger stays in ISP"))
    print(T("\n* done"))


if __name__ == "__main__":
    main()
