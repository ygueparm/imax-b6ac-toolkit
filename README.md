# Unlock your B6AC V2 ⚡

**Your charger. Your firmware. Your rules.**

An open, dependency-free Python toolkit to **extract, customize, flash and monitor**
the firmware of the **SkyRC iMAX B6AC V2** balance charger (Weltrend WT56F106, 8051),
entirely from Linux — no Windows, no Wine, no proprietary tools.

> ⚠️ This project ships **tools only** — it never redistributes SkyRC firmware
> binaries. Each user extracts the firmware from their own official updater.

## How it works

The charger's firmware is a raw 8051 APROM image (~58 KB) embedded in the official
`B6AC_SK_V1.xx.exe` updater. It has **no signature** — only a 16-bit byte-sum that
both the flasher and the factory bootloader (LDROM) recompute automatically. The
bootloader is in factory ROM and cannot be erased, so the charger is practically
unbrickable through this path.

## Features

| Tool | Purpose |
|---|---|
| `extract_b6ac.py` | Extract the firmware from the official updater `.exe` (pure-Python PE/resource parser, verified byte-identical) |
| `patcher_b6ac.py` | Interactive patcher — 6 main fields (screen texts, USB version, LiPo end voltage) |
| `patcher_melody.py` | Melody editor — replace the **5 notes of the end-of-charge tune** with a two-column solfège table (official vs desired); patches `sub_c1bb` (and the USB replay table when present) |
| `patcher_melodyv2.py` | Melody v2 — up to **12 notes** stored in the APROM free area (machine + table), played at end of charge and through a USB test trigger; 3-column editor (note / quarter-eighth / silence) |
| `patcherv2_b6ac.py` | Full patcher — **174 screen strings** + thresholds (LiPo end voltage, LiPo/LiHV/LiFe/Pb discharge cutoffs, USB version) with built-in length guards |
| `firmware_update.py` | One-command flash: safety checks (size, reset vector), progress bar, LDROM checksum verification, auto reboot + health check |
| `tension_b6ac.py` | 1 Hz monitor: pack voltage/current + per-cell voltages C1–C6 (1S–6S packs) |
| `flasher_b6ac.py` | Low-level DFU flasher (START/chunks/FIN, exact wire protocol) |
| `client_b6ac.py` | Read-only control-protocol client (device info, settings, telemetry) + ISP entry |
| `i18n.py` | Shared translations — English by default, `-fr` for French |

## Quick start

```bash
# 0. one-time: USB access without sudo
sudo cp udev/99-b6ac.rules /etc/udev/rules.d/
sudo udevadm control --reload-rules && sudo udevadm trigger

# 1. extract the firmware from YOUR updater
python3 tools/extract_b6ac.py -i B6AC_SK_V1.13.exe
#    -> B6AC_SK_V1.13_firmware.bin

# 2. customize (interactive: texts + thresholds)
python3 tools/patcherv2_b6ac.py
#    -> B6AC_V2_firmware_V1.13_CUSTOM.bin   (press 's' to save)

# 2b. (optional) replace the end-of-charge melody (5 notes, solfège)
python3 tools/patcher_melody.py
#    -> B6AC_V2_firmware_V1.13_MELODY_CUSTOM.bin

# 2c. (optional) full 12-note melody (quarters/eighths, silence slots)
python3 tools/patcher_melodyv2.py
#    -> B6AC_V2_firmware_V1.13_MELODY2.bin

# 3. flash (safety checks + LDROM verification)
python3 tools/firmware_update.py -i B6AC_V2_firmware_V1.13_CUSTOM.bin

# 4. monitor
python3 tools/tension_b6ac.py
```

## What it looks like

**Patcher** (`patcherv2_b6ac.py`) — arrow-key navigation, length-locked fields
(real capture, trimmed):

```text
                                   PATCHER V2 — ALL FIELDS

                                  OFFICIAL                  NEW

  >✎ BATT/PROGRAM (screen)       │BATT/PROGRAM             │BATT/PROGRAM
   ✎ IMAX-B6AC (info screen)     │IMAX-B6AC                │IMAX-B6AC
   ✎ SKYRC (info screen)         │SKYRC                    │SKYRC
   ✎ FW: 1.13 (screen)           │1.13                     │1.13
   ⚙ USB version (minor)         │13                       │13
   ⚙ LiPo end voltage (mV)       │4200 mV                  │4200 mV
   ⚙ LiPo discharge cutoff (mV)  │3000 mV                  │3000 mV
   ⚙ LiHV discharge cutoff (mV)  │3100 mV                  │3100 mV
   ⚙ LiFe discharge cutoff (mV)  │2600 mV                  │2600 mV
   ⚙ Pb discharge cutoff (mV)    │1800 mV                  │1800 mV
   ✎ 0x0085                      │BBATT/PROGRAM            │BBATT/PROGRAM
   ✎ 0x0097                      │ BATT RESISTANCE         │ BATT RESISTANCE
   ✎ 0x00A8                      │Check battery...         │Check battery...
   ✎ 0x00CA                      │No battery found         │No battery found
   ✎ 0x00DB                      │Wait............         │Wait............
   ✎ 0x010E                      │  Battery   fail         │  Battery   fail

  field 1/182 (thresholds 10 · strings 172)

  ↑/↓ move · PgUp/PgDn page · Enter edit · Esc cancel · s save · q quit
```

