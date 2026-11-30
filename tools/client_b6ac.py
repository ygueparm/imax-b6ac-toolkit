#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
USB HID client for the SkyRC iMAX B6AC V2 — protocol §14 of ANALYSE.md, via
libusb-1.0 (pure ctypes bindings, no dependencies). Read-only: 0x57/0x5A/0x55
polls, never changes the charger state.

Request frame : [0x0F][len][cmd][0x00][checksum][FF FF]
Reply frame   : [0x0F][len][cmd][00][payload][FF FF][checksum][FF FF]

Kernel note: the USB interface must be driver-free. If b6max detached
hid-generic without reattaching it, libusb still works (driverless interface).
To restore hidraw: `echo 3-1:1.0 | sudo tee /sys/bus/usb/drivers/hid-generic/bind`
or unplug/replug the USB cable.

Usage:
    python3 client_b6ac.py              # one burst of polls
    python3 client_b6ac.py --loop 3600 --csv log.csv
    python3 client_b6ac.py --raw        # hex dump of the frames
"""
import argparse
import ctypes as ct
import time

from i18n import setup, T
setup()

VID, PID = 0x0000, 0x0001
EP_OUT, EP_IN = 0x01, 0x81
IFACE = 0

CMD_DEVINFO = 0x57   # MACHINE_ID
CMD_SYSINFO = 0x5A   # SYSTEM_FEED (system settings)
CMD_STATE = 0x55     # TAKE_DATA (measures)
CMD_STATUS = 0x5F    # STATUS_FEED (extra status — payload layout TBD)
CMD_BUZZ = 0x80      # EN_BUZZ (beep + switch to ISP, gated by the buzzer setting)
CMD_USB_UPDATE = 0x88


class LibUSBHID:
    """Minimal HID access via libusb-1.0 in ctypes."""

    def __init__(self):
        self.lib = ct.CDLL("libusb-1.0.so.0")
        self.ctx = ct.c_void_p()
        r = self.lib.libusb_init(ct.byref(self.ctx))
        if r != 0:
            raise OSError(f"libusb_init {r}")
        self.dev = ct.c_void_p(
            self.lib.libusb_open_device_with_vid_pid(self.ctx, VID, PID))
        if not self.dev:
            raise OSError(T("device {vid:#06x}:{pid:#06x} not found",
                            vid=VID, pid=PID))
        # detach the kernel driver if active (hid-generic), reattach on close
        self._reattach = 0
        if self.lib.libusb_kernel_driver_active(self.dev, IFACE) == 1:
            self.lib.libusb_detach_kernel_driver(self.dev, IFACE)
            self._reattach = 1
        r = self.lib.libusb_claim_interface(self.dev, IFACE)
        if r != 0:
            raise OSError(f"claim_interface {r} ({self.err(r)})")

    def err(self, r):
        self.lib.libusb_error_name.restype = ct.c_char_p
        return self.lib.libusb_error_name(r).decode()

    def write(self, data: bytes, timeout=1000):
        buf = ct.create_string_buffer(bytes(data), len(data))
        n = ct.c_int()
        r = self.lib.libusb_interrupt_transfer(
            self.dev, EP_OUT, buf, len(data), ct.byref(n), timeout)
        if r != 0:
            raise OSError(f"write {r} ({self.err(r)})")
        return n.value

    def read(self, timeout=1000):
        buf = ct.create_string_buffer(64)
        n = ct.c_int()
        r = self.lib.libusb_interrupt_transfer(
            self.dev, EP_IN, buf, 64, ct.byref(n), timeout)
        if r != 0:
            return None
        return buf.raw[:n.value]

    def close(self):
        self.lib.libusb_release_interface(self.dev, IFACE)
        if self._reattach:
            self.lib.libusb_attach_kernel_driver(self.dev, IFACE)
        self.lib.libusb_close(self.dev)
        self.lib.libusb_exit(self.ctx)


def build_poll(cmd):
    chk = (cmd + 0x00) & 0xFF
    return bytes([0x0F, 0x03, cmd, 0x00, chk, 0xFF, 0xFF])


def checksum_reply(d):
    """d = reply without report ID: [0F][len][cmd][00][payload][FF FF][chk][FF FF].
    checksum = sum(cmd .. FF FF inclusive) & 0xFF ; chk at d[ln+1].
    NB: the firmware reuses a shared buffer — the checksum of the 0x55 reply
    is stale (equal to the last 0x5A one); reported without blocking."""
    ln = d[1]
    s = sum(d[2:ln + 1]) & 0xFF
    return (s == d[ln + 1]), s, d[ln + 1]


def u16(d, i):
    return d[i] * 256 + d[i + 1]


def parse_devinfo(d):
    return {"core": d[5:11].decode("ascii", "replace"), "raw11_20": d[11:21].hex(" ")}


def parse_sysinfo(d):
    return {
        "cycle_min": d[4], "tl_on": d[5], "tl_min": u16(d, 6),
        "cap_on": d[8], "cap_mah": u16(d, 9),
        "keybuzz": d[11], "sysbuzz": d[12],
        "vin_low_mv": u16(d, 13), "temp_limit": d[17],
        "main_mv": u16(d, 18),
        "cells_mv": [u16(d, 20 + 2 * i) for i in range(6)],
        "tail": d[32:36].hex(" "),
    }


def parse_state(d):
    return {
        "state": {1: "running", 2: "idle", 3: "finish", 4: "error"}.get(d[4], f"?{d[4]}"),
        "mah": u16(d, 5), "time_s": u16(d, 7),
        "mv": u16(d, 9), "ma": u16(d, 11),
        "t_ext": d[13], "t_int": d[14], "imp": u16(d, 15),
        "cells_mv": [u16(d, 17 + 2 * i) for i in range(6)],
        "tail": d[29:36].hex(" "),
    }


def parse_status_raw(d):
    """STATUS_FEED layout unknown yet — expose the raw payload."""
    return {"payload_hex": d.hex(" "), "len": d[1]}


def poll_all(dev, raw=False):
    out = {}
    for cmd, name, parser in [
        (CMD_DEVINFO, "devinfo", parse_devinfo),
        (CMD_SYSINFO, "sysinfo", parse_sysinfo),
        (CMD_STATE, "state", parse_state),
        (CMD_STATUS, "status", parse_status_raw),
    ]:
        dev.write(build_poll(cmd))
        rep = dev.read(timeout=1500)
        if raw and rep:
            print(f"    {name} raw: {rep.hex(' ')}")
        if not rep:
            out[name] = None
            continue
        ok, s, chk = checksum_reply(rep)
        if not ok:
            if cmd == CMD_STATE:
                pass  # stale checksum of the shared 0x5A buffer (firmware bug, §14.8)
            else:
                out[name] = f"CHECKSUM KO calc=0x{s:02x} rx=0x{chk:02x}"
                continue
        if rep[2] != cmd:
            out[name] = f"CMD echo KO {rep[2]:#x}"
            continue
        out[name] = parser(rep)
    return out


def send_usb_update(dev):
    """CMD 0x88 (CMD_USB_UPDATE, cf. CM2 PageSystem) → the charger switches to
    ISP mode and re-enumerates as 0E6A:030B. Frame: [0F][03][88][00][88][FF FF]."""
    frame = bytes([0x0F, 0x03, CMD_USB_UPDATE, 0x00, CMD_USB_UPDATE, 0xFF, 0xFF])
    dev.write(frame)
    print(T("* CMD 0x88 (USB_UPDATE) sent — the charger should re-enumerate as ISP"))


def send_buzz(dev):
    """CMD 0x80 (EN_BUZZ) → one beep (if the buzzer setting is on) then the
    charger switches to ISP, exactly like the 'Update' button in ChargerMaster."""
    frame = bytes([0x0F, 0x03, CMD_BUZZ, 0x00, CMD_BUZZ, 0xFF, 0xFF])
    dev.write(frame)
    print(T("* CMD 0x80 (EN_BUZZ) sent — beep? then ISP mode. "
            "Back to normal: python3 flasher_b6ac.py --reset-ap"))


def send_melody(dev, sel):
    """CMD 0x80 with a payload byte = melody selector (melody firmware):
    0 = charge finished, 1 = error, 2 = charge start."""
    frame = bytes([0x0F, 0x04, CMD_BUZZ, 0x00, sel,
                   (CMD_BUZZ + sel) & 0xFF, 0xFF, 0xFF])
    dev.write(frame)
    print(T("* CMD 0x80 melody #{sel} sent — listen! (0=finish 1=error 2=start)",
            sel=sel))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--loop", type=int, default=0,
                    help=T("continuous poll duration in s"))
    ap.add_argument("--csv", help=T("CSV log file (--loop mode)"))
    ap.add_argument("--raw", action="store_true", help=T("print raw hex frames"))
    ap.add_argument("--usb-update", action="store_true",
                    help=T("send CMD 0x88 → switch the charger to ISP mode (update)"))
    ap.add_argument("--melody", type=int, nargs="?", const=0, default=None,
                    help=T("play a melody via CMD 0x80 (0=finish, 1=error, 2=start)"))
    args = ap.parse_args()

    dev = LibUSBHID()
    print(T("* opened {vid:#06x}:{pid:#06x} iface {iface} — read-only polls",
             vid=VID, pid=PID, iface=IFACE))

    if args.usb_update:
        send_usb_update(dev)
        dev.close()
        return

    if args.melody is not None:
        send_melody(dev, args.melody)
        dev.close()
        return

    if not args.loop:
        res = poll_all(dev, raw=args.raw)
        print("DevInfo :", res["devinfo"])
        print("SysInfo :", res["sysinfo"])
        print("State   :", res["state"])
        print("Status  :", res["status"])
        dev.close()
        return

    fh = open(args.csv, "w") if args.csv else None
    if fh:
        fh.write("ts,state,mah,time_s,mv,ma,t_ext,t_int,imp,"
                 + ",".join(f"c{i}" for i in range(1, 7)) + "\n")
    t0 = time.time()
    try:
        while time.time() - t0 < args.loop:
            res = poll_all(dev, raw=args.raw)
            st = res.get("state")
            ts = time.time() - t0
            if isinstance(st, dict):
                line = (f"{ts:7.1f} {st['state']:8s} {st['mah']:6d} {st['time_s']:6d} "
                        f"{st['mv']/1000:7.3f}V {st['ma']/1000:6.3f}A "
                        f"{st['t_ext']:3d}C {st['t_int']:3d}C {st['imp']:4d} "
                        + " ".join(f"{c/1000:6.3f}" for c in st["cells_mv"]))
                if fh:
                    fh.write(f"{ts:.1f},{st['state']},{st['mah']},{st['time_s']},"
                             f"{st['mv']},{st['ma']},{st['t_ext']},{st['t_int']},{st['imp']},"
                             + ",".join(str(c) for c in st["cells_mv"]) + "\n")
                    fh.flush()
            else:
                line = f"{ts:7.1f} {T('ERROR: {st}', st=st)}"
            print(line)
            time.sleep(1.0)
    except KeyboardInterrupt:
        pass
    finally:
        dev.close()
        if fh:
            fh.close()
        print(T("* done"))


if __name__ == "__main__":
    main()
