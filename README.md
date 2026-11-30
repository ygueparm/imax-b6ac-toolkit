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
| `patcherv2_b6ac.py` | Full patcher — **174 screen strings** + thresholds (LiPo end voltage, LiPo/LiHV/LiFe/Pb discharge cutoffs, USB version) with built-in length guards |
| `firmware_update.py` | One-command flash: safety checks (size, reset vector), progress bar, LDROM checksum verification, auto reboot + health check |
| `tension_b6ac.py` | 1 Hz monitor: pack voltage/current + per-cell voltages C1–C6 (1S–6S packs) |
| `flasher_b6ac.py` | Low-level DFU flasher (START/chunks/FIN, exact wire protocol) |
| `client_b6ac.py` | Read-only control-protocol client (device info, settings, telemetry) + ISP entry |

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

# 3. flash (safety checks + LDROM verification)
python3 tools/firmware_update.py -i B6AC_V2_firmware_V1.13_CUSTOM.bin

# 4. monitor
python3 tools/tension_b6ac.py
```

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

The firmware is fully disassembled (see the research notes in this repo's history);
each logic patch is a few opcode bytes plus a hook into free space.

## Legal

- This project contains **no SkyRC code or firmware**. The firmware is extracted
  from each user's own copy of the official updater, downloaded from skyrc.com.
- Use at your own risk: charging LiPo batteries is dangerous. Supervise every charge,
  double-check chemistry and cell count.

## Files

```
tools/            all scripts (self-contained, standard library only)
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
