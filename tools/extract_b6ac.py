#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Extracts the firmware from the official SkyRC iMAX B6AC V2 updater.

Parses the PE (DOS/PE headers, section table, resource tree) and recovers the
resource holding the APROM image: named type "BINARY" (or RCDATA), ID 133 —
loaded by FindResourceA(hMod, 133, "BINARY") in B6AC_SK_V1.13.exe (§6.1 of
ANALYSE.md).

Post-extraction checks:
  - size ≤ 65536 and reasonably sized
  - valid reset vector at 0x0000 (LJMP 0x02)
  - 16-bit sum + "BATT/PROGRAM" signature looked up in the image

Usage:
    python3 extract_b6ac.py -i B6AC_SK_V1.13.exe            # -> firmware_133.bin
    python3 extract_b6ac.py -i x.exe -o my_firmware.bin
"""
import argparse
import struct

from i18n import setup, T
setup()


class PEFile:
    def __init__(self, data):
        self.data = data
        if data[:2] != b"MZ":
            raise ValueError(T("not an exe (missing MZ magic)"))
        self.pe_off = struct.unpack_from("<I", data, 0x3C)[0]
        if data[self.pe_off:self.pe_off + 4] != b"PE\x00\x00":
            raise ValueError(T("missing PE signature"))
        # IMAGE_FILE_HEADER
        fh = self.pe_off + 4
        self.n_sections = struct.unpack_from("<H", data, fh + 2)[0]
        opt_size = struct.unpack_from("<H", data, fh + 16)[0]
        opt = fh + 20
        magic = struct.unpack_from("<H", data, opt)[0]
        if magic not in (0x10B, 0x20B):
            raise ValueError(T("unknown optional magic 0x{magic:04X}", magic=magic))
        # directories: index 2 = resources (PE32: opt+96; PE32+: opt+112)
        dir_off = opt + (96 if magic == 0x10B else 112)
        self.res_rva, self.res_size = struct.unpack_from("<II", data, dir_off + 2 * 8)
        self.res_va = None
        # sections
        sec_off = opt + opt_size
        self.sections = []
        for i in range(self.n_sections):
            s = sec_off + i * 40
            name = data[s:s + 8].rstrip(b"\x00").decode("ascii", "replace")
            vsize, vaddr, rawsize, rawptr = struct.unpack_from("<IIII", data, s + 8)
            self.sections.append((name, vaddr, vsize, rawptr, rawsize))
            if self.res_va is None and vaddr <= self.res_rva < vaddr + max(vsize, rawsize):
                self.res_va = vaddr   # VA of the .rsrc section

    def rva_to_off(self, rva):
        for name, vaddr, vsize, rawptr, rawsize in self.sections:
            if vaddr <= rva < vaddr + max(vsize, rawsize):
                off = rawptr + (rva - vaddr)
                if off >= len(self.data):
                    raise ValueError(T("RVA 0x{rva:X} outside file", rva=rva))
                return off
        raise ValueError(T("RVA 0x{rva:X} outside sections", rva=rva))

    def res_name(self, rva):
        """PE resource name: WORD length + N×UTF-16 (no NUL)."""
        off = self.rva_to_off(rva)
        n = struct.unpack_from("<H", self.data, off)[0]
        chars = []
        for i in range(n):
            ch = struct.unpack_from("<H", self.data, off + 2 + i * 2)[0]
            chars.append(chr(ch))
        return "".join(chars)


def walk_resources(pe, rva, level=0, path=()):
    """Walks the tree (RVAs relative to the .rsrc section). Returns
    [(full_path, absolute_data_rva, size)] — path = (type, id, language)."""
    base = pe.res_va
    try:
        off = pe.rva_to_off(base + rva)
    except ValueError:
        return []
    if off + 16 > len(pe.data):
        return []
    n_named, n_id = struct.unpack_from("<HH", pe.data, off + 12)
    total = min(n_named + n_id, 64)          # guard rail
    found = []
    for i in range(total):
        e = off + 16 + i * 8
        if e + 8 > len(pe.data):
            break
        name_field, off_field = struct.unpack_from("<II", pe.data, e)
        if name_field & 0x80000000:
            try:
                name = pe.res_name(base + (name_field & 0x7FFFFFFF))
            except (ValueError, IndexError):
                name = f"?{name_field & 0x7FFFFFFF:x}"
        else:
            name = name_field & 0xFFFF
        child = off_field & 0x7FFFFFFF
        if off_field & 0x80000000:            # subdirectory
            found += walk_resources(pe, child, level + 1, path + (name,))
        else:                                 # data entry
            try:
                doff = pe.rva_to_off(base + child)
                if doff + 16 <= len(pe.data):
                    data_rva, size, _cp, _res = struct.unpack_from("<IIII", pe.data, doff)
                    # OffsetToData is ABSOLUTE in this exe (verified empirically:
                    # 0x2ACB8 → '02 ba 5e…' = LJMP of the firmware)
                    found.append((path + (name,), data_rva, size))
            except ValueError:
                pass
    return found


def extract(path):
    pe = PEFile(open(path, "rb").read())
    if not pe.res_rva:
        raise ValueError(T("no resource section"))
    entries = walk_resources(pe, 0)  # tree root = relative RVA 0

    # firmware = path (type "BINARY" or RCDATA=10, id 133, language)
    target = None
    for e_path, rva, size in entries:
        if len(e_path) == 3 and e_path[0] in ("BINARY", 10) and e_path[1] == 133:
            target = (e_path, rva, size)
            break
    if target is None:
        # fallback: the biggest resource (~firmware size)
        big = [e for e in entries if e[2] > 50000]
        if not big:
            raise ValueError(T("firmware resource not found (type BINARY, ID 133)"))
        target = max(big, key=lambda e: e[2])

    e_path, rva, size = target
    off = pe.rva_to_off(rva)
    image = pe.data[off:off + size]
    return image, e_path


def checks(data):
    print(T("* resource: {n} bytes", n=len(data)))
    if len(data) > 65536:
        print(T("  ⚠ size > 64 KB (APROM) — probably the wrong resource"))
    op = data[0] if data else 0
    tgt = (data[1] << 8) | data[2] if len(data) >= 3 else 0
    print(f"* reset vector : {'LJMP' if op == 0x02 else '??'} → 0x{tgt:04X}")
    print(T("* 16-bit sum: 0x{s:04X}", s=sum(data) & 0xFFFF))
    for sig, label in ((b"BATT/PROGRAM", "BATT/PROGRAM"),
                       (b"IMAX-B6AC", "IMAX-B6AC"),
                       (b"SYSTEM UPDATE", "SYSTEM UPDATE")):
        if sig in data:
            print(T("* signature found: {label} ✓", label=label))
            break
    else:
        print(T("  ⚠ no recognized B6AC signature — check the resource"))
    if op != 0x02:
        print(T("  ⚠ first byte is not an LJMP — not a valid 8051 APROM"))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("-i", "--input", required=True, help=T("updater .exe"))
    ap.add_argument("-o", "--output",
                    help=T("output file (default: <exe>_firmware.bin)"))
    args = ap.parse_args()

    image, tname = extract(args.input)
    out = args.output or (args.input.rsplit(".", 1)[0] + "_firmware.bin")
    open(out, "wb").write(image)
    print(T("* resource '{tname}' extracted from {f}", tname=tname, f=args.input))
    checks(image)
    print(T("\n✓ written to {out}", out=out))
    print(T("* then flash: python3 firmware_update.py -i {out}", out=out))


if __name__ == "__main__":
    main()
