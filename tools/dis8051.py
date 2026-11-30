#!/usr/bin/env python3
"""8051 (MCS-51) disassembler with recursive flow tracking.

Usage: python3 dis8051.py <image.bin> [--base 0] [--out PREFIX]

Produces:
  <prefix>.dis.txt   fully annotated listing (reachable code + data)
  <prefix>.xref.txt  index: functions, strings, tables, xrefs
  <prefix>.const.txt constant report (immediates) to spot thresholds
"""
import sys, re, argparse
from collections import defaultdict

from i18n import setup, T
setup()

# ---------------------------------------------------------------- opcode table
# (mnemonic, length, format). formats: A, direct, imm, imm16, bit, rel,
# @Ri, Rn, @DPTR, @Apc, @Adptr, C, AB, none, addr11, addr16, bitinv
OPS = {}
def _def(opcodes, mn, ln, fmt):
    for op in opcodes:
        OPS[op] = (mn, ln, fmt)

_def([0x00], "NOP", 1, "none")
_def([0x01, 0x21, 0x41, 0x61, 0x81, 0xA1, 0xC1, 0xE1], "AJMP", 2, "addr11")
_def([0x11, 0x31, 0x51, 0x71, 0x91, 0xB1, 0xD1, 0xF1], "ACALL", 2, "addr11")
_def([0x02], "LJMP", 3, "addr16")
_def([0x12], "LCALL", 3, "addr16")
_def([0x22], "RET", 1, "none")
_def([0x32], "RETI", 1, "none")
_def([0x03], "RR", 1, "A")
_def([0x13], "RRC", 1, "A")
_def([0x23], "RL", 1, "A")
_def([0x33], "RLC", 1, "A")
_def([0x04], "INC", 1, "A")
_def([0x14], "DEC", 1, "A")
_def([0x84], "DIV", 1, "AB")
_def([0xA4], "MUL", 1, "AB")
_def([0xC4], "SWAP", 1, "A")
_def([0xD4], "DA", 1, "A")
_def([0xE4], "CLR", 1, "A")
_def([0xF4], "CPL", 1, "A")
_def([0x73], "JMP", 1, "@Adptr")
_def([0x93], "MOVC", 1, "@Adptr")
_def([0x83], "MOVC", 1, "@Apc")
_def([0xA3], "INC", 1, "@DPTR")
_def([0xE0], "MOVX", 1, "@Adptr")
_def([0xF0], "MOVX", 1, "@Adptr")
_def([0xE2, 0xF2], "MOVX", 1, "@Ri0")
_def([0xE3, 0xF3], "MOVX", 1, "@Ri1")
_def([0xC3], "CLR", 1, "C")
_def([0xB3], "CPL", 1, "C")
# generic families
def _fill(mn, fmt, kind):
    pass
def _group(base, mn, fmt, ln=1, opfmt=None):
    # base: dict op -> suffix
    return
# INC/DEC direct/@Ri/Rn
_def([0x05], "INC", 2, "direct")
_def([0x06], "INC", 1, "@Ri0"); _def([0x07], "INC", 1, "@Ri1")
_def([0x15], "DEC", 2, "direct")
_def([0x16], "DEC", 1, "@Ri0"); _def([0x17], "DEC", 1, "@Ri1")
for i in range(8):
    _def([0x08+i], "INC", 1, ("Rn", i))
    _def([0x18+i], "DEC", 1, ("Rn", i))
# ORL/ANL/XRL
_def([0x42], "ORL", 2, "dirA"); _def([0x43], "ORL", 3, "dirimm")
_def([0x44], "ORL", 2, "Aimm"); _def([0x45], "ORL", 2, "Adirect")
_def([0x46], "ORL", 1, "A@Ri0"); _def([0x47], "ORL", 1, "A@Ri1")
_def([0x52], "ANL", 2, "dirA"); _def([0x53], "ANL", 3, "dirimm")
_def([0x54], "ANL", 2, "Aimm"); _def([0x55], "ANL", 2, "Adirect")
_def([0x56], "ANL", 1, "A@Ri0"); _def([0x57], "ANL", 1, "A@Ri1")
_def([0x62], "XRL", 2, "dirA"); _def([0x63], "XRL", 3, "dirimm")
_def([0x64], "XRL", 2, "Aimm"); _def([0x65], "XRL", 2, "Adirect")
_def([0x66], "XRL", 1, "A@Ri0"); _def([0x67], "XRL", 1, "A@Ri1")
for i in range(8):
    _def([0x48+i], "ORL", 1, ("ARn", i))
    _def([0x58+i], "ANL", 1, ("ARn", i))
    _def([0x68+i], "XRL", 1, ("ARn", i))
