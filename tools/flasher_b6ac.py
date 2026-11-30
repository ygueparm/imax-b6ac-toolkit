#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
APROM flasher for the SkyRC iMAX B6AC V2 — EXACT DFU protocol (usbmon capture §14.17).

Sequence (confirmed by sniffing the official updater):
  1. START   : SetFeature [33][00 00][size u32 BE][00]["id#vid_0e6a&pid_030b&mi_00"+pad]
  2. DATA    : SetFeature × N — 64-byte chunks, PURE payload (no report ID)
  3. FIN     : SetFeature [22 00 00 00 00 00 02 00] + zeros
  4. VERIFY  : GET_REPORT 0xA1/0x01/0x0300 → [chk_hi chk_lo] = 16-bit sum of the image
  5. 'D'     : SetFeature [44] + zeros → APROM reboot

Entering ISP mode: CMD 0x88 via the SiLabs bridge (client_b6ac.py --usb-update),
or the "SYSTEM UPDATE" menu → re-enumeration as 0E6A:030B.

Safety:
  - --dry-run by default (no writes)
  - --flash requires --yes
  - if the returned checksum diverges → DO NOT reboot, stay in ISP and retry

Usage:
    python3 flasher_b6ac.py --info                  # wait for the ISP device + test channel
    python3 flasher_b6ac.py --dry-run               # plan without writing
    python3 flasher_b6ac.py --flash --yes           # real flash + verification
    python3 flasher_b6ac.py --reset-ap              # send 'D'
