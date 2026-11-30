#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Mise à jour firmware SkyRC iMAX B6AC V2 en UNE commande, avec contrôles de sécurité.

Usage :
    python3 firmware_update.py -i lenouveau.bin          # contrôles + confirmation
    python3 firmware_update.py -i lenouveau.bin --yes    # sans confirmation

Contrôles AVANT tout envoi :
  - fichier existe et n'est pas vide
  - taille ≤ 65536 (APROM 64 Ko)
  - reset vector valide en 0x0000 (1er octet = LJMP 0x02) — sinon REFUS (--force)
  - affichage : taille, cible du reset vector, somme 16 bits, diff vs l'original V1.13

Déroulement automatique ensuite :
  1. CMD 0x88 → mode ISP (via le pont SiLabs)
  2. attente de stabilisation (~10 s)
  3. START + chunks + FIN (protocole DFU exact, PAS de retry START)
  4. vérification : somme 16 bits renvoyée par le LDROM
  5. 'D' → reboot APROM + contrôle de santé (poll)

En cas de vérification négative : le chargeur RESTE en ISP (pas de reboot) —
relancer la commande telle quelle après quelques secondes.
"""
import argparse
import sys
import time

SPIN = ["-", "\\", "|", "/"]
BAR_W = 40


def spinner_wait(seconds, label):
    """Petite roue - | / (caractères alternés) pendant une attente de `seconds`."""
    t0 = time.time()
    i = 0
    while time.time() - t0 < seconds:
        sys.stdout.write(f"\r  {label} {SPIN[i % 4]}")
        sys.stdout.flush()
        time.sleep(0.15)
        i += 1
    sys.stdout.write("\r" + " " * (len(label) + 12) + "\r")
    sys.stdout.flush()


def wait_isp_spin(dl, timeout, label="attente du mode ISP"):
    """wait_isp avec spinner."""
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

# réutilisation des briques existantes
from client_b6ac import LibUSBHID, send_usb_update
from flasher_b6ac import (LibUSB, ISPDevice, wait_isp, byte_sum16,
                          VID_ISP, PID_ISP)

ORIGINAL = "B6AC_V2_firmware_V1.13_APROM.bin"


def check_file(path, force):
    """Contrôles de sécurité. Retourne l'image ou quitte."""
    try:
        image = open(path, "rb").read()
    except OSError as e:
        sys.exit(f"✗ impossible de lire {path} : {e}")

    print(f"* fichier : {path}")
    if not image:
        sys.exit("✗ fichier vide")

    # taille
    print(f"* taille  : {len(image)} o")
    if len(image) > 65536:
        sys.exit("✗ taille > 65536 (APROM 64 Ko) — REFUS")
    if len(image) == 58418:
        print("  ↳ taille standard V1.13 ✓")
    else:
        print(f"  ⚠ taille inhabituelle (standard = 58418 o)")

    # reset vector
    if len(image) >= 3:
        op = image[0]
        tgt = (image[1] << 8) | image[2]
        print(f"* reset vector @0x0000 : {'LJMP' if op == 0x02 else f'0x{op:02X} (?)'} "
              f"→ 0x{tgt:04X}")
        if op != 0x02 and not force:
            sys.exit("✗ le 1er octet n'est pas un LJMP (0x02) — image probablement "
                     "invalide. --force pour ignorer.")
        if not (0x0003 <= tgt <= 0xFFFD) and not force:
            sys.exit("✗ cible du reset vector hors plage code — REFUS. --force pour ignorer.")

    # somme
    print(f"* somme 16 bits : 0x{byte_sum16(image):04X}")

    # diff vs original
    try:
        orig = open(ORIGINAL, "rb").read()
        if len(orig) == len(image):
            nd = sum(1 for i in range(len(image)) if image[i] != orig[i])
            print(f"* diff vs V1.13 original : {nd} octets modifiés")
        else:
            print(f"* diff vs original : tailles différentes ({len(orig)} vs {len(image)})")
    except OSError:
        pass

    return image


def enter_isp():
    """CMD 0x88 via le pont SiLabs (mode normal → ISP)."""
    print("\n[1/5] entrée en mode ISP (CMD 0x88)…")
    try:
        dev = LibUSBHID()
    except OSError as e:
        print(f"  ⚠ pont SiLabs indisponible ({e}) — le chargeur est peut-être déjà "
              f"en ISP, on continue")
        return
    send_usb_update(dev)
    dev.close()