**Extract** (`extract_b6ac.py`) — real output:

```text
* resource '('BINARY', 133, 1028)' extracted from B6AC_SK_V1.13.exe
* resource: 58418 bytes
* reset vector : LJMP → 0xBA5E
* 16-bit sum: 0xBF27
* signature found: BATT/PROGRAM ✓

✓ written to B6AC_SK_V1.13_firmware.bin
* then flash: python3 firmware_update.py -i B6AC_SK_V1.13_firmware.bin
```

**Melody patcher** (`patcher_melody.py`) — same arrow-key table, two columns
(official vs desired), Latin solfège notes, one line per note:

```text
 MELODY PATCHER B6AC V2
 B6AC_V2_firmware_V1.13_APROM.bin → B6AC_V2_firmware_V1.13_MELODY_CUSTOM.bin
 #   OFFICIAL (read-only)            NEW (solfège, e.g. do / sol7)
 1   mi7   4500   2666.7 Hz      │   do7  → 5733  2093.1 Hz
 2   la7   3400   3529.4 Hz      │   do7  → 5733  2093.1 Hz
 3   si7   3000   4000.0 Hz      │   sol7 → 3827  3135.6 Hz
 4   fa7   4200   2857.1 Hz      │   sol7 → 3827  3135.6 Hz
 5   sol7  3800   3157.9 Hz      │   la7  → 3409  3520.1 Hz
 ↑/↓ move · Enter edit · Esc cancel · s save · q quit

✓ line 2: do7 → 5733 (2093.1 Hz)
✓ saved B6AC_V2_firmware_V1.13_MELODY_CUSTOM.bin — 10 bytes changed, sum 0xBF62
```

Notes are written in Latin solfège (`do re mi fa sol la si`, optional octave
`do7`). The frequency follows `f = 12e6 / param`, so the tool computes the
16-bit timer value for you. Saving patches `sub_c1bb` (the official end-of-charge
melody); if the image also contains the USB replay machine, its `0xE5C0` table
is updated too. The official 5-note melody (`mi la si fa sol`) can be restored
with `--restore`.

**Melody v2** (`patcher_melodyv2.py`) — 12 slots, 3 columns, silence slots;
the machine and the table live in the APROM free area, and the tune plays both
at end of charge and through a USB test trigger:

```text
 MELODY PATCHER V2 — 12 NOTES
 B6AC_V2_firmware_V1.13_APROM.bin → B6AC_V2_firmware_V1.13_MELODY2.bin
 #   OFFICIAL                 NEW (solfège / silence)   DURATION
 1   mi7 4500 2667Hz          do7 5733 2093Hz           quarter
 2   la7 3400 3529Hz          do7 5733 2093Hz           quarter
 3   si7 3000 4000Hz          sol7 3827 3136Hz          quarter
 4   fa7 4200 2857Hz          sol7 3827 3136Hz          quarter
 5   sol7 3800 3158Hz         la7 3409 3520Hz           quarter
 6   (new)                    la7 3409 3520Hz           quarter
 7   (new)                    sol7 3827 3136Hz          quarter
 8   (new)                    fa7 4295 2794Hz           quarter
 9   (new)                    fa7 4295 2794Hz           quarter
10   (new)                    mi7 4551 2637Hz           quarter
11   (new)                    mi7 4551 2637Hz           quarter
12   (new)                    re7 5108 2349Hz           quarter
 ↑/↓ row · ←/→ column · Enter edit · Esc cancel · s save · q quit

✓ saved B6AC_V2_firmware_V1.13_MELODY2.bin — 22 bytes changed, sum 0x3E0A
```

The machine is at `0xE440`, the 12-note table at `0xE500`; the three
end-of-charge call sites are redirected and a USB trigger (command `0x80`) lets
you listen without waiting for a charge. `--restore` writes the stock APROM back.
Notes are Latin solfège (`do…si`, optional octave `do7`); duration is
quarter/eighth, and a slot can be a `silence` (muted).

