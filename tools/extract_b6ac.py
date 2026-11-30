#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Extrait le firmware du updater officiel SkyRC iMAX B6AC V2.

Analyse le PE (en-têtes DOS/PE, table des sections, arbre des ressources) et récupère
la ressource contenant l'image APROM : type nommé "BINARY" (ou RCDATA), ID 133 —
chargée par FindResourceA(hMod, 133, "BINARY") dans B6AC_SK_V1.13.exe (§6.1 d'ANALYSE.md).

Contrôles après extraction :
  - taille ≤ 65536 et multiple raisonnable
  - reset vector valide en 0x0000 (LJMP 0x02)
  - somme 16 bits + signature "BATT/PROGRAM" recherchée dans l'image

Usage :
    python3 extract_b6ac.py -i B6AC_SK_V1.13.exe            # -> firmware_133.bin
    python3 extract_b6ac.py -i x.exe -o mon_firmware.bin
"""
import argparse
import struct
import sys


class PEFile:
    def __init__(self, data):
        self.data = data
        if data[:2] != b"MZ":
            raise ValueError("pas un exe (magic MZ absent)")
        self.pe_off = struct.unpack_from("<I", data, 0x3C)[0]
        if data[self.pe_off:self.pe_off + 4] != b"PE\x00\x00":
            raise ValueError("signature PE absente")
        # IMAGE_FILE_HEADER
        fh = self.pe_off + 4
        self.n_sections = struct.unpack_from("<H", data, fh + 2)[0]
        opt_size = struct.unpack_from("<H", data, fh + 16)[0]
        opt = fh + 20
        magic = struct.unpack_from("<H", data, opt)[0]
        if magic not in (0x10B, 0x20B):
            raise ValueError(f"magic optionnel inconnu 0x{magic:04X}")
        # répertoires : index 2 = ressources (PE32 : opt+96 ; PE32+ : opt+112)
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
                self.res_va = vaddr   # VA de la section .rsrc

    def rva_to_off(self, rva):
        for name, vaddr, vsize, rawptr, rawsize in self.sections:
            if vaddr <= rva < vaddr + max(vsize, rawsize):
                off = rawptr + (rva - vaddr)
                if off >= len(self.data):
                    raise ValueError(f"RVA 0x{rva:X} hors fichier")
                return off
        raise ValueError(f"RVA 0x{rva:X} hors sections")

    def res_name(self, rva):
        """Nom de ressource PE : WORD longueur + N×UTF-16 (sans NUL)."""
        off = self.rva_to_off(rva)
        n = struct.unpack_from("<H", self.data, off)[0]
        chars = []
        for i in range(n):
            ch = struct.unpack_from("<H", self.data, off + 2 + i * 2)[0]
            chars.append(chr(ch))
        return "".join(chars)


def walk_resources(pe, rva, level=0, path=()):
    """Parcourt l'arbre (RVA relatifs à la section .rsrc). Retourne
    [(chemin_complet, rva_abs_donnée, taille)] — chemin = (type, id, langue)."""
    base = pe.res_va
    try:
        off = pe.rva_to_off(base + rva)
    except ValueError:
        return []
    if off + 16 > len(pe.data):
        return []
    n_named, n_id = struct.unpack_from("<HH", pe.data, off + 12)
    total = min(n_named + n_id, 64)          # garde-fou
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
        if off_field & 0x80000000:            # sous-répertoire
            found += walk_resources(pe, child, level + 1, path + (name,))
        else:                                 # donnée
            try:
                doff = pe.rva_to_off(base + child)
                if doff + 16 <= len(pe.data):
                    data_rva, size, _cp, _res = struct.unpack_from("<IIII", pe.data, doff)
                    # OffsetToData est ABSOLU dans cet exe (vérifié empiriquement :
                    # 0x2ACB8 → '02 ba 5e…' = LJMP du firmware)
                    found.append((path + (name,), data_rva, size))
            except ValueError:
                pass
    return found


def extract(path):
    pe = PEFile(open(path, "rb").read())
    if not pe.res_rva:
        raise ValueError("aucune section de ressources")
    entries = walk_resources(pe, 0)  # racine de l'arbre = RVA relatif 0

    # firmware = chemin (type "BINARY" ou RCDATA=10, id 133, langue)
    target = None
    for e_path, rva, size in entries:
        if len(e_path) == 3 and e_path[0] in ("BINARY", 10) and e_path[1] == 133:
            target = (e_path, rva, size)
            break
    if target is None:
        # secours : la plus grosse ressource (~taille firmware)
        big = [e for e in entries if e[2] > 50000]
        if not big:
            raise ValueError("ressource firmware introuvable (type BINARY, ID 133)")
        target = max(big, key=lambda e: e[2])

    e_path, rva, size = target
    off = pe.rva_to_off(rva)
    image = pe.data[off:off + size]
    return image, e_path


def checks(data):
    print(f"* ressource : {len(data)} o")
    if len(data) > 65536:
        print("  ⚠ taille > 64 Ko (APROM) — probablement pas la bonne ressource")
    op = data[0] if data else 0
    tgt = (data[1] << 8) | data[2] if len(data) >= 3 else 0
    print(f"* reset vector : {'LJMP' if op == 0x02 else '??'} → 0x{tgt:04X}")
    print(f"* somme 16 bits : 0x{sum(data) & 0xFFFF:04X}")
    for sig, label in ((b"BATT/PROGRAM", "BATT/PROGRAM"),
                       (b"IMAX-B6AC", "IMAX-B6AC"),
                       (b"SYSTEM UPDATE", "SYSTEM UPDATE")):
        if sig in data:
            print(f"* signature trouvée : {label} ✓")
            break
    else:
        print("  ⚠ aucune signature B6AC reconnue — vérifier la ressource")
    if op != 0x02:
        print("  ⚠ le premier octet n'est pas un LJMP — pas un APROM 8051 valide")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("-i", "--input", required=True, help="updater .exe")
    ap.add_argument("-o", "--output", help="fichier de sortie (défaut : <exe>_firmware.bin)")
    args = ap.parse_args()

    image, tname = extract(args.input)
    out = args.output or (args.input.rsplit(".", 1)[0] + "_firmware.bin")
    open(out, "wb").write(image)
    print(f"* ressource '{tname}' extraite de {args.input}")
    checks(image)
    print(f"\n✓ écrit dans {out}")
    print(f"* flash ensuite : python3 firmware_update.py -i {out}")


if __name__ == "__main__":
    main()
