#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Interactive patcher V2 for the SkyRC iMAX B6AC V2 firmware (curses) —
ALL text fields + the verified thresholds.

Sections:
  THRESHOLDS: LiPo end voltage, discharge cutoffs (LiPo/LiHV/LiFe/Pb), USB version
  STRINGS   : all firmware screen strings (174 strings, hex address shown)

Controls:
  - ↑/↓   : move (auto-scroll)
  - PgUp/PgDn : previous/next page
  - Enter  : edit (text locked to the real size; number locked 0-255/0-65535)
  - Esc    : cancel editing
  - s      : save B6AC_V2_firmware_V1.13_CUSTOM.bin (diff + sum shown)
  - q      : quit (confirmation if unsaved)
"""
import curses
import glob
import os
import sys

from i18n import setup, T
setup()


def _find_orig():
    """Find the original image: argument, known names, or any *.bin in the cwd."""
    cands = []
    if len(sys.argv) > 1 and sys.argv[1].endswith(".bin"):
        cands.append(sys.argv[1])
    cands += ["B6AC_V2_firmware_V1.13_APROM.bin", "B6AC_SK_V1.13_firmware.bin"]
    cands += sorted(glob.glob("*.bin"))
    for c in cands:
        if os.path.isfile(c):
            return c
    return None


ORIG = _find_orig() or ""
OUT = "B6AC_V2_firmware_V1.13_CUSTOM.bin"

LIPO_RANGE = (4180, 4250)   # manual range for the warning (LiPo end voltage)

# ---- V1 fields (original order, first) ----
V1_FIELDS = [
    ("text", T("BATT/PROGRAM (screen)"), [0x0650], "BATT/PROGRAM    ", 16, None),
    ("text", T("IMAX-B6AC (info screen)"), [0x4A7F], "IMAX-B6AC", 9, None),
    ("text", T("SKYRC (info screen)"), [0x4A70], "SKYRC", 5, None),
    ("text", T("FW: 1.13 (screen)"), [0x0306], "1.13", 4, None),
    ("num", T("USB version (minor)"), [0xC94C], "13", 1, None),
    ("num", T("LiPo end voltage (mV)"), [0x4B13, 0x4B27], "4200", 2, LIPO_RANGE),
]

# ---- New thresholds (appended) ----
NOUVEAUX_SEUILS = [
    ("num", T("LiPo discharge cutoff (mV)"), [0x4B15, 0x4B29], "3000", 2, None),
    ("num", T("LiHV discharge cutoff (mV)"), [0x4AE7], "3100", 2, None),
    ("num", T("LiFe discharge cutoff (mV)"), [0x4AF4], "2600", 2, None),
    ("num", T("Pb discharge cutoff (mV)"), [0x4B36], "1800", 2, None),
]

# ---- STRINGS: all of them, except those already in V1 ----
def _scan_strings(data, ranges):
    """NUL-terminated printable strings (>=3 chars, with at least one alnum)."""
    out = []
    for start, end in ranges:
        i = start
        while i < end:
            if 0x20 <= data[i] < 0x7F:
                s = i
                while i < len(data) and 0x20 <= data[i] < 0x7F:
                    i += 1
                t = data[s:i].decode("ascii")
                if len(t) >= 3 and i < len(data) and data[i] == 0 and any(c.isalnum() for c in t):
                    out.append((s, t))
            else:
                i += 1
    return out


TEXTES = []
try:
    _base = open(ORIG, "rb").read()
    v1_addrs = {0x0650, 0x4A7F, 0x4A70, 0x0306}
    TEXTES = [(a, t) for a, t in _scan_strings(_base, ((0x0080, 0x0A00), (0x4A60, 0x4A95)))
              if a not in v1_addrs]
except OSError:
    TEXTES = []

# Fields = V1 + new thresholds + strings
FIELDS = list(V1_FIELDS)
FIELDS += NOUVEAUX_SEUILS
for addr, text in TEXTES:
    FIELDS.append(("text", f"0x{addr:04X}", [addr], text, len(text), None))

# ---- UI ----
COL_LABEL = 2
COL_OFFICIEL = 34
COL_NEW = 60
VISIBLE = 16


def fmt(field, v):
    kind, label, addrs, orig, size, rng = field
    if kind == "num":
        return f"{v} mV" if size == 2 else str(v)
    return v


def render(stdscr, fields, cur_values, cur, top, editing, editbuf, msg, modified):
    stdscr.erase()
    h, w = stdscr.getmaxyx()
    stdscr.addstr(0, 0, (" " + T("PATCHER V2 — ALL FIELDS") + " ").center(w)[:w],
                  curses.A_REVERSE)
    stdscr.addstr(2, COL_OFFICIEL, T("OFFICIAL"), curses.A_BOLD | curses.A_UNDERLINE)
    stdscr.addstr(2, COL_NEW, T("NEW"), curses.A_BOLD | curses.A_UNDERLINE)

    for k in range(VISIBLE):
        i = top + k
        if i >= len(fields):
            break
        kind, label, addrs, orig, size, rng = fields[i]
        y = 4 + k
        marker = ">" if i == cur else " "
        cat = "⚙" if kind == "num" else "✎"
        stdscr.addstr(y, COL_LABEL, f"{marker}{cat} {label[:29]:29}")
        stdscr.addstr(y, COL_OFFICIEL - 1, "│")
        stdscr.addstr(y, COL_OFFICIEL, f"{fmt(fields[i], orig):<24}", curses.A_DIM)
        stdscr.addstr(y, COL_NEW - 1, "│")
        if editing and i == cur:
            disp = (editbuf + "█")[:24]
            attr = curses.A_REVERSE
        else:
            disp = fmt(fields[i], cur_values[i])[:24]
            attr = curses.A_BOLD if str(cur_values[i]) != str(orig) else curses.A_NORMAL
        stdscr.addstr(y, COL_NEW, f"{disp:<24}", attr)

    # position + help
    stdscr.addstr(4 + VISIBLE + 1, 2,
                  T("field {cur}/{total} (thresholds {t} · strings {s})",
                    cur=cur + 1, total=len(fields),
                    t=len(V1_FIELDS) + len(NOUVEAUX_SEUILS), s=len(TEXTES)),
                  curses.A_DIM)
    stdscr.addstr(h - 2, 2,
                  T("↑/↓ move · PgUp/PgDn page · Enter edit · Esc cancel · s save · q quit"),
                  curses.A_DIM)
    if modified:
        stdscr.addstr(h - 3, 2, T("⚠ unsaved changes"), curses.A_BOLD)
    if msg:
        stdscr.addstr(h - 5, 2, msg[:w - 1], curses.A_BOLD)
    stdscr.refresh()


def main(stdscr):
    curses.curs_set(0)
    if not ORIG:
        print(T("no .bin image found — run first:"))
        print("  python3 tools/extract_b6ac.py -i B6AC_SK_V1.13.exe")
        sys.exit(1)
    base = open(ORIG, "rb").read()
    cur_values = [f[3] for f in FIELDS]
    cur = 0
    top = 0
    editing = False
    editbuf = ""
    msg = ""

    while True:
        modified = any(str(cur_values[i]) != str(FIELDS[i][3]) for i in range(len(FIELDS)))
        render(stdscr, FIELDS, cur_values, cur, top, editing, editbuf, msg, modified)
        k = stdscr.getch()
        msg = ""

        if editing:
            kind, label, addrs, orig, size, rng = FIELDS[cur]
            if k == 27:
                editing = False
                editbuf = ""
            elif k in (10, 13):
                if kind == "text":
                    v = editbuf[:size].ljust(size)
                    cur_values[cur] = v
                    msg = T("✓ {label} → {value}", label=label, value=repr(v))
                else:
                    v = int(editbuf) if editbuf else int(orig)
                    v = min(v, 255 if size == 1 else 65535)
                    cur_values[cur] = str(v)
                    warn = ""
                    if rng and not (rng[0] <= v <= rng[1]):
                        warn = T(" ⚠ outside range ({a}-{b})", a=rng[0], b=rng[1])
                    unit = " mV" if size == 2 else ""
                    msg = T("✓ {label} → {value}", label=label, value=f"{v}{unit}{warn}")
                editing = False
                editbuf = ""
            elif k in (curses.KEY_BACKSPACE, 127, 8):
                editbuf = editbuf[:-1]
            elif kind == "text":
                if 0x20 <= k <= 0x7E and len(editbuf) < size:
                    editbuf += chr(k)
            else:
                maxd = 3 if size == 1 else 5
                if 0x30 <= k <= 0x39 and len(editbuf) < maxd:
                    editbuf += chr(k)
            continue

        if k == curses.KEY_UP:
            cur = (cur - 1) % len(FIELDS)
        elif k == curses.KEY_DOWN:
            cur = (cur + 1) % len(FIELDS)
        elif k == curses.KEY_PPAGE:
            cur = max(0, cur - VISIBLE)
        elif k == curses.KEY_NPAGE:
            cur = min(len(FIELDS) - 1, cur + VISIBLE)
        elif k in (10, 13):
            kind, label, addrs, orig, size, rng = FIELDS[cur]
            editing = True
            editbuf = str(cur_values[cur])
        elif k in (ord("s"), ord("S")):
            data = bytearray(base)
            for i, (kind, label, addrs, orig, size, rng) in enumerate(FIELDS):
                v = cur_values[i]
                if kind == "text":
                    payload = v.encode("ascii")
                else:
                    payload = int(v).to_bytes(size, "big")
                for a in addrs:
                    data[a:a + len(payload)] = payload
            open(OUT, "wb").write(data)
            nd = sum(1 for i in range(len(data)) if data[i] != base[i])
            msg = T("✓ saved: {file} — {n} bytes changed, sum 0x{s:04X}",
                    file=OUT, n=nd, s=sum(data) & 0xFFFF)
        elif k in (ord("q"), ord("Q")):
            if modified:
                msg = T("s to save, q to quit anyway")
                render(stdscr, FIELDS, cur_values, cur, top, False, "", msg, True)
                if stdscr.getch() in (ord("q"), ord("Q")):
                    break
            else:
                break

        # scrolling
        if cur < top:
            top = cur
        elif cur >= top + VISIBLE:
            top = cur - VISIBLE + 1


if __name__ == "__main__":
    curses.wrapper(main)
    print("\n" + T("=== then flash ==="))
    print("python3 firmware_update.py -i " + OUT)