def flash(image, wait):
    """START + chunks + FIN + vérification. Retourne True si vérifié."""
    print(f"[3/5] recherche du mode ISP (0x{VID_ISP:04X}:0x{PID_ISP:04X})…")
    dl = LibUSB()
    h = wait_isp_spin(dl, 60)
    if not h:
        print("✗ mode ISP non détecté — rebrancher/allumer le chargeur et relancer")
        dl.close()
        return False
    isp = ISPDevice(dl, h)
    print(f"  ✓ ISP détecté — stabilisation…")
    time.sleep(2)
    size, chk = len(image), byte_sum16(image)

    # START (format exact, PAS de retry)
    path = b"id#vid_0e6a&pid_030b&mi_00#512&0000&0&0&0#{4d1e55b2-f16f-11cf-88cb-001111000030}"
    start = bytes([0x33, 0, 0]) + size.to_bytes(4, "big") + bytes([0]) + path
    start = start[:64].ljust(64, b"\x00")
    try:
        isp.set_feature(start, timeout=5000)
        print(f"  ✓ START envoyé (taille {size})")
    except OSError as e:
        print(f"  ✗ START refusé ({e}) — le LDROM n'est pas prêt ; relancer la commande"
              f" telle quelle dans ~15 s (ne PAS retenter le START seul)")
        isp.close()
        dl.close()
        return False
    time.sleep(0.05)

    # chunks 64 o purs + barre de progression
    t0 = time.time()
    for off in range(0, size, 64):
        isp.set_feature(image[off:off + 64].ljust(64, b"\x00"))
        done = min(off + 64, size)
        pct = done * 100 // size
        filled = pct * BAR_W // 100
        bar = "#" * filled + "." * (BAR_W - filled)
        sys.stdout.write(f"\r  [{bar}] {pct:3d}%")
        sys.stdout.flush()
    print(f"  ✓ { (size + 63) // 64 } chunks ({time.time()-t0:.1f}s)")

    # FIN
    time.sleep(0.05)
    isp.set_feature(bytes([0x22, 0, 0, 0, 0, 0, 0x02, 0]) + b"\x00" * 56)
    print("  ✓ FIN envoyé — vérification…")
    time.sleep(0.3)

    rep = isp.get_feature(64, 2000) or isp.interrupt_in(1500)
    if not rep or len(rep) < 2:
        print("✗ pas de réponse de vérification — le chargeur reste en ISP, relancer")
        isp.close()
        dl.close()
        return False
    rx = (rep[0] << 8) | rep[1]
    print(f"  * réponse LDROM : checksum = 0x{rx:04X} (attendu 0x{chk:04X})")
    ok = (rx == chk)
    isp.close()
    dl.close()
    return ok


def reset_ap():
    print("[4/5] reboot APROM ('D')…")
    dl = LibUSB()
    h = wait_isp_spin(dl, 15, label="recherche ISP (reboot)")
    if not h:
        print("  ⚠ device ISP absent (déjà rebooté ?)")
        dl.close()
        return
    isp = ISPDevice(dl, h)
    isp.set_feature(bytes([0x44]) + b"\x00" * 63)
    print("  ✓ 'D' envoyé")
    isp.close()
    dl.close()


def health_check():
    print("[5/5] contrôle de santé…")
    for _ in range(12):
        try:
            dev = LibUSBHID()
            break
        except OSError:
            for _k in range(13):
                sys.stdout.write(f"\r  attente du chargeur {SPIN[_k % 4]}")
                sys.stdout.flush()
                time.sleep(0.15)
    else:
        print("  ⚠ pont SiLabs non réapparu — vérifier le chargeur manuellement")
        return
    from client_b6ac import build_poll, checksum_reply, parse_devinfo, CMD_DEVINFO
    dev.write(build_poll(CMD_DEVINFO))
    rep = dev.read(timeout=1500)
    if rep and checksum_reply(rep)[0] and rep[2] == CMD_DEVINFO:
        info = parse_devinfo(rep)
        print(f"  ✓ chargeur vivant : CoreType {info['core']}, raw {info['raw11_20']}")
    else:
        print("  ⚠ pas de réponse — re-vérifier dans quelques secondes")
    dev.close()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("-i", "--image", required=True, help="fichier firmware (.bin)")
    ap.add_argument("-y", "--yes", action="store_true", help="sans confirmation")
    ap.add_argument("--force", action="store_true",
                    help="ignorer les contrôles de reset vector")
    ap.add_argument("--wait", type=int, default=12,
                    help="attente après l'entrée ISP (s, défaut 12)")
    ap.add_argument("--no-reset", action="store_true", help="ne pas rebooter l'APROM")
    args = ap.parse_args()

    image = check_file(args.image, args.force)

    if not args.yes:
        print()
        ans = input(f"Flasher {args.image} ({len(image)} o) ? [o/N] ")
        if ans.lower() not in ("o", "y", "oui", "yes"):
            sys.exit("annulé")

    enter_isp()
    print(f"[2/5] stabilisation du LDROM ({args.wait} s)…")
    spinner_wait(args.wait, "stabilisation")

    ok = flash(image, args.wait)
    if not ok:
        print("\n✗ FLASH NON VÉRIFIÉ — le chargeur RESTE en mode ISP.")
        print("  → relancer la commande telle quelle dans 10-30 s (pas de reboot, pas de coupure)")
        sys.exit(1)

    print("\n✓✓ FLASH VÉRIFIÉ — somme 0x%04X confirmée par le LDROM" % byte_sum16(image))
    if not args.no_reset:
        reset_ap()
        time.sleep(8)
        health_check()
    else:
        print("* --no-reset : le chargeur reste en ISP")
    print("\n* terminé")


if __name__ == "__main__":
    main()
