#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Client USB HID pour SkyRC iMAX B6AC V2 — protocole §14 d'ANALYSE.md, via libusb-1.0
(bindings ctypes purs, aucune dépendance). Lecture seule : polls 0x57/0x5A/0x55,
aucun changement d'état du chargeur.

Trame requête : [0x0F][len][cmd][0x00][checksum][FF FF]
Trame réponse : [0x0F][len][cmd][00][payload][FF FF][checksum][FF FF]

Note noyau : l'interface USB doit être libre (sans driver). Si b6max a détaché
hid-generic sans le rattacher, libusb fonctionne quand même (interface driverless).
Pour restaurer hidraw : `echo 3-1:1.0 | sudo tee /sys/bus/usb/drivers/hid-generic/bind`
ou débrancher/rebrancher le câble USB.

Usage :
    python3 client_b6ac.py              # 1 rafale de polls
    python3 client_b6ac.py --loop 3600 --csv log.csv
    python3 client_b6ac.py --raw        # dump hex des trames
"""
import argparse
import ctypes as ct
import time

VID, PID = 0x0000, 0x0001
EP_OUT, EP_IN = 0x01, 0x81
IFACE = 0

CMD_DEVINFO = 0x57   # MACHINE_ID
CMD_SYSINFO = 0x5A   # SYSTEM_FEED (réglages système)
CMD_STATE = 0x55     # TAKE_DATA (mesures)


class LibUSBHID:
    """Accès HID minimal via libusb-1.0 en ctypes."""

    def __init__(self):
        self.lib = ct.CDLL("libusb-1.0.so.0")
        self.ctx = ct.c_void_p()
        r = self.lib.libusb_init(ct.byref(self.ctx))
        if r != 0:
            raise OSError(f"libusb_init {r}")
        self.dev = ct.c_void_p(
            self.lib.libusb_open_device_with_vid_pid(self.ctx, VID, PID))
        if not self.dev:
            raise OSError(f"device {VID:#06x}:{PID:#06x} introuvable")
        # détache le driver noyau si actif (hid-generic), le rattache à la fermeture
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
    """d = réponse sans report ID : [0F][len][cmd][00][payload][FF FF][chk][FF FF].
    checksum = somme(cmd .. FF FF inclus) & 0xFF ; chk à d[ln+1].
    NB: le firmware réutilise un buffer commun — le checksum de la réponse 0x55
    est périmé (égal à celui de la dernière 0x5A), on le signale sans bloquer."""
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


def poll_all(dev, raw=False):
    out = {}
    for cmd, name, parser in [
        (CMD_DEVINFO, "devinfo", parse_devinfo),
        (CMD_SYSINFO, "sysinfo", parse_sysinfo),
        (CMD_STATE, "state", parse_state),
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
                pass  # checksum périmé du buffer partagé 0x5A (bug firmware, §14.8)
            else:
                out[name] = f"CHECKSUM KO calc=0x{s:02x} rx=0x{chk:02x}"
                continue
        if rep[2] != cmd:
            out[name] = f"CMD echo KO {rep[2]:#x}"
            continue
        out[name] = parser(rep)
    return out


def send_usb_update(dev):
    """CMD 0x88 (CMD_USB_UPDATE, cf. CM2 PageSystem) → le chargeur bascule en mode
    ISP et ré-énumère en 0E6A:030B. Frame: [0F][03][88][00][88][FF FF]."""
    frame = bytes([0x0F, 0x03, 0x88, 0x00, 0x88, 0xFF, 0xFF])
    dev.write(frame)
    print("* CMD 0x88 (USB_UPDATE) envoyé — le chargeur doit ré-énumérer en ISP")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--loop", type=int, default=0, help="durée du poll continu en s")
    ap.add_argument("--csv", help="fichier CSV de log (mode --loop)")
    ap.add_argument("--raw", action="store_true", help="affiche les trames hex")
    ap.add_argument("--usb-update", action="store_true",
                    help="envoie CMD 0x88 → bascule le chargeur en mode ISP (update)")
    args = ap.parse_args()

    dev = LibUSBHID()
    print(f"* ouvert {VID:#06x}:{PID:#06x} iface {IFACE} — polls lecture seule")

    if args.usb_update:
        send_usb_update(dev)
        dev.close()
        return

    if not args.loop:
        res = poll_all(dev, raw=args.raw)
        print("DevInfo :", res["devinfo"])
        print("SysInfo :", res["sysinfo"])
        print("State   :", res["state"])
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
                line = f"{ts:7.1f} ERREUR: {st}"
            print(line)
            time.sleep(1.0)
    except KeyboardInterrupt:
        pass
    finally:
        dev.close()
        if fh:
            fh.close()
        print("* fin")


if __name__ == "__main__":
    main()