# ADD/ADDC/SUBB
_def([0x24], "ADD", 2, "Aimm"); _def([0x25], "ADD", 2, "Adirect")
_def([0x26], "ADD", 1, "A@Ri0"); _def([0x27], "ADD", 1, "A@Ri1")
_def([0x34], "ADDC", 2, "Aimm"); _def([0x35], "ADDC", 2, "Adirect")
_def([0x36], "ADDC", 1, "A@Ri0"); _def([0x37], "ADDC", 1, "A@Ri1")
_def([0x94], "SUBB", 2, "Aimm"); _def([0x95], "SUBB", 2, "Adirect")
_def([0x96], "SUBB", 1, "A@Ri0"); _def([0x97], "SUBB", 1, "A@Ri1")
for i in range(8):
    _def([0x28+i], "ADD", 1, ("ARn", i))
    _def([0x38+i], "ADDC", 1, ("ARn", i))
    _def([0x98+i], "SUBB", 1, ("ARn", i))
# sauts conditionnels
_def([0x10], "JBC", 3, "bitrel")
_def([0x20], "JB", 3, "bitrel")
_def([0x30], "JNB", 3, "bitrel")
_def([0x40], "JC", 2, "rel")
_def([0x50], "JNC", 2, "rel")
_def([0x60], "JZ", 2, "rel")
_def([0x70], "JNZ", 2, "rel")
_def([0x80], "SJMP", 2, "rel")
_def([0xB4], "CJNE", 3, "Aimmrel")
_def([0xB5], "CJNE", 3, "Adirrel")
_def([0xB6], "CJNE", 3, "@Ri0immrel")
_def([0xB7], "CJNE", 3, "@Ri1immrel")
for i in range(8):
    _def([0xB8+i], "CJNE", 3, ("Rnimmrel", i))
_def([0xD5], "DJNZ", 3, "dirrel")
for i in range(8):
    _def([0xD8+i], "DJNZ", 2, ("Rnrel", i))
# MOV
_def([0x74], "MOV", 2, "Aimm"); _def([0x75], "MOV", 3, "dirimm")
_def([0x76], "MOV", 2, "@Ri0imm"); _def([0x77], "MOV", 2, "@Ri1imm")
for i in range(8):
    _def([0x78+i], "MOV", 2, ("Rnimm", i))
_def([0x85], "MOV", 3, "dirdirect")
_def([0x86], "MOV", 2, "@Ri0direct"); _def([0x87], "MOV", 2, "@Ri1direct")
for i in range(8):
    _def([0x88+i], "MOV", 2, ("Rndirect", i))
    _def([0xA8+i], "MOV", 2, ("directRn", i))
_def([0x90], "MOV", 3, "dptrimm")
_def([0x92], "MOV", 2, "bitC"); _def([0xA2], "MOV", 2, "Cbit")
_def([0xA6], "MOV", 2, "@Ri0direct"); _def([0xA7], "MOV", 2, "@Ri1direct")
_def([0xE5], "MOV", 2, "Adirect")
_def([0xE6], "MOV", 1, "A@Ri0"); _def([0xE7], "MOV", 1, "A@Ri1")
for i in range(8):
    _def([0xE8+i], "MOV", 1, ("ARn", i))
_def([0xF5], "MOV", 2, "directA")
_def([0xF6], "MOV", 1, "@Ri0A"); _def([0xF7], "MOV", 1, "@Ri1A")
for i in range(8):
    _def([0xF8+i], "MOV", 1, ("RnA", i))
