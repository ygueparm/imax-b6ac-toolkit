#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Live voltage/current monitor for the SkyRC iMAX B6AC V2 — refreshes every second.

Displays every second:
  - charger state (idle/running/finish)
  - pack voltage (V) and current (A)
  - per-cell voltage C1..C6 (1S to 6S packs)

Read-only (0x55 polls). Ctrl-C to stop.

Usage:
    python3 tension_b6ac.py                  # continuous display
    python3 tension_b6ac.py --csv log.csv    # + CSV log
"""
import argparse
import csv
import sys
import time

from i18n import setup, T
setup()

from client_b6ac import (LibUSBHID, build_poll, checksum_reply,
                         parse_state, CMD_STATE)


def main():
    sys.stdout.reconfigure(line_buffering=True)   # anti-buffering (pipes)

    ap = argparse.ArgumentParser()
    ap.add_argument("--csv", help=T("CSV log file"))
    args = ap.parse_args()

    dev = LibUSBHID()
    print(T("* 1 Hz monitor — read-only (Ctrl-C to stop)\n"))

    header = (f"{'t(s)':>6} | {T('State'):8} | {'Pack':>7} | {'I':>6} | "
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
                print(f"{t:6.1f} | {T('-- read failed --')}", flush=True)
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
        print(T("\n* done"), flush=True)


if __name__ == "__main__":
    main()