**Flash** (`firmware_update.py`) — checks first, then progress bar + LDROM
verification (example run):

```text
* file: B6AC_V2_firmware_V1.13_CUSTOM.bin
* size: 58418 bytes
  ↳ standard V1.13 size ✓
* reset vector @0x0000 : LJMP → 0xBA5E
* 16-bit sum: 0xBF1F
* diff vs stock V1.13: 9 bytes changed

Flash B6AC_V2_firmware_V1.13_CUSTOM.bin (58418 bytes) ? [y/N] y

[1/5] entering ISP mode (CMD 0x88)…
[2/5] LDROM stabilization (12 s)…        - \ | / - \ | /
[3/5] waiting for ISP mode…              - \ | / - \
  ✓ START sent (size 58418)
  [########################################] 100%
  ✓ FIN sent — verifying…
  * LDROM reply: checksum = 0xBF1F (expected 0xBF1F)

✓✓ FLASH VERIFIED — sum 0xBF1F confirmed by the LDROM
[4/5] reboot APROM ('D')…                - \ | / -
[5/5] health check…                      - \ | / -
  ✓ charger alive: CoreType 100008
```

**Monitor** (`tension_b6ac.py`) — 1 Hz, real values from a supervised charge:

```text
* 1 Hz monitor — read-only (Ctrl-C to stop)

  t(s) | State     |    Pack |      I |    C1 |    C2 |    C3 |    C4 |    C5 |    C6
------------------------------------------------------------------
   0.0 | running  |  4.204V |  0.87A | 0.289 | 0.287 | 0.312 | 0.319 | 0.323 | 0.318
   1.0 | running  |  4.204V |  0.88A | 0.288 | 0.287 | 0.312 | 0.319 | 0.323 | 0.318
   2.1 | running  |  4.204V |  0.88A | 0.288 | 0.287 | 0.312 | 0.318 | 0.324 | 0.318
```

> 🌐 All tools default to **English**; add `-fr` to any command for **French**
> (`-en` forces English back). Try: `python3 tools/patcherv2_b6ac.py -fr`

## Requirements

- Linux, Python ≥ 3.8 (standard library only — no pip packages)
- USB access: either the provided udev rule or `sudo`
- Charger: SkyRC iMAX B6AC V2 (other B6-family chargers may work but are untested)

## Safety

- Patches are **length-locked** (same-length replacement, space-padded)
- `firmware_update.py` refuses images > 64 KB or with an invalid reset vector,
  and shows size, checksum and diff vs the stock image **before** sending anything
- The LDROM replies with the 16-bit checksum of what it programmed — the flash is
  only accepted after an exact match
- If verification fails, the charger **stays in ISP mode**: just re-run the command
  (never power-cycle, never retry the START alone)
- Keep the original `.bin` as a rescue image

## Going further: logic patches

Data patches (texts, thresholds) are only the beginning. The APROM has **~7 KB of
free space** (`0xE432`–`0xFFFF`), so custom **logic patches are possible**: hook any
`LCALL`/`LJMP` into code added in the free region, then jump back. Examples:

- change the CV termination criterion (charge-taper current, C/10 → C/20)
- disable the buzzer or the balance-lead requirement
- add custom USB commands through the UART dispatch table
- lock the hidden calibration mode (START+DEC at power-on)
- replace the end-of-charge melody with up to 12 notes
  (`patcher_melodyv2.py`: machine + table in free space, call-site redirect)

The firmware is fully disassembled (see the research notes in this repo's history);
each logic patch is a few opcode bytes plus a hook into free space.

## Legal

- This project contains **no SkyRC code or firmware**. The firmware is extracted
  from each user's own copy of the official updater, downloaded from skyrc.com.
- Use at your own risk: charging LiPo batteries is dangerous. Supervise every charge,
  double-check chemistry and cell count.

## Files

```
tools/            all scripts (self-contained, standard library only; i18n.py = shared translations)
udev/99-b6ac.rules  USB permissions (VID 0E6A / 0000:0001)
DIS8051.md        documentation for the generic 8051 disassembler (tools/dis8051.py)
README.md         this file
```

> Also included: `tools/dis8051.py`, a **generic MCS-51 disassembler** for any raw
> 8051 firmware dump — see [`DIS8051.md`](DIS8051.md).

## Credits & status

Fully reverse-engineered protocol (control + DFU), validated live: stock flash,
patched flash, real charge sessions supervised over USB. The whole chain —
extract → patch → flash → verify → monitor — is tested against firmware V1.13.
