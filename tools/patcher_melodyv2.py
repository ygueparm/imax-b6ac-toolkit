#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
patch the end-of-charge melody with up to 12 notes, stored in the APROM free area.

What it does (base: stock APROM from extract_b6ac.py) :
  - melody machine in free flash (0xE440): original 8-bit counter, one note every
    22 passes, 12 slots max, counter frozen at 255 ;
  - 12-note table (0xE500): [param_hi, param_lo, code]
      code bit7 = 1 -> silence ; bits 0-6 = duration in ticks (30=eighth, 60=quarter) ;
  - redirects the 3 end-of-charge call sites (0xB920, 0xC8A5, 0xCBC4) ;
  - USB test trigger (site 0x6521, command 0x80) -> listen without a charge.

Main interface: curses table (12 rows, 3 columns)
    #   OFFICIAL (read-only)   NEW (solfège)          DURATION
    1   mi7 4500 2667Hz        (unchanged)            orig 60
    2   ...                    do7 5733 2093Hz        quarter
    6   (new)                  silence                —
  ↑/↓ row · ←/→ column · Enter edit · Esc cancel · s save · q quit

CLI: --notes "do do sol sol la" [--durations "q q e e q"] [--dry-run]
     [--restore] to go back to the stock APROM.
"""
import argparse
import curses
import math

from i18n import setup, T

setup()

NOTES = {'do': 0, 're': 2, 'mi': 4, 'fa': 5, 'sol': 7, 'la': 9, 'si': 11}

# sub_c1bb official constants (param lo/hi + duration)
OFF_BLOCKS = [
    (0xC1DC, 0xC1E0, 0xC1E2, 0xC1DD),
    (0xC1EC, 0xC1F1, 0xC1F3, 0xC1ED),
    (0xC1FD, 0xC202, 0xC204, 0xC1FE),
    (0xC20E, 0xC213, 0xC215, 0xC20F),
    (0xC21F, 0xC224, 0xC226, 0xC220),
]

SLOTS = 12
MACHINE_ADDR = 0xE440
TABLE_ADDR = 0xE500
STUB_ADDR = 0xE432
FINAL = 0xE600
APROM_SIZE = 58418

# machine 0xE440..0xE494 (85 bytes)
MACHINE = bytes.fromhex(
    'EF 60 11 E4 90 08 22 F0 90 09 AC E0 30 E0 05 E4 90 01 1A F0'
    ' 90 08 22 E0 B4 FF 01 22 75 F0 16 84 FB E5 F0 70 29 EB 75 F0 03'
    ' A4 24 00 F5 82 74 E5 35 F0 F5 83 E4 93 FE 74 01 93 FF 74 02 93'
    ' FA 54 80 70 0B EA 54 7F 60 06 FD 7C 00 12 E1 AF 90 08 22 E0 04'
    ' F0 22'.replace(' ', ''))
STUB = bytes.fromhex('7F 01 12 E4 40 02 65 4D'.replace(' ', ''))
SITE_6521 = b'\x02\xe4\x32' + b'\x00' * 14
SITES = [
    (0x6521, SITE_6521, (b'\x90\x03\x59', b'\x02\xe4\x32')),
    (0xB920, b'\x02\xe4\x40', (b'\x02\xc1\xbb', b'\x02\xe4\x40')),
    (0xCBC4, b'\x02\xe4\x40', (b'\x02\xc1\xbb', b'\x02\xe4\x40')),
    (0xC8A5, b'\x12\xe4\x40', (b'\x12\xc1\xbb', b'\x12\xe4\x40')),
]

COL_NUM, COL_OFF, COL_NEW, COL_DUR = 2, 8, 34, 62


def norm(name):
    name = name.strip().lower()
    for a, b in (('é', 'e'), ('è', 'e'), ('ê', 'e'), ('à', 'a')):
        name = name.replace(a, b)
    return name


def parse_note(txt, default_oct=7):
    txt = norm(txt)
    if not txt:
        raise ValueError(T('empty note'))
    octv = default_oct
    if txt[-1].isdigit():
        octv = int(txt[-1])
        txt = txt[:-1]
    if txt not in NOTES:
        raise ValueError(T('unknown note: {t!r}', t=txt))
    midi = 12 * (octv + 1) + NOTES[txt]
    return txt, octv, 440.0 * 2 ** ((midi - 69) / 12)


def param_of(f):
    p = round(12_000_000 / f)
    if not 1 <= p <= 65535:
        raise ValueError(T('param out of range: {p}', p=p))
    return p


def nearest(f):
    best = None
    for name, off in NOTES.items():
        for octv in range(1, 10):
            f0 = 440.0 * 2 ** ((12 * (octv + 1) + off - 69) / 12)
            cents = 1200 * math.log2(f / f0)
            if best is None or abs(cents) < abs(best[0]):
                best = (cents, name, octv)
    return best


def site_state(img, addr, patched, origs):
    b = bytes(img[addr:addr + len(patched)])
    if b[:len(patched)] == patched:
        return 'patched'
    if any(b.startswith(o) for o in origs):
        return 'orig'
    return 'unknown'


def check_image(img, force):
    if len(img) not in (APROM_SIZE, FINAL):
        raise SystemExit(T('✗ unexpected size: {n} (expected {a} or {b})',
                           n=len(img), a=APROM_SIZE, b=FINAL))
    for addr, patched, origs in SITES:
        if site_state(img, addr, patched, origs) == 'unknown' and not force:
            raise SystemExit(T('✗ unexpected site at {a:#06x}', a=addr))
    if len(img) == FINAL:
        zone = img[STUB_ADDR:FINAL]
        vierge = zone.count(0xFF) == len(zone)
        deja = img[STUB_ADDR:STUB_ADDR + len(STUB)] == STUB
        if not (vierge or deja) and not force:
            raise SystemExit(T('✗ free zone neither blank nor patched — --force to ignore'))


def official_notes(img):
    out = []
    for blk, lo, hi, dur in OFF_BLOCKS:
        out.append(((img[hi] << 8) | img[lo], img[dur]))
    return out


def build_table(values, official):
    table = bytearray()
    for i in range(SLOTS):
        v = values[i]
        if v is None:
            if i < len(official):
                p, d = official[i]
                table += bytes([p >> 8, p & 0xFF, d])
            else:
                table += bytes([0, 0, 0x80])
        elif v[0] == 'rest':
            table += bytes([0, 0, 0x80])
        else:
            _, name, octv, f, p, dur = v
            table += bytes([p >> 8, p & 0xFF, dur])
    return bytes(table)


def apply_patch(base, values):
    img = bytearray(base)
    official = official_notes(img)
    for addr, patched, origs in SITES:
        img[addr:addr + len(patched)] = patched
    if len(img) < FINAL:
        img += b'\xff' * (FINAL - len(img))
    img[STUB_ADDR:FINAL] = b'\xff' * (FINAL - STUB_ADDR)
    img[STUB_ADDR:STUB_ADDR + len(STUB)] = STUB
    img[MACHINE_ADDR:MACHINE_ADDR + len(MACHINE)] = MACHINE
    img[TABLE_ADDR:TABLE_ADDR + 3 * SLOTS] = build_table(values, official)
    return img


def fmt_official(o, i):
    if i >= len(o):
        return T('(new)')
    p, d = o[i]
    cents, name, octv = nearest(12e6 / p)
    return f'{name}{octv} {p} {12e6/p:.0f}Hz'


def fmt_new(v):
    if v is None:
        return T('(unchanged)')
    if v[0] == 'rest':
        return T('silence')
    _, name, octv, f, p, dur = v
    return f'{name}{octv} {p} {f:.0f}Hz'


def fmt_dur(v, i, official):
    if v is None:
        return T('orig {d}', d=official[i][1]) if i < len(official) else '—'
    if v[0] == 'rest':
        return '—'
    return T('eighth') if v[5] == 30 else T('quarter')


def render(stdscr, inp, out, official, values, cur, col, editing, editbuf, msg, modified):
    stdscr.erase()
    h, w = stdscr.getmaxyx()
    stdscr.addstr(0, 0, T(' MELODY PATCHER V2 — 12 NOTES ').center(w)[:w], curses.A_REVERSE)
    stdscr.addstr(1, 2, f'{inp} → {out}'[:w - 1], curses.A_DIM)
    stdscr.addstr(2, COL_OFF, T('OFFICIAL'), curses.A_BOLD | curses.A_UNDERLINE)
    stdscr.addstr(2, COL_NEW, T('NEW (solfège / silence)'), curses.A_BOLD | curses.A_UNDERLINE)
    stdscr.addstr(2, COL_DUR, T('DURATION'), curses.A_BOLD | curses.A_UNDERLINE)

    for i in range(SLOTS):
        y = 4 + i
        stdscr.addstr(y, COL_NUM, f'{i+1:>2}', curses.A_DIM)
        stdscr.addstr(y, COL_OFF, f'{fmt_official(official, i):<24}', curses.A_DIM)
        stdscr.addstr(y, COL_NEW - 1, '│')
        if editing and i == cur and col == 0:
            disp, attr = (editbuf + '█')[:26], curses.A_REVERSE
        else:
            disp = fmt_new(values[i])[:26]
            attr = curses.A_BOLD if values[i] is not None else curses.A_NORMAL
            if i == cur and col == 0:
                attr |= curses.A_UNDERLINE
        stdscr.addstr(y, COL_NEW, f'{disp:<26}', attr)
        stdscr.addstr(y, COL_DUR - 1, '│')
        d = fmt_dur(values[i], i, official)[:7]
        dattr = curses.A_UNDERLINE if (i == cur and col == 1) else curses.A_NORMAL
        stdscr.addstr(y, COL_DUR, f'{d:<7}', dattr)

    for k, line in enumerate([
        T('↑/↓ row · ←/→ column · Enter edit · Esc cancel · s save · q quit'),
        T('note: do, re, mi, fa, sol, la, si (optional octave: do7) ; "silence" = muted slot'),
        T('⚠ unsaved changes') if modified else '',
    ]):
        if line:
            stdscr.addstr(h - 4 + k, 2, line[:w - 1],
                          curses.A_BOLD if k == 2 else curses.A_DIM)
    if msg:
        stdscr.addstr(h - 5, 2, msg[:w - 1], curses.A_BOLD)
    stdscr.refresh()


def ui(stdscr, inp, out):
    curses.curs_set(0)
    base = open(inp, 'rb').read()
    check_image(base, False)
    official = official_notes(base)
    values = [None] * SLOTS
    saved = list(values)
    cur, col = 0, 0
    editing = False
    editbuf = ''
    msg = ''

    while True:
        modified = values != saved
        render(stdscr, inp, out, official, values, cur, col, editing, editbuf, msg, modified)
        k = stdscr.getch()
        msg = ''

        if editing:
            if k == 27:
                editing = False
                editbuf = ''
            elif k in (10, 13):
                txt = editbuf.strip()
                if not txt:
                    values[cur] = None
                    editing = False
                    msg = T('line {n}: original note kept', n=cur + 1)
                elif norm(txt) in ('silence', 'sil', '-'):
                    values[cur] = ('rest',)
                    editing = False
                    msg = T('line {n}: silence', n=cur + 1)
                else:
                    try:
                        name, octv, f = parse_note(txt)
                        p = param_of(f)
                    except ValueError as e:
                        msg = f'✗ {e}'
                        continue
                    dur = 60
                    if values[cur] and values[cur][0] == 'note':
                        dur = values[cur][5]
                    values[cur] = ('note', name, octv, f, p, dur)
                    editing = False
                    msg = T('✓ line {n}: {note} → {p} ({f:.1f} Hz)',
                            n=cur + 1, note=f'{name}{octv}', p=p, f=f)
            elif k in (curses.KEY_BACKSPACE, 127, 8):
                editbuf = editbuf[:-1]
            elif 0x20 <= k <= 0x7E:
                editbuf += chr(k)
            continue

        if k == curses.KEY_UP:
            cur = (cur - 1) % SLOTS
        elif k == curses.KEY_DOWN:
            cur = (cur + 1) % SLOTS
        elif k == curses.KEY_LEFT:
            col = (col - 1) % 2
        elif k == curses.KEY_RIGHT:
            col = (col + 1) % 2
        elif k in (10, 13):
            if col == 0:
                editing = True
                v = values[cur]
                editbuf = f'{v[1]}{v[2]}' if (v and v[0] == 'note') else ''
            else:
                v = values[cur]
                if v is None or v[0] == 'rest':
                    msg = T('set a note first (NEW column)')
                else:
                    dur = 30 if v[5] == 60 else 60
                    values[cur] = v[:5] + (dur,)
                    msg = T('line {n}: duration = {d}',
                            n=cur + 1, d=T('eighth') if dur == 30 else T('quarter'))
        elif k in (ord('s'), ord('S')):
            img = apply_patch(base, values)
            open(out, 'wb').write(img)
            diffs = sum(1 for i in range(len(base)) if img[i] != base[i])
            msg = T('✓ saved {out} — {d} bytes changed, sum 0x{c:04X}',
                    out=out, d=diffs, c=sum(img) & 0xFFFF)
            saved = list(values)
        elif k in (ord('q'), ord('Q')):
            if modified:
                msg = T('unsaved changes — s to save, q to quit anyway')
                render(stdscr, inp, out, official, values, cur, col, False, '', msg, True)
                if stdscr.getch() in (ord('q'), ord('Q')):
                    break
            else:
                break


def cli(a):
    img = bytearray(open(a.inp, 'rb').read())
    check_image(img, a.force)

    if a.restore:
        for addr, patched, origs in SITES:
            if addr == 0x6521:
                img[addr:addr + 17] = bytes.fromhex(
                    '90 03 59 E0 60 0B 7D 05 7C 00 7F B0 7E 04 12 E3 1C'.replace(' ', ''))
            else:
                img[addr:addr + 3] = origs[0]
        img = img[:APROM_SIZE]
        open(a.out, 'wb').write(img)
        print(T('* restored {out} — {n} bytes, sum 0x{c:04X}',
                out=a.out, n=len(img), c=sum(img) & 0xFFFF))
        return

    official = official_notes(img)
    tokens = a.notes.split() if a.notes else []
    if len(tokens) > SLOTS:
        raise SystemExit(T('✗ {n} notes maximum', n=SLOTS))
    durs = (a.durations.split() if a.durations else [])
    if durs and len(durs) != len(tokens):
        raise SystemExit(T('✗ --durations must have as many values as --notes'))

    values = [None] * SLOTS
    for i, tok in enumerate(tokens):
        if norm(tok) in ('silence', 'sil', '-'):
            values[i] = ('rest',)
        else:
            name, octv, f = parse_note(tok)
            p = param_of(f)
            dur = 60
            if durs:
                d = norm(durs[i])
                if d not in ('q', 'quarter', 'e', 'eighth'):
                    raise SystemExit(T('✗ unknown duration: {d!r} (q/e)', d=durs[i]))
                dur = 30 if d in ('e', 'eighth') else 60
            values[i] = ('note', name, octv, f, p, dur)

    print(T('* {inp}: {n} bytes — APROM v2 (12 slots)', inp=a.inp, n=len(img)))
    print(f"{'#':>2} {'official':>20} {'new':>22} {'duration':>9}")
    for i in range(SLOTS):
        print(f'{i+1:>2} {fmt_official(official, i):>20} {fmt_new(values[i]):>22} '
              f'{fmt_dur(values[i], i, official):>9}')

    if a.dry_run:
        print(T('* dry-run: nothing written'))
        return
    if not a.out:
        raise SystemExit(T('✗ --out required (or --dry-run)'))
    if a.out == a.inp and not a.yes:
        raise SystemExit(T('✗ --out == --in: add --yes'))

    out_img = apply_patch(img, values)
    chk = sum(out_img) & 0xFFFF
    diffs = sum(1 for i in range(len(img)) if out_img[i] != img[i])
    print(T('* {n} bytes, {d} bytes changed, checksum {c:#06x}',
            n=len(out_img), d=diffs, c=chk))
    if a.expect_checksum is not None and chk != a.expect_checksum:
        raise SystemExit(T('✗ checksum {c:#06x} != expected {e:#06x}',
                           c=chk, e=a.expect_checksum))
    open(a.out, 'wb').write(out_img)
    print(T('* written {out}', out=a.out))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--in', dest='inp', default='B6AC_V2_firmware_V1.13_APROM.bin',
                    help=T('source image (default: stock APROM)'))
    ap.add_argument('--out', default='B6AC_V2_firmware_V1.13_MELODY2.bin',
                    help=T('output image'))
    ap.add_argument('--notes', help=T('notes (max 12): do, re…, silence'))
    ap.add_argument('--durations', help=T('durations: q(uarter)/e(ighth), one per note'))
    ap.add_argument('--cli', action='store_true', help=T('non-interactive mode (no UI)'))
    ap.add_argument('--restore', action='store_true', help=T('restore the stock APROM'))
    ap.add_argument('--force', action='store_true', help=T('ignore safety checks'))
    ap.add_argument('--dry-run', action='store_true', help=T('show the plan without writing'))
    ap.add_argument('--yes', action='store_true', help=T('allow --out == --in'))
    ap.add_argument('--expect-checksum', type=lambda s: int(s, 0),
                    help=T('expected 16-bit checksum'))
    a = ap.parse_args()

    if a.notes or a.restore or a.dry_run or a.cli:
        cli(a)
        return

    curses.wrapper(ui, a.inp, a.out)
    print(T('\n=== then flash ==='))
    print('python3 client_b6ac.py --cmd 0x88')
    print(f'python3 flasher_b6ac.py --image {a.out} --flash --yes')
    print('python3 flasher_b6ac.py --reset-ap')
    print(T('# then test over USB: python3 client_b6ac.py --melody-1'))


if __name__ == '__main__':
    main()
