#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Patcher interactif du firmware SkyRC iMAX B6AC V2 (curses).

Tableau : colonne OFFICIEL (lecture seule) | colonne NOUVEAU (éditable).
  - ↑/↓   : se déplacer
  - Entrée : éditer le champ (texte : borné à la taille réelle de la chaîne ;
             nombre : chiffres seulement, 0-255 ou 0-65535 selon la taille)
  - Échap  : annuler l'édition en cours
  - s      : sauvegarder l'image patchée (B6AC_V2_firmware_V1.13_CUSTOM.bin)
  - q      : quitter (confirmation si modifications non sauvegardées)

Les remplacements sont à longueur identique (padding espaces pour le texte) ;
le checksum est recalculé au flash par flasher_b6ac.py.
"""
import curses

ORIG = "B6AC_V2_firmware_V1.13_APROM.bin"
OUT = "B6AC_V2_firmware_V1.13_CUSTOM.bin"

# (label, adresse(s), contenu original, type, taille en octets pour num)
FIELDS = [
    ("BATT/PROGRAM (écran)", [0x0650], "BATT/PROGRAM    ", "text", 1),
    ("IMAX-B6AC (écran info)", [0x4A7F], "IMAX-B6AC", "text", 1),
    ("SKYRC (écran info)", [0x4A70], "SKYRC", "text", 1),
    ("FW: 1.13 (écran)", [0x0306], "1.13", "text", 1),
    ("Version USB (minor)", [0xC94C], 13, "num", 1),
    ("Fin charge LiPo (mV)", [0x4B13, 0x4B27], 4200, "num", 2),
]

LIPO_RANGE = (4180, 4250)   # bornes du manuel SkyRC (avertissement non bloquant)

# --- positions des colonnes ---
COL_LABEL = 2
COL_OFFICIEL = 32
COL_NEW = 58
LABEL_W = 27
VAL_W = 24


def fmt_value(field, val):
    """Format d'affichage d'une valeur (texte ou nombre+unité)."""
    label, addrs, orig, kind, size = field
    if kind == "text":
        return repr(val)[1:-1] if len(repr(val)) > VAL_W else val
    return f"{val} mV" if size == 2 else str(val)


def pad_text(s, n):
    return s[:n].ljust(n)


def render(stdscr, fields, cur_values, cur, editing, editbuf, msg, modified):
    stdscr.erase()
    h, w = stdscr.getmaxyx()
    stdscr.addstr(0, 0, " PATCHEUR FIRMWARE B6AC V2 ".center(w)[:w], curses.A_REVERSE)

    # titres de colonnes
    stdscr.addstr(2, COL_OFFICIEL, "OFFICIEL", curses.A_BOLD | curses.A_UNDERLINE)
    stdscr.addstr(2, COL_NEW, "NOUVEAU", curses.A_BOLD | curses.A_UNDERLINE)

    for i, field in enumerate(fields):
        label, addrs, orig, kind, size = field
        y = 4 + i
        marker = ">" if i == cur else " "
        stdscr.addstr(y, COL_LABEL, f"{marker} {label[:LABEL_W]:{LABEL_W}}")
        stdscr.addstr(y, COL_OFFICIEL - 1, "│")
        stdscr.addstr(y, COL_OFFICIEL, f"{fmt_value(field, orig):<{VAL_W}}", curses.A_DIM)
        stdscr.addstr(y, COL_NEW - 1, "│")
        if editing and i == cur:
            disp = (editbuf + "█")[:VAL_W]
            attr = curses.A_REVERSE
        else:
            disp = fmt_value(field, cur_values[i])[:VAL_W]
            attr = curses.A_BOLD if cur_values[i] != orig else curses.A_NORMAL
        stdscr.addstr(y, COL_NEW, f"{disp:<{VAL_W}}", attr)

    # zone aide
    help_lines = [
        "↑/↓ déplacer · Entrée éditer · Échap annuler · s sauver · q quitter",
        ("⚠ modifications non sauvegardées" if modified else ""),
    ]
    for k, line in enumerate(help_lines):
        if line:
            stdscr.addstr(h - 3 + k, 2, line[:w - 1], curses.A_DIM if k == 0 else curses.A_BOLD)
    if msg:
        stdscr.addstr(h - 5, 2, msg[:w - 1], curses.A_BOLD)
    stdscr.refresh()


def main(stdscr):
    curses.curs_set(0)
    base = open(ORIG, "rb").read()
    cur_values = [orig for _, _, orig, _, _ in FIELDS]
    cur = 0
    editing = False
    editbuf = ""
    msg = ""

    while True:
        modified = any(cur_values[i] != FIELDS[i][2] for i in range(len(FIELDS)))
        render(stdscr, FIELDS, cur_values, cur, editing, editbuf, msg, modified)
        k = stdscr.getch()
        msg = ""

        if editing:
            label, addrs, orig, kind, size = FIELDS[cur]
            if k == 27:                     # Échap
                editing = False
                editbuf = ""
            elif k in (10, 13):             # Entrée : valider
                if kind == "text":
                    cur_values[cur] = pad_text(editbuf, len(orig))
                    msg = f"✓ {label} → {cur_values[cur]!r}"
                else:
                    v = int(editbuf) if editbuf else orig
                    v = min(v, 255 if size == 1 else 65535)
                    cur_values[cur] = v
                    warn = ""
                    if size == 2 and not (LIPO_RANGE[0] <= v <= LIPO_RANGE[1]):
                        warn = " ⚠ hors plage manuel (4180-4250)"
                    unit = "" if size == 1 else " mV"
                    msg = f"✓ {label} → {v}{unit}{warn}"
                editing = False
                editbuf = ""
            elif k in (curses.KEY_BACKSPACE, 127, 8):
                editbuf = editbuf[:-1]
            elif kind == "text":
                if 0x20 <= k <= 0x7E and len(editbuf) < len(orig):
                    editbuf += chr(k)
            else:  # num
                maxd = 3 if size == 1 else 5
                if 0x30 <= k <= 0x39 and len(editbuf) < maxd:
                    editbuf += chr(k)
            continue

        if k == curses.KEY_UP:
            cur = (cur - 1) % len(FIELDS)
        elif k == curses.KEY_DOWN:
            cur = (cur + 1) % len(FIELDS)
        elif k in (10, 13):
            editing = True
            editbuf = (str(cur_values[cur]) if FIELDS[cur][3] == "num"
                       else cur_values[cur])
        elif k in (ord("s"), ord("S")):
            data = bytearray(base)
            for i, (label, addrs, orig, kind, size) in enumerate(FIELDS):
                v = cur_values[i]
                payload = (pad_text(v, len(orig)).encode("ascii") if kind == "text"
                           else v.to_bytes(size, "big"))
                for a in addrs:
                    data[a:a + len(payload)] = payload
            open(OUT, "wb").write(data)
            diffs = sum(1 for i in range(len(data)) if data[i] != base[i])
            msg = f"✓ sauvegardé : {OUT} — {diffs} octets modifiés, somme 0x{sum(data)&0xFFFF:04X}"
        elif k in (ord("q"), ord("Q")):
            if modified:
                msg = "modifications non sauvegardées — s pour sauver, q pour quitter quand même"
                render(stdscr, FIELDS, cur_values, cur, False, "", msg, True)
                if stdscr.getch() in (ord("q"), ord("Q")):
                    break
            else:
                break


if __name__ == "__main__":
    curses.wrapper(main)
    print("\n=== flash ensuite ===")
    print("python3 client_b6ac.py --usb-update")
    print("# attendre ~10 s")
    print(f"python3 flasher_b6ac.py --flash --yes --image {OUT}")
    print("python3 flasher_b6ac.py --reset-ap")