# PUSH/POP/XCH/XCHD/bit
_def([0xC0], "PUSH", 2, "direct"); _def([0xD0], "POP", 2, "direct")
_def([0xC5], "XCH", 2, "Adirect")
_def([0xC6], "XCH", 1, "A@Ri0"); _def([0xC7], "XCH", 1, "A@Ri1")
for i in range(8):
    _def([0xC8+i], "XCH", 1, ("ARn", i))
_def([0xD6], "XCHD", 1, "@Ri0"); _def([0xD7], "XCHD", 1, "@Ri1")
_def([0xC2], "CLR", 2, "bit"); _def([0xD2], "SETB", 2, "bit")
_def([0xB2], "CPL", 2, "bit")
_def([0x72], "ORL", 2, "Cbit"); _def([0xA0], "ORL", 2, "Cbitinv")
_def([0x82], "ANL", 2, "Cbit"); _def([0xB0], "ANL", 2, "Cbitinv")
# A5 reserved
_def([0xA5], "DB", 1, "none")

SFR = {0x80:"P0",0x81:"SP",0x82:"DPL",0x83:"DPH",0x87:"PCON",0x88:"TCON",0x89:"TMOD",
 0x8A:"TL0",0x8B:"TL1",0x8C:"TH0",0x8D:"TH1",0x90:"P1",0x98:"SCON",0x99:"SBUF",
 0xA0:"P2",0xA8:"IE",0xB0:"P3",0xB8:"IP",0xC8:"T2CON",0xC9:"T2MOD",0xCA:"RCAP2L",
 0xCB:"RCAP2H",0xCC:"TL2",0xCD:"TH2",0xD0:"PSW",0xE0:"ACC",0xF0:"B"}

def sfr_name(d):
    if d in SFR: return SFR[d]
    return None

def bit_name(b):
    d = 0x20 + (b >> 3) if b < 0x30 else b & 0xF8
    n = b & 7 if b < 0x30 else (b & 7)
    if b >= 0x80:
        base = b & 0xF8
        nm = sfr_name(base)
        if nm: return f"{nm}.{n}"
        return f"bit 0x{b:02X}"
    return f"0x{d:02X}.{n}"