"""
import argparse
import ctypes as ct
import sys
import time

from i18n import setup, T
setup()

VID_ISP, PID_ISP = 0x0E6A, 0x030B
DEFAULT_IMAGE = "B6AC_V2_firmware_V1.13_APROM.bin"
IFACE = 0
EP_IN = 0x81
FEATURE_WVALUE = 0x0300


class LibUSB:
    """libusb-1.0 access in ctypes with complete prototypes."""

    def __init__(self):
        self.lib = ct.CDLL("libusb-1.0.so.0")
        l = self.lib
        l.libusb_init.argtypes = [ct.POINTER(ct.c_void_p)]
        l.libusb_open_device_with_vid_pid.argtypes = [ct.c_void_p, ct.c_uint16, ct.c_uint16]
        l.libusb_open_device_with_vid_pid.restype = ct.c_void_p
        l.libusb_kernel_driver_active.argtypes = [ct.c_void_p, ct.c_int]
        l.libusb_detach_kernel_driver.argtypes = [ct.c_void_p, ct.c_int]
        l.libusb_attach_kernel_driver.argtypes = [ct.c_void_p, ct.c_int]
        l.libusb_claim_interface.argtypes = [ct.c_void_p, ct.c_int]
        l.libusb_release_interface.argtypes = [ct.c_void_p, ct.c_int]
        l.libusb_control_transfer.argtypes = [ct.c_void_p, ct.c_uint8, ct.c_uint8,
                                              ct.c_uint16, ct.c_uint16, ct.c_void_p,
                                              ct.c_uint16, ct.c_uint32]
        l.libusb_control_transfer.restype = ct.c_int
        l.libusb_interrupt_transfer.argtypes = [ct.c_void_p, ct.c_uint8, ct.c_void_p,
                                                ct.c_int, ct.POINTER(ct.c_int), ct.c_uint32]
        l.libusb_interrupt_transfer.restype = ct.c_int
        l.libusb_error_name.argtypes = [ct.c_int]
        l.libusb_error_name.restype = ct.c_char_p
        l.libusb_init(ct.byref(self.ctx)) if hasattr(self, "ctx") else None
        self.ctx = ct.c_void_p()
        if l.libusb_init(ct.byref(self.ctx)) != 0:
            raise OSError("libusb_init")

    def err(self, r):
        return self.lib.libusb_error_name(r).decode()

    def open_vid_pid(self, vid, pid):
        h = self.lib.libusb_open_device_with_vid_pid(self.ctx, vid, pid)
        return ct.c_void_p(h) if h else None

    def close(self):
        self.lib.libusb_exit(self.ctx)


class ISPDevice:
    def __init__(self, devlib, handle):
        self.dl = devlib
        self.h = handle
        self.reattach = 0
        if devlib.lib.libusb_kernel_driver_active(handle, IFACE) == 1:
            devlib.lib.libusb_detach_kernel_driver(handle, IFACE)
            self.reattach = 1
        r = devlib.lib.libusb_claim_interface(handle, IFACE)
        if r != 0:
            raise OSError(f"claim_interface {r} ({devlib.err(r)})")

    def set_feature(self, data, timeout=2000):
        """SetFeature (HidD = ctrl 0x21/0x09, wValue=0x0300). Returns bytes sent."""
        buf = ct.create_string_buffer(bytes(data), len(data))
        r = self.dl.lib.libusb_control_transfer(self.h, 0x21, 0x09, FEATURE_WVALUE,
                                                IFACE, buf, len(data), timeout)
        if r < 0:
            raise OSError(f"set_feature {self.dl.err(r)}")
        return r

    def get_feature(self, length=64, timeout=2000):
        """GET_REPORT via 0xA1 (INTERFACE recipient — 0x81 stalls!)."""
        buf = ct.create_string_buffer(length)
        r = self.dl.lib.libusb_control_transfer(self.h, 0xA1, 0x01, FEATURE_WVALUE,
                                                IFACE, buf, length, timeout)
        if r < 0:
            return None
        return buf.raw[:r]

    def interrupt_in(self, timeout=1500):
        buf = ct.create_string_buffer(64)
        n = ct.c_int()
        r = self.dl.lib.libusb_interrupt_transfer(self.h, EP_IN, buf, 64,
                                                  ct.byref(n), timeout)
        return buf.raw[:n.value] if r == 0 else None

    def close(self):
        self.dl.lib.libusb_release_interface(self.h, IFACE)
        if self.reattach:
            self.dl.lib.libusb_attach_kernel_driver(self.h, IFACE)
        self.dl.lib.libusb_close(self.h)


def byte_sum16(data):
    return sum(data) & 0xFFFF


def wait_isp(devlib, timeout_s, verbose=True):
    if verbose:
        print(T("* waiting for ISP mode (0x{vid:04X}:0x{pid:04X}) — CMD 0x88 or "
                "SYSTEM UPDATE menu…", vid=VID_ISP, pid=PID_ISP))
    t0 = time.time()
    while time.time() - t0 < timeout_s:
        h = devlib.open_vid_pid(VID_ISP, PID_ISP)
        if h:
            return h
        time.sleep(0.5)
    return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--image", default=DEFAULT_IMAGE)
    ap.add_argument("--info", action="store_true",
                    help=T("wait for the ISP device and test the channel"))
    ap.add_argument("--dry-run", action="store_true", help=T("plan without writing"))
    ap.add_argument("--flash", action="store_true", help=T("real flash"))
    ap.add_argument("--yes", action="store_true", help=T("confirm the real flash"))
    ap.add_argument("--reset-ap", action="store_true", help=T("send 'D' (reboot APROM)"))
    ap.add_argument("--wait", type=int, default=120,
                    help=T("ISP mode wait timeout (s)"))
    args = ap.parse_args()

    devlib = LibUSB()

    if args.reset_ap:
        h = wait_isp(devlib, 10, verbose=False)
        if not h:
            sys.exit(T("ISP device 0E6A:030B not present"))
        isp = ISPDevice(devlib, h)
        n = isp.set_feature(bytes([0x44]) + b"\x00" * 63)
        print(T("✓ 'D' sent ({n} bytes) → reboot APROM", n=n))
        isp.close()
        devlib.close()
        return

    h = wait_isp(devlib, args.wait)
    if not h:
        sys.exit(T("✗ ISP mode not detected (0E6A:030B not present)"))
    isp = ISPDevice(devlib, h)
    print(T("✓ charger detected in ISP mode (0x{vid:04X}:0x{pid:04X})",
            vid=VID_ISP, pid=PID_ISP))
    # stabilization the DFU.dll way: 3 × 2 s after the device appears (§14.14)
    for i in range(3):
        print(T("  stabilizing {i}/3…", i=i + 1), end="", flush=True)
        time.sleep(2)
    print(" ✓")

    if args.info:
        try:
            n = isp.set_feature(bytes([0x01]) + b"\x00" * 63)
            print(T("  SetFeature OK ({n} bytes)", n=n))
        except OSError as e:
            print(f"  ✗ SetFeature KO: {e}")
        print(T("* DFU channel ready — replies via GET_REPORT 0xA1 / EP 0x{ep:02X}",
                ep=EP_IN))
        isp.close()
        devlib.close()
        return

    image = open(args.image, "rb").read()
    size, chk = len(image), byte_sum16(image)
    print(T("* image {img}: {n} bytes, 16-bit sum = 0x{chk:04X}",
            img=args.image, n=size, chk=chk))
    if size == 0 or size > 65536:
        sys.exit(T("✗ invalid image size (0 < size <= 65536)"))

    nchunks = (size + 63) // 64
    print(T("=== plan: START(0x33,{size}) + {n} chunks of 64 bytes + FIN(0x22) + "
            "GET_REPORT verify", size=size, n=nchunks))
    if not args.flash:
        print(T("* --dry-run: nothing written (add --flash --yes to flash)"))
        isp.close()
        devlib.close()
        return
    if not args.yes:
        sys.exit(T("✗ --flash requires --yes"))

    t0 = time.time()
    # 1) START — EXACT DFU.dll format (binary capture §18.7):
    #    [33][00 00][size u32 BE][00] + Windows interface path truncated to 64 bytes:
    #    "id#vid_0e6a&pid_030b&mi_00#512&0000&0&0&0#{4d1e55b2-f16f-11cf-88cb-001111000030}"
    #    (the GUID = standard GUID_DEVINTERFACE_HID; the LDROM compares it!)
    full_path = b"id#vid_0e6a&pid_030b&mi_00#512&0000&0&0&0#{4d1e55b2-f16f-11cf-88cb-001111000030}"
    start = bytes([0x33, 0x00, 0x00]) + size.to_bytes(4, "big") + bytes([0x00]) + full_path
    start = start[:64].ljust(64, b"\x00")
    n = 0
    for attempt in range(1):   # NO retry: a duplicated START poisons the session
        # (DFU.dll only succeeds on its single-START session; the LDROM processes
        # the 1st START even if it timed out → a 2nd START corrupts the state)
        try:
            n = isp.set_feature(start, timeout=5000)
            print(T("✓ START sent ({n} bytes) — size {size} = 0x{size:06X}",
                    n=n, size=size) + (T(" (attempt {k})", k=attempt + 1) if attempt else ""))
            break
        except OSError as e:
            print(T("  START attempt {k}: {e} — single attempt only, aborting",
                    k=attempt + 1, e=e))
    if not n:
        print(T("✗ START rejected — DO NOT reboot; wait longer and re-run"))
        isp.close()
        devlib.close()
        return
    time.sleep(0.05)

    # 2) DATA — 64-byte chunks, PURE payload (no report ID)
    sent = 0
    while sent < size:
        block = image[sent:sent + 64].ljust(64, b"\x00")
        isp.set_feature(block)
        sent += 64
        if sent % (64 * 16) == 0 or sent >= size:
            shown = min(sent, size)
            print(f"\r  {shown}/{size} ({shown*100//size}%) — {time.time()-t0:5.1f}s",
                  end="", flush=True)
    print()
    print(T("✓ {n} chunks sent", n=nchunks))

    # 3) FIN — EXACTLY like DFU.dll (capture §14.17): the 32 visible bytes
    #    of the buffer (the LDROM echoes the buffer in the GET_REPORT reply — the
    #    content after the opcode might count for triggering the verify)
    time.sleep(0.05)
    fin_exact = bytes.fromhex(
        "22 00 00 00 00 00 02 00"
        "05 c3 f0 12 e3 af 22 12 e3 af"
        "7f 03 02 df ef 75 c4 80 75 c3"
        "50 22 12 16".replace(" ", ""))
    fin_exact = fin_exact.ljust(64, b"\x00")
    isp.set_feature(fin_exact)
    print(T("✓ FIN sent — verifying (GET_REPORT 0xA1)…"))
    time.sleep(0.3)

    # 4) VERIFY — GET_REPORT 0xA1: [chk_hi chk_lo][00 03][00 00 40 00][…]
    rep = isp.get_feature(64, 2000) or isp.interrupt_in(1500)
    if not rep or len(rep) < 2:
        print(T("✗ no verification reply — DO NOT reboot, retry in ISP"))
        isp.close()
        devlib.close()
        return
    rx = (rep[0] << 8) | rep[1]
    print(T("* LDROM reply: {hex} — checksum read = 0x{rx:04X}",
            hex=rep[:16].hex(' '), rx=rx))
    if rx == chk:
        print(T("\n✓✓ FLASH VERIFIED — {n} bytes, sum 0x{chk:04X} confirmed by the LDROM "
                "({t:.1f}s)", n=size, chk=chk, t=time.time()-t0))
        print("* reboot APROM: python3 flasher_b6ac.py --reset-ap")
    else:
        print(T("\n✗ SUM MISMATCH (expected 0x{chk:04X}, read 0x{rx:04X}) — "
                "DO NOT reboot, retry in ISP", chk=chk, rx=rx))
    isp.close()
    devlib.close()


if __name__ == "__main__":
    main()
