#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
patch the 5 notes of the charger melody (sub_c1bb, end-of-charge tune).

Main interface: curses table (same idea as patcher_b6ac.py)

    #   OFFICIAL (read-only)            NEW (solfège, e.g. do / sol7)
    1   mi7   4500   2666.7 Hz      │   do7  → 5733  2093.1 Hz
    2   la7   3400   3529.4 Hz      │   do7  → 5733  2093.1 Hz
    ...

  ↑/↓    move
  Enter  edit the desired note (do re mi fa sol la si, optional octave do7)
         (empty field + Enter = keep the original note)
  Esc    cancel the edit
  s      save the patched image
  q      quit

The OFFICIAL column is read from the image (sub_c1bb, non-tempered params);
the NEW column writes the chosen notes (equal temperament, `param = 12e6/f`).
If the image contains the USB replay machine (melody_all_v2), its table at
0xE5C0 is patched with the same notes.

CLI mode (scripts):
  python3 patcher_melody.py --in APROM.bin --out m.bin --notes "do do sol sol la"
  python3 patcher_melody.py --in m.bin --out m2.bin --restore   # SkyRC melody
"""
import argparse
import curses
import math

from i18n import setup, T

setup()

NOTES = {'do': 0, 're': 2, 'mi': 4, 'fa': 5, 'sol': 7, 'la': 9, 'si': 11}

# (block, operand lo of MOV R7, operand hi of MOV R6, operand of MOV R5 dur)
BLOCKS = [
    (0xC1DC, 0xC1E0, 0xC1E2, 0xC1DD),
    (0xC1EC, 0xC1F1, 0xC1F3, 0xC1ED),
    (0xC1FD, 0xC202, 0xC204, 0xC1FE),
    (0xC20E, 0xC213, 0xC215, 0xC20F),
    (0xC21F, 0xC224, 0xC226, 0xC220),
]
MACHINE_TABLE = 0xE5C0
OFFICIAL = [4500, 3400, 3000, 4200, 3800]
SIZES = (58418, 59344)
DEFAULT_IN = 'B6AC_V2_firmware_V1.13_APROM.bin'
DEFAULT_OUT = 'B6AC_V2_firmware_V1.13_MELODY_CUSTOM.bin'
DEFAULT_OCT = 7

COL_LABEL = 2
COL_OFF = 28
COL_NEW = 62


def norm(name):
    name = name.strip().lower()
    for a, b in (('é', 'e'), ('è', 'e'), ('ê', 'e'), ('à', 'a')):
        name = name.replace(a, b)
    return name


def parse_note(txt, default_oct=DEFAULT_OCT):
    txt = norm(txt)
    if not txt:
        raise ValueError(T('empty note'))
    occ = None
    if txt[-1].isdigit():
        occ = int(txt[-1])
        txt = txt[:-1]
    if txt not in NOTES:
        raise ValueError(T('unknown note: {t!r} (do/re/mi/fa/sol/la/si)', t=txt))
    octv = occ if occ is not None else default_oct
    midi = 12 * (octv + 1) + NOTES[txt]
    f = 440.0 * 2 ** ((midi - 69) / 12)
    return txt, octv, f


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


def read_config(path):
    rows = []
    for ln in open(path):
        ln = ln.split('#', 1)[0].strip()
        if not ln:
            continue
        parts = [p.strip() for p in ln.replace('\t', '|').split('|')]
        parts = [p for p in parts if p]
        if len(parts) != 2:
            raise SystemExit(T('✗ invalid line: {l!r} (expected "note | note")', l=ln))
        rows.append(parts)
    return rows


def check_image(img):
    if len(img) not in SIZES:
        raise SystemExit(T('✗ unexpected size: {n} (expected {s})', n=len(img), s=SIZES))
    for blk, lo, hi, dur in BLOCKS:
        if img[blk] != 0x7D or img[blk + 2] not in (0xFC, 0x7C) \
                or img[lo - 1] != 0x7F or img[hi - 1] != 0x7E:
            raise SystemExit(T('✗ bad block signature at {a:#06x}', a=blk))


def has_machine(img):
    return (len(img) == 59344 and img[0xE500:0xE503] == b'\x12\x91\x8e'
            and img[0xE510:0xE513] == b'\x12\xe4\x60')


def current_params(img):
    return [((img[hi] << 8) | img[lo]) for blk, lo, hi, dur in BLOCKS]


def apply_patch(base, values):
    """values[i] = (name, octave, freq, param) or None (unchanged)."""
    img = bytearray(base)
    machine = has_machine(img)
    for i, v in enumerate(values):
        if v is None:
            continue
        p = v[3]
        blk, lo, hi, dur = BLOCKS[i]
        img[lo] = p & 0xFF
        img[hi] = p >> 8
        if machine:
            b = MACHINE_TABLE + 3 * i
            img[b] = p >> 8
            img[b + 1] = p & 0xFF
    return img


def fmt_official(p):
    cents, name, octv = nearest(12e6 / p)
    return f"{name}{octv}  {p:>5}  {12e6/p:7.1f} Hz"


def fmt_new(v):
    if v is None:
        return T('(unchanged)')
    name, octv, f, p = v
    return f"{name}{octv}  → {p:>5}  {f:7.1f} Hz"


def render(stdscr, inp, out, cur_notes, values, cur, editing, editbuf, msg, modified):
    stdscr.erase()
    h, w = stdscr.getmaxyx()
    stdscr.addstr(0, 0, T(' MELODY PATCHER B6AC V2 ').center(w)[:w], curses.A_REVERSE)
    stdscr.addstr(1, 2, f'{inp} → {out}'[:w - 1], curses.A_DIM)
    stdscr.addstr(3, COL_OFF, T('OFFICIAL (read-only)'), curses.A_BOLD | curses.A_UNDERLINE)
    stdscr.addstr(3, COL_NEW, T('NEW (solfège, e.g. do / sol7)'),
                  curses.A_BOLD | curses.A_UNDERLINE)

    for i in range(5):
        y = 5 + i
        marker = '>' if i == cur else ' '
        stdscr.addstr(y, COL_LABEL, f'{marker} {i+1}. {T("Note")} {i+1}')
        stdscr.addstr(y, COL_OFF - 1, '│')
        stdscr.addstr(y, COL_OFF, f'{fmt_official(cur_notes[i]):<32}', curses.A_DIM)
        stdscr.addstr(y, COL_NEW - 1, '│')
        if editing and i == cur:
            disp = (editbuf + '█')[:32]
            attr = curses.A_REVERSE
        else:
            disp = fmt_new(values[i])[:32]
            attr = curses.A_BOLD if values[i] is not None else curses.A_NORMAL
        stdscr.addstr(y, COL_NEW, f'{disp:<32}', attr)

    help_lines = [
        T('↑/↓ move · Enter edit · Esc cancel · s save · q quit'),
        T('(empty field + Enter = keep the original note)'),
        T('⚠ unsaved changes') if modified else '',
    ]
    for k, line in enumerate(help_lines):
        if line:
            stdscr.addstr(h - 4 + k, 2, line[:w - 1],
                          curses.A_BOLD if k == 2 else curses.A_DIM)
    if msg:
        stdscr.addstr(h - 6, 2, msg[:w - 1], curses.A_BOLD)
    stdscr.refresh()


def ui(stdscr, inp, out):
    curses.curs_set(0)
    try:
        base = open(inp, 'rb').read()
    except OSError as e:
        raise SystemExit(f'✗ {e}')
    check_image(base)
    cur_notes = current_params(base)
    values = [None] * 5
    saved = list(values)
    cur = 0
    editing = False
    editbuf = ''
    msg = ''

    while True:
        modified = values != saved
        render(stdscr, inp, out, cur_notes, values, cur, editing, editbuf, msg, modified)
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
                else:
                    try:
                        name, octv, f = parse_note(txt)
                        p = param_of(f)
                    except ValueError as e:
                        msg = f'✗ {e}'
                        continue
                    values[cur] = (name, octv, f, p)
                    editing = False
                    warn = '' if 500 <= f <= 6000 else T(' ⚠ outside 500-6000 Hz')
                    msg = T('✓ line {n}: {note} → {p} ({f:.1f} Hz){w}',
                            n=cur + 1, note=f'{name}{octv}', p=p, f=f, w=warn)
            elif k in (curses.KEY_BACKSPACE, 127, 8):
                editbuf = editbuf[:-1]
            elif 0x20 <= k <= 0x7E:
                editbuf += chr(k)
            continue

        if k == curses.KEY_UP:
            cur = (cur - 1) % 5
        elif k == curses.KEY_DOWN:
            cur = (cur + 1) % 5
        elif k in (10, 13):
            editing = True
            v = values[cur]
            editbuf = f'{v[0]}{v[1]}' if v else ''
        elif k in (ord('s'), ord('S')):
            img = apply_patch(base, values)
            open(out, 'wb').write(img)
            diffs = sum(1 for i in range(len(img)) if img[i] != base[i])
            msg = T('✓ saved {out} — {d} bytes changed, sum 0x{c:04X}',
                    out=out, d=diffs, c=sum(img) & 0xFFFF)
            saved = list(values)
        elif k in (ord('q'), ord('Q')):
            if modified:
                msg = T('unsaved changes — s to save, q to quit anyway')
                render(stdscr, inp, out, cur_notes, values, cur, False, '', msg, True)
                if stdscr.getch() in (ord('q'), ord('Q')):
                    break
            else:
                break


def cli(a):
    img = bytearray(open(a.inp, 'rb').read())
    check_image(img)
    if a.target in ('machine', 'both') and not has_machine(img):
        raise SystemExit(T('✗ the machine table (0xE5C0) is not in this image'))

    cur = current_params(img)
    cur_notes = [nearest(12e6 / p) for p in cur]

    if a.restore:
        desired = [('skyrc', 0, 12e6 / OFFICIAL[i], OFFICIAL[i]) for i in range(5)]
    else:
        if a.config and a.notes:
            raise SystemExit(T('✗ --config and --notes are mutually exclusive'))
        if a.config:
            rows = read_config(a.config)
            if len(rows) != 5:
                raise SystemExit(T('✗ the table must have 5 lines (found {n})', n=len(rows)))
            for i, (cur_name, _) in enumerate(rows):
                cents, name, octv = cur_notes[i]
                if norm(cur_name).rstrip('0123456789') != name and not a.force:
                    raise SystemExit(T(
                        '✗ line {n}: column 1 = {c!r} but the image has {name}{oct} '
                        '({p}, {cents:+.1f} cents) — --force to ignore',
                        n=i + 1, c=cur_name, name=name, oct=octv, p=cur[i], cents=cents))
            names = [r[1] for r in rows]
        elif a.notes:
            names = a.notes.split()
        else:
            raise SystemExit(T('✗ provide --config, --notes or --restore'))
        if len(names) != 5:
            raise SystemExit(T('✗ 5 notes expected (found {n})', n=len(names)))
        desired = []
        for n in names:
            name, octv, f = parse_note(n, a.octave)
            p = param_of(f)
            desired.append((name, octv, f, p))
            if not 500 <= f <= 6000:
                print(T('  ⚠ {n} = {f:.0f} Hz outside useful range (500-6000 Hz)',
                        n=f'{name}{octv}', f=f))

    durs = None
    if a.durations:
        durs = [int(x) for x in a.durations.replace(',', ' ').split()]
        if len(durs) != 5 or any(not 1 <= d <= 255 for d in durs):
            raise SystemExit(T('✗ --durations: 5 values 1..255 expected'))

    print(T('* {inp}: {n} bytes — target {t}', inp=a.inp, n=len(img), t=a.target))
    print(f"{'#':>2} {'official':>16} {'desired':>8} {'Hz':>8} {'param':>6}")
    for i in range(5):
        cents, name, octv = cur_notes[i]
        dname, doct, f, p = desired[i]
        print(f'{i+1:>2} {name+str(octv)+f" ({cur[i]})":>16} {dname+str(doct):>8} '
              f'{f:8.1f} {p:6d}')

    if a.dry_run:
        print(T('* dry-run: nothing written'))
        return
    if not a.out:
        raise SystemExit(T('✗ --out required (or --dry-run)'))
    if a.out == a.inp and not a.yes:
        raise SystemExit(T('✗ --out == --in: add --yes'))

    before = bytes(img)
    if a.target in ('sub_c1bb', 'both'):
        for i, ((blk, lo, hi, dur), v) in enumerate(zip(BLOCKS, desired)):
            img[lo] = v[3] & 0xFF
            img[hi] = v[3] >> 8
            if durs:
                img[dur] = durs[i]
    if a.target in ('machine', 'both'):
        for i, v in enumerate(desired):
            b = MACHINE_TABLE + 3 * i
            img[b] = v[3] >> 8
            img[b + 1] = v[3] & 0xFF
            if durs:
                img[b + 2] = durs[i]
        img[MACHINE_TABLE + 15] = 0xFF

    diff = sum(1 for i in range(len(img)) if img[i] != before[i])
    chk = sum(img) & 0xFFFF
    print(T('* {d} bytes changed — size {n} bytes — checksum {c:#06x}',
            d=diff, n=len(img), c=chk))
    if a.expect_checksum is not None and chk != a.expect_checksum:
        raise SystemExit(T('✗ checksum {c:#06x} != expected {e:#06x}',
                           c=chk, e=a.expect_checksum))
    open(a.out, 'wb').write(img)
    print(T('* written {out}', out=a.out))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--in', dest='inp', help=T('source image (default: stock APROM)'))
    ap.add_argument('--out', help=T('output image'))
    ap.add_argument('--config', help=T('2-column note table'))
    ap.add_argument('--notes', help=T('5 notes as text (e.g. "do do sol sol la")'))
    ap.add_argument('--octave', type=int, default=DEFAULT_OCT,
                    help=T('octave for the new notes (default 7)'))
    ap.add_argument('--durations', help=T('5 durations in ticks (e.g. 60,60,60,60,90)'))
    ap.add_argument('--target', choices=['sub_c1bb', 'machine', 'both'],
                    default='sub_c1bb', help=T('patch target'))
    ap.add_argument('--restore', action='store_true',
                    help=T('restore the SkyRC melody (official params)'))
    ap.add_argument('--force', action='store_true',
                    help=T('ignore column-1 mismatches'))
    ap.add_argument('--dry-run', action='store_true',
                    help=T('show the plan without writing'))
    ap.add_argument('--yes', action='store_true', help=T('allow --out == --in'))
    ap.add_argument('--expect-checksum', type=lambda s: int(s, 0),
                    help=T('expected 16-bit checksum'))
    a = ap.parse_args()

    if a.notes or a.config or a.restore:
        if not a.inp:
            a.inp = DEFAULT_IN
        cli(a)
        return

    inp = a.inp or DEFAULT_IN
    out = a.out or DEFAULT_OUT
    curses.wrapper(ui, inp, out)
    print(T('\n=== then flash ==='))
    print(T('# wait ~10 s'))
    print('python3 client_b6ac.py --cmd 0x88')
    print(f'python3 flasher_b6ac.py --image {out} --flash --yes')
    print('python3 flasher_b6ac.py --reset-ap')


if __name__ == '__main__':
    main()