# ---------------------------------------------------------------- disassembly
class Dis:
    def __init__(self, data, base=0):
        self.d = data
        self.base = base
        self.size = len(data)
        self.code = bytearray(self.size)   # 1 = atteint comme code
        self.labels = {}                   # addr -> (type, name)
        self.calls = set()                 # called addrs (LCALL/ACALL)
        self.jumps = set()                 # local branch addrs
        self.func_start = set()
        self.dptr_refs = defaultdict(set)  # addr cible -> set de sites
        self.jmptables = set()             # sites JMP @A+DPTR
        self.unresolved = set()

    def decode(self, pc):
        """returns (mn, ln, fmt, raw operands) or None if invalid."""
        if pc < 0 or pc >= self.size: return None
        op = self.d[pc]
        if op not in OPS: return None
        mn, ln, fmt = OPS[op]
        if pc + ln > self.size: return None
        return (mn, ln, fmt, self.d[pc:pc+ln])

    def target_of(self, pc, mn, ln, fmt, b):
        """branch target address, or None."""
        if fmt == "addr16":
            return (b[1] << 8) | b[2]
        if fmt == "addr11":
            return ((pc + 2) & 0xF800) | ((b[0] & 0xE0) << 3) | b[1]
        if fmt == "rel":
            return (pc + 2 + ((b[1] ^ 0x80) - 0x80)) & 0xFFFF
        if fmt in ("bitrel",):
            return (pc + 3 + ((b[2] ^ 0x80) - 0x80)) & 0xFFFF
        if fmt in ("Aimmrel", "Adirrel", "@Ri0immrel", "@Ri1immrel") or isinstance(fmt, tuple) and fmt[0] == "Rnimmrel":
            return (pc + 3 + ((b[ln-1] ^ 0x80) - 0x80)) & 0xFFFF
        if isinstance(fmt, tuple) and fmt[0] == "dirrel":
            return (pc + 3 + ((b[2] ^ 0x80) - 0x80)) & 0xFFFF
        if isinstance(fmt, tuple) and fmt[0] == "Rnrel":
            return (pc + 2 + ((b[1] ^ 0x80) - 0x80)) & 0xFFFF
        return None

    def walk(self, entry):
        stack = [entry]
        seen = set()
        while stack:
            pc = stack.pop()
            while True:
                if pc in seen or pc < 0 or pc >= self.size: break
                dec = self.decode(pc)
                if dec is None:
                    self.unresolved.add(pc); break
                mn, ln, fmt, b = dec
                seen.add(pc)
                self.code[pc] = 1
                for k in range(1, ln):
                    self.code[pc+k] = 1
                tgt = self.target_of(pc, mn, ln, fmt, b)
                nxt = pc + ln
                if mn in ("LJMP", "AJMP"):
                    if tgt is not None and tgt < self.size:
                        stack.append(tgt)
                    break
                if mn in ("RET", "RETI"):
                    break
                if mn in ("LCALL", "ACALL"):
                    if tgt is not None and tgt < self.size:
                        self.calls.add(tgt)
                        self.func_start.add(tgt)
                        stack.append(tgt)
                    pc = nxt; continue
                if mn == "JMP" and fmt == "@Adptr":
                    self.jmptables.add(pc); break
                if tgt is not None and mn not in ("LCALL", "ACALL") and tgt < self.size:
                    self.jumps.add(tgt)
                    stack.append(tgt)
                if mn == "MOV" and fmt == "dptrimm":
                    d = (b[1] << 8) | b[2]
                    if d < self.size:
                        self.dptr_refs[d].add(pc)
                pc = nxt

    def run(self, entries):
        for e in entries:
            self.walk(e)
        for t in self.jumps:
            if t < self.size: self.labels.setdefault(t, ("loc", None))
        for c in self.calls:
            if c < self.size: self.labels.setdefault(c, ("sub", None))
        # name the functions
        i = 0
        self.func_list = []
        for c in sorted(self.calls):
            i += 1
            self.labels[c] = ("sub", f"sub_{c:04X}")
            self.func_list.append(c)

    # ------------------------------------------------ rendu
    def fmt_operand(self, pc, mn, ln, fmt, b):
        sfx = ""
        if fmt == "none": return ""
        if fmt == "A": return "A"
        if fmt == "C": return "C"
        if fmt == "AB": return "AB"
        if fmt == "@Adptr":
            if mn == "MOVX":
                return "A,@DPTR" if b[0] == 0xE0 else "@DPTR,A"
            if mn == "MOVC": return "A,@A+DPTR"
            if mn == "JMP": return "@A+DPTR"
            return "@DPTR"
        if fmt == "@DPTR": return "DPTR"
        if fmt == "@Apc": return "A,@A+PC"
        if fmt == "@Ri0":
            if mn == "MOVX": return "A,@R0" if b[0] == 0xE2 else "@R0,A"
            return "@R0"
        if fmt == "@Ri1":
            if mn == "MOVX": return "A,@R1" if b[0] == 0xE3 else "@R1,A"
            return "@R1"
        if isinstance(fmt, tuple) and fmt[0] == "Rn": return f"R{fmt[1]}"
        if fmt == "direct":
            d = b[1]; nm = sfr_name(d)
            return nm if nm else f"0x{d:02X}"
        if fmt == "imm": return f"#0x{b[1]:02X}"
        if fmt == "imm16": return f"#0x{(b[1]<<8)|b[2]:04X}"
        if fmt == "dptrimm":
            v = (b[1]<<8)|b[2]
            tag = ""
            if v < self.size and self.dptr_refs.get(v):
                if self.code[v]: tag = "  ; -> code"
                else: tag = "  ; -> data"
            return f"#0x{v:04X}{tag}"
        if fmt == "rel":
            t = (pc + 2 + ((b[1] ^ 0x80) - 0x80)) & 0xFFFF
            return f"0x{t:04X}"
        if fmt == "addr16":
            return f"0x{(b[1]<<8)|b[2]:04X}"
        if fmt == "addr11":
            t = ((pc+2) & 0xF800) | ((b[0] & 0xE0) << 3) | b[1]
            return f"0x{t:04X}"
        if fmt == "bit":
            return bit_name(b[1])
        if fmt == "bitrel":
            t = (pc + 3 + ((b[2] ^ 0x80) - 0x80)) & 0xFFFF
            return f"{bit_name(b[1])},0x{t:04X}"
        if fmt == "Cbit": return f"C,{bit_name(b[1])}"
        if fmt == "Cbitinv": return f"C,/{bit_name(b[1])}"
        if fmt == "bitC": return f"{bit_name(b[1])},C"
        if fmt == "dirA":
            d = b[1]; nm = sfr_name(d)
            return (nm if nm else f"0x{d:02X}") + ",A"
        if fmt == "dirimm":
            d = b[1]; nm = sfr_name(d)
            return f"{nm if nm else '0x%02X' % d},#0x{b[2]:02X}"
        if fmt == "Aimm": return f"A,#0x{b[1]:02X}"
        if fmt == "Adirect":
            d = b[1]; nm = sfr_name(d)
            return f"A,{nm if nm else '0x%02X' % d}"
        if fmt == "A@Ri0": return "A,@R0"
        if fmt == "A@Ri1": return "A,@R1"
        if isinstance(fmt, tuple) and fmt[0] == "ARn": return f"A,R{fmt[1]}"
        if fmt == "dirrel":
            t = (pc + 3 + ((b[2] ^ 0x80) - 0x80)) & 0xFFFF
            d = b[1]; nm = sfr_name(d)
            return f"{nm if nm else '0x%02X' % d},0x{t:04X}"
        if fmt == "Aimmrel":
            t = (pc + 3 + ((b[2] ^ 0x80) - 0x80)) & 0xFFFF
            return f"A,#0x{b[1]:02X},0x{t:04X}"
        if fmt == "Adirrel":
            t = (pc + 3 + ((b[2] ^ 0x80) - 0x80)) & 0xFFFF
            d = b[1]; nm = sfr_name(d)
            return f"A,{nm if nm else '0x%02X' % d},0x{t:04X}"
        if fmt == "@Ri0immrel":
            t = (pc + 3 + ((b[2] ^ 0x80) - 0x80)) & 0xFFFF
            return f"@R0,#0x{b[1]:02X},0x{t:04X}"
        if fmt == "@Ri1immrel":
            t = (pc + 3 + ((b[2] ^ 0x80) - 0x80)) & 0xFFFF
            return f"@R1,#0x{b[1]:02X},0x{t:04X}"
        if isinstance(fmt, tuple) and fmt[0] == "Rnimmrel":
            t = (pc + 3 + ((b[2] ^ 0x80) - 0x80)) & 0xFFFF
            return f"R{fmt[1]},#0x{b[1]:02X},0x{t:04X}"
        if isinstance(fmt, tuple) and fmt[0] == "Rnrel":
            t = (pc + 2 + ((b[1] ^ 0x80) - 0x80)) & 0xFFFF
            return f"R{fmt[1]},0x{t:04X}"
        if fmt == "dirdirect":
            d1, d2 = b[1], b[2]
            n1, n2 = sfr_name(d1), sfr_name(d2)
            return f"{n1 if n1 else '0x%02X' % d1},{n2 if n2 else '0x%02X' % d2}"
        if fmt == "@Ri0direct":
            d = b[1]; nm = sfr_name(d)
            return f"@R0,{nm if nm else '0x%02X' % d}"
        if fmt == "@Ri1direct":
            d = b[1]; nm = sfr_name(d)
            return f"@R1,{nm if nm else '0x%02X' % d}"
        if isinstance(fmt, tuple) and fmt[0] == "Rndirect":
            d = b[1]; nm = sfr_name(d)
            return f"{nm if nm else '0x%02X' % d},R{fmt[1]}"
        if isinstance(fmt, tuple) and fmt[0] == "directRn":
            d = b[1]; nm = sfr_name(d)
            return f"R{fmt[1]},{nm if nm else '0x%02X' % d}"
        if isinstance(fmt, tuple) and fmt[0] == "Rnimm": return f"R{fmt[1]},#0x{b[1]:02X}"
        if fmt == "@Ri0imm": return "@R0,#0x%02X" % b[1]
        if fmt == "@Ri1imm": return "@R1,#0x%02X" % b[1]
        if fmt == "Adirect": pass
        if fmt == "directA":
            d = b[1]; nm = sfr_name(d)
            return f"{nm if nm else '0x%02X' % d},A"
        if fmt == "@Ri0A": return "@R0,A"
        if fmt == "@Ri1A": return "@R1,A"
        if isinstance(fmt, tuple) and fmt[0] == "RnA": return f"R{fmt[1]},A"
        if fmt == "A@Ri0": return "A,@R0"
        if fmt == "A@Ri1": return "A,@R1"
        return "?"

    def render(self):
        out = []
        out.append(T("; 8051 disassembly — {n} bytes, base {base}",
                     n=self.size, base=hex(self.base)))
        out.append(T("; reachable code: {c} bytes; data: {d}",
                     c=sum(self.code), d=self.size - sum(self.code)))
        out.append("")
        pc = 0
        while pc < self.size:
            if pc in self.labels:
                t, nm = self.labels[pc]
                if t == "sub":
                    out.append(T("\n; ---------------- function {nm} ----------------",
                                 nm=nm))
                elif nm:
                    out.append(f"{nm}:")
                else:
                    out.append(f"loc_{pc:04X}:")
            if self.code[pc]:
                dec = self.decode(pc)
                if dec is None:
                    out.append(f"  {pc:04X}: {self.d[pc]:02X}          ??")
                    pc += 1; continue
                mn, ln, fmt, b = dec
                ops = self.fmt_operand(pc, mn, ln, fmt, b)
                cmt = ""
                if mn == "MOV" and fmt == "dptrimm":
                    v = (b[1]<<8)|b[2]
                    if v < self.size:
                        s = self.string_at(v)
                        if s: cmt = f'  ; "{s[:48]}"'
                        elif not self.code[v]: cmt = T("  ; data @0x{a:04X}", a=v)
                raw = " ".join(f"{x:02X}" for x in b)
                out.append(f"  {pc:04X}: {raw:<9} {mn:<5} {ops}{cmt}")
                pc += ln
            else:
                pc += self.data_row(pc, out)
        return "\n".join(out)

    def data_row(self, pc, out):
        # groups the non-code bytes in lines of 16 with ascii if string
        end = pc
        while end < self.size and not self.code[end]:
            end += 1
            if end - pc >= 16: break
        n = end - pc
        chunk = self.d[pc:pc+n]
        ascii_s = "".join(chr(c) if 32 <= c < 127 else "." for c in chunk)
        hexs = " ".join(f"{c:02X}" for c in chunk)
        out.append(f"  {pc:04X}: {hexs:<47} |{ascii_s}|")
        return n

    def string_at(self, addr, maxlen=64):
        s = ""
        i = addr
        while i < self.size and self.d[i] != 0 and len(s) < maxlen:
            c = self.d[i]
            if not (32 <= c < 127): return None
            s += chr(c); i += 1
        return s if len(s) >= 3 else None

