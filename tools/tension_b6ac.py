#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Moniteur de tension/courant du SkyRC B6AC V2 — rafraîchi toutes les secondes.

Affiche chaque seconde :
  - l'état du chargeur (idle/running/finish)
  - la tension du pack (V) et le courant (A)
  - la tension de chaque cellule C1..C6 (pour des packs de 1S à 6S)

Lecture seule (polls 0x55). Ctrl-C pour arrêter.

Usage :
    python3 tension_b6ac.py                  # affichage continu
    python3 tension_b6ac.py --csv log.csv    # + journal CSV
"""
import argparse
import csv
import sys
import time

from client_b6ac import (LibUSBHID, build_poll, checksum_reply,
                         parse_state, CMD_STATE)


def main():
    sys.stdout.reconfigure(line_buffering=True)   # anti-buffering (pipes)

    ap = argparse.ArgumentParser()
    ap.add_argument("--csv", help="fichier CSV de journal")
    args = ap.parse_args()

    dev = LibUSBHID()
    print("* moniteur 1 Hz — lecture seule (Ctrl-C pour arrêter)\n")

    header = (f"{'t(s)':>6} | {'État':8} | {'Pack':>7} | {'I':>6} | "
              + " | ".join(f"C{i}" for i in range(1, 7)))
    print(header)
    print("-" * len(header))

    fh = open(args.csv, "w", newline="") if args.csv else None
    if fh:
        w = csv.writer(fh)
        w.writerow(["t", "state", "pack_mv", "ma", "mAh",
                    "c1_mv", "c2_mv", "c3_mv", "c4_mv", "c5_mv", "c6_mv"])

    t0 = time.time()
    try:
        while True:
            st = None
            for _ in range(3):
                dev.write(build_poll(CMD_STATE))
                rep = dev.read(timeout=1000)
                if rep and checksum_reply(rep)[0]:
                    st = parse_state(rep)
                    break
                time.sleep(0.1)
            t = time.time() - t0
            if not st:
                print(f"{t:6.1f} | -- lecture KO --", flush=True)
                time.sleep(0.5)
                continue
            line = (f"{t:6.1f} | {st['state']:8} | {st['mv']/1000:6.3f}V | "
                    f"{st['ma']/1000:5.2f}A | "
                    + " | ".join(f"{c/1000:5.3f}" for c in st["cells_mv"]))
            print(line, flush=True)
            if fh:
                w.writerow([round(t, 1), st["state"], st["mv"], st["ma"], st["mah"]]
                           + st["cells_mv"])
                fh.flush()
            time.sleep(1.0)
    except KeyboardInterrupt:
        pass
    finally:
        if fh:
            fh.close()
        dev.close()
        print("\n* fin", flush=True)


if __name__ == "__main__":
    main()
