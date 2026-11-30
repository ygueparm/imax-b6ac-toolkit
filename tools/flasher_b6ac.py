#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Flasheur APROM pour SkyRC iMAX B6AC V2 — protocole DFU EXACT (capture usbmon §14.17).

Séquence (confirmée par sniff de l'updater officiel) :
  1. START   : SetFeature [33][00 00][taille u32 BE][00]["id#vid_0e6a&pid_030b&mi_00"+pad]
  2. DONNÉES : SetFeature × N — chunks de 64 o, payload PUR (sans report ID)
  3. FIN     : SetFeature [22 00 00 00 00 00 02 00] + zéros
  4. VERIFY  : GET_REPORT 0xA1/0x01/0x0300 → [chk_hi chk_lo] = somme 16 bits de l'image
  5. 'D'     : SetFeature [44] + zéros → reboot APROM

Entrée en mode ISP : CMD 0x88 via le pont SiLabs (client_b6ac.py --usb-update),
ou menu "SYSTEM UPDATE" → ré-énumération en 0E6A:030B.

Sécurité :
  - par défaut --dry-run (aucune écriture)
  - --flash exige --yes
  - si le checksum renvoyé diverge → NE PAS rebooter, rester en ISP et retenter

Usage :
    python3 flasher_b6ac.py --info                  # attend le device ISP + test canal
    python3 flasher_b6ac.py --dry-run               # plan sans écriture
    python3 flasher_b6ac.py --flash --yes           # flash réel + vérification
    python3 flasher_b6ac.py --reset-ap              # envoyer 'D'
"""
import argparse
import ctypes as ct
import sys
import time

VID_ISP, PID_ISP = 0x0E6A, 0x030B
DEFAULT_IMAGE = "B6AC_V2_firmware_V1.13_APROM.bin"
IFACE = 0
EP_IN = 0x81
FEATURE_WVALUE = 0x0300


class LibUSB:
    """Accès libusb-1.0 en ctypes avec prototypes complets."""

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
        """SetFeature (HidD = ctrl 0x21/0x09, wValue=0x0300). Retourne octets envoyés."""
        buf = ct.create_string_buffer(bytes(data), len(data))
        r = self.dl.lib.libusb_control_transfer(self.h, 0x21, 0x09, FEATURE_WVALUE,
                                                IFACE, buf, len(data), timeout)
        if r < 0:
            raise OSError(f"set_feature {self.dl.err(r)}")
        return r

    def get_feature(self, length=64, timeout=2000):
        """GET_REPORT via 0xA1 (destinataire INTERFACE — le 0x81 stall !)."""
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
        print(f"* attente du mode ISP (0x{VID_ISP:04X}:0x{PID_ISP:04X}) — CMD 0x88 ou menu SYSTEM UPDATE…")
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
    ap.add_argument("--info", action="store_true", help="attend le device ISP et teste le canal")
    ap.add_argument("--dry-run", action="store_true", help="plan sans écriture")
    ap.add_argument("--flash", action="store_true", help="flash réel")
    ap.add_argument("--yes", action="store_true", help="confirme le flash réel")
    ap.add_argument("--reset-ap", action="store_true", help="envoie 'D' (reboot APROM)")
    ap.add_argument("--wait", type=int, default=120, help="timeout d'attente du mode ISP (s)")
    args = ap.parse_args()

    devlib = LibUSB()

    if args.reset_ap:
        h = wait_isp(devlib, 10, verbose=False)
        if not h:
            sys.exit("device ISP 0E6A:030B absent")
        isp = ISPDevice(devlib, h)
        n = isp.set_feature(bytes([0x44]) + b"\x00" * 63)
        print(f"✓ 'D' envoyé ({n} o) → reboot APROM")
        isp.close()
        devlib.close()
        return

    h = wait_isp(devlib, args.wait)
    if not h:
        sys.exit("✗ mode ISP non détecté (0E6A:030B absent)")
    isp = ISPDevice(devlib, h)
    print(f"✓ chargeur en mode ISP détecté (0x{VID_ISP:04X}:0x{PID_ISP:04X})")
    # stabilisation façon DFU.dll : 3 × 2 s après l'apparition du device (§14.14)
    for i in range(3):
        print(f"  stabilisation {i+1}/3…", end="", flush=True)
        time.sleep(2)
    print(" ✓")

    if args.info:
        try:
            n = isp.set_feature(bytes([0x01]) + b"\x00" * 63)
            print(f"  SetFeature OK ({n} o)")
        except OSError as e:
            print(f"  ✗ SetFeature KO: {e}")
        print(f"* canal DFU prêt — réponses par GET_REPORT 0xA1 / EP 0x{EP_IN:02X}")
        isp.close()
        devlib.close()
        return

    image = open(args.image, "rb").read()
    size, chk = len(image), byte_sum16(image)
    print(f"* image {args.image}: {size} o, somme 16 bits = 0x{chk:04X}")
    if size == 0 or size > 65536:
        sys.exit("✗ taille d'image invalide (0 < size <= 65536)")

    nchunks = (size + 63) // 64
    print(f"=== plan : START(0x33,{size}) + {nchunks} chunks de 64 o + FIN(0x22) + GET_REPORT verify")
    if not args.flash:
        print("* --dry-run : rien d'écrit (ajoutez --flash --yes pour flasher)")
        isp.close()
        devlib.close()
        return
    if not args.yes:
        sys.exit("✗ --flash exige --yes")

    t0 = time.time()
    # 1) START — format EXACT DFU.dll (capture binaire §18.7) :
    #    [33][00 00][taille u32 BE][00] + chemin d'interface Windows tronqué à 64 o :
    #    "id#vid_0e6a&pid_030b&mi_00#512&0000&0&0&0#{4d1e55b2-f16f-11cf-88cb-001111000030}"
    #    (le GUID = GUID_DEVINTERFACE_HID standard ; le LDROM le compare !)
    full_path = b"id#vid_0e6a&pid_030b&mi_00#512&0000&0&0&0#{4d1e55b2-f16f-11cf-88cb-001111000030}"
    start = bytes([0x33, 0x00, 0x00]) + size.to_bytes(4, "big") + bytes([0x00]) + full_path
    start = start[:64].ljust(64, b"\x00")
    n = 0
    for attempt in range(1):   # PAS de retry : un START dupliqué empoisonne la session
        # (DFU.dll ne réussit que sa session à START unique ; le LDROM traite le 1er
        # START même s'il a timeout → un 2e START corrompt l'état)
        try:
            n = isp.set_feature(start, timeout=5000)
            print(f"✓ START envoyé ({n} o) — taille {size} = 0x{size:06X}" +
                  (f" (essai {attempt+1})" if attempt else ""))
            break
        except OSError as e:
            print(f"  START essai {attempt+1}: {e} — un seul essai, abandon")
    if not n:
        print("✗ START refusé — NE PAS rebooter ; attendre plus longtemps et retenter")
        isp.close()
        devlib.close()
        return
    time.sleep(0.05)

    # 2) DONNÉES — chunks de 64 o, payload PUR (sans report ID)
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
    print(f"✓ {nchunks} chunks envoyés")

    # 3) FIN — EXACTEMENT comme DFU.dll (capture §14.17): les 32 octets visibles
    #    du buffer (le LDROM echo le buffer dans la réponse GET_REPORT — le contenu
    #    après l'opcode pourrait compter pour le déclenchement du verify)
    time.sleep(0.05)
    fin_exact = bytes.fromhex(
        "22 00 00 00 00 00 02 00"
        "05 c3 f0 12 e3 af 22 12 e3 af"
        "7f 03 02 df ef 75 c4 80 75 c3"
        "50 22 12 16".replace(" ", ""))
    fin_exact = fin_exact.ljust(64, b"\x00")
    isp.set_feature(fin_exact)
    print("✓ FIN envoyé (contenu exact capturé) — vérification (GET_REPORT 0xA1)…")
    time.sleep(0.3)

    # 4) VERIFY — GET_REPORT 0xA1 : [chk_hi chk_lo][00 03][00 00 40 00][…]
    rep = isp.get_feature(64, 2000) or isp.interrupt_in(1500)
    if not rep or len(rep) < 2:
        print("✗ pas de réponse de vérification — NE PAS rebooter, retenter en ISP")
        isp.close()
        devlib.close()
        return
    rx = (rep[0] << 8) | rep[1]
    print(f"* réponse LDROM: {rep[:16].hex(' ')} — checksum lu = 0x{rx:04X}")
    if rx == chk:
        print(f"\n✓✓ FLASH VÉRIFIÉ — {size} o, somme 0x{chk:04X} confirmée par le LDROM "
              f"({time.time()-t0:.1f}s)")
        print("* reboot APROM: python3 flasher_b6ac.py --reset-ap")
    else:
        print(f"\n✗ SOMME DIFFÉRENTE (attendu 0x{chk:04X}, lu 0x{rx:04X}) — "
              "NE PAS rebooter, retenter en ISP")
    isp.close()
    devlib.close()


if __name__ == "__main__":
    main()