# ---------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("image")
    ap.add_argument("--base", type=lambda x: int(x,0), default=0,
                    help=T("image base address (default 0)"))
    ap.add_argument("--out", default=None, help=T("output prefix (default: <image>)"))
    args = ap.parse_args()
    data = open(args.image, "rb").read()
    out = args.out or args.image.rsplit(".",1)[0]

    dis = Dis(data, args.base)
    entries = [0]
    # 8051 interrupt vectors: only if LJMP/AJMP/LCALL present
    for v in (0x0003,0x000B,0x0013,0x001B,0x0023,0x002B,0x0033,0x003B):
        if v+3 <= len(data) and data[v] in (0x02,0x12,0x01,0x21,0x41,0x61,0x81,0xA1,0xC1,0xE1):
            entries.append(v)
    dis.run(entries)

    with open(out + ".dis.txt", "w") as f:
        f.write(dis.render())

    # ---- xref report
    lines = []
    lines.append(T("== {img}: {n} bytes, {f} LCALL functions detected ==",
                   img=args.image, n=len(data), f=len(dis.func_list)))
    lines.append("")
    lines.append(T("-- functions (address, called from n sites, size until next flow jump) --"))
    call_xrefs = defaultdict(list)
    # rescan the LCALLs for xrefs
    pc = 0
    while pc < len(data):
        if dis.code[pc]:
            dec = dis.decode(pc)
            if dec:
                mn, ln, fmt, b = dec
                if mn in ("LCALL","ACALL"):
                    t = dis.target_of(pc, mn, ln, fmt, b)
                    if t is not None: call_xrefs[t].append(pc)
                pc += ln; continue
        pc += 1
    for f in sorted(dis.func_list):
        lines.append(f"  sub_{f:04X}  ({T('{n} call(s): {sites}',
                       n=len(call_xrefs.get(f, [])),
                       sites=', '.join(hex(x) for x in call_xrefs.get(f, [])[:8]))})")
    lines.append("")
    lines.append(T("-- referenced strings (immediate DPTR) --"))
    for t in sorted(dis.dptr_refs):
        s = dis.string_at(t)
        if s:
            lines.append(T('  0x{t:04X}: "{s}"  <- from {sites}',
                           t=t, s=s[:60],
                           sites=", ".join(hex(x) for x in sorted(dis.dptr_refs[t]))))
    lines.append("")
    lines.append(T("-- referenced data tables (DPTR to non-code area, >= 8 bytes) --"))
    shown = set()
    for t in sorted(dis.dptr_refs):
        if dis.code[t] or t in shown: continue
        shown.add(t)
        end = t
        while end < len(data) and not dis.code[end]: end += 1
        if end - t >= 8:
            chunk = data[t:min(t+24,end)]
            lines.append(T("  0x{a:04X}..0x{b:04X} ({n} bytes) <- from {sites}",
                           a=t, b=end-1, n=end-t,
                           sites=", ".join(hex(x) for x in sorted(dis.dptr_refs[t]))))
            lines.append("      " + " ".join(f"{c:02X}" for c in chunk))
    lines.append("")
    lines.append(T("-- JMP @A+DPTR sites (switch tables): {sites} --",
                   sites=", ".join(hex(x) for x in sorted(dis.jmptables)) or T("none")))
    with open(out + ".xref.txt", "w") as f:
        f.write("\n".join(lines))

    # ---- constantes
    imm_count = defaultdict(int); imm_ctx = defaultdict(list)
    pc = 0
    while pc < len(data):
        if dis.code[pc]:
            dec = dis.decode(pc)
            if dec:
                mn, ln, fmt, b = dec
                val = None
                if fmt == "imm" or fmt == "Aimm": val = b[1]
                elif fmt == "dirimm": val = b[2]
                elif fmt == "imm16" or fmt == "dptrimm": val = (b[1]<<8)|b[2]
                elif fmt == "Aimmrel": val = b[1]
                elif isinstance(fmt, tuple) and fmt[0] in ("Rnimm","Rnimmrel"): val = b[1]
                if val is not None and val >= 2:
                    imm_count[val] += 1
                    if len(imm_ctx[val]) < 4: imm_ctx[val].append(pc)
                pc += ln; continue
        pc += 1
    with open(out + ".const.txt", "w") as f:
        f.write(T("== constants >= 2, by decreasing frequency ==") + "\n")
        for v, n in sorted(imm_count.items(), key=lambda kv: -kv[1]):
            if n < 2: continue
            f.write(f"  {v:5d} (0x{v:04X}) x{n:<3} @ {', '.join(hex(x) for x in imm_ctx[v])}\n")
    print(T("code={c} data={d} functions={f}",
            c=sum(dis.code), d=len(data)-sum(dis.code), f=len(dis.func_list)))

if __name__ == "__main__":
    main()
