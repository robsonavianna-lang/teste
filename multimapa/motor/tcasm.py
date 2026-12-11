#!/usr/bin/env python3
"""Montador TriCore minimo (so formas de 32 bits) para o motor de multimapa.

Cobre apenas o que o motor usa. Cada codificador e validado contra a desmontagem real
(Toro 600 mil e F30 500 mil instrucoes) por `verifica_tcasm.py`: o texto do Ghidra e remontado e
os bytes tem que ser identicos aos do arquivo.

Formatos (bit 0 = 1 => 32 bits):
  BOL  op | a<<8 | b<<12 | off16 = {w[31:28],w[21:16],w[27:22]}      (ld/st/lea com [Ab]off16)
  RLC  op | a<<8 | c16<<12 | c<<28                                    (mov, movh, movh.a, addi)
  RC   op | a<<8 | c9<<12 | op2<<21 | c<<28                           (and/or/xor/sh/add/eq... com const9)
  RR   op | a<<8 | b<<12 | op2<<20 | c<<28
  BRC  op | a<<8 | k4<<12 | disp15<<16 | (neg<<31)                     (jeq/jne/jlt/jge ... Da,#k4)
  BRR  op | a<<8 | b<<12 | disp15<<16 | (neg<<31)                     (jeq/jne/jge ... Da,Db / jz.a / jnz.a)
  J    0x1D | disp24 (bits 31:16 = d[15:0], bits 15:8 = d[23:16])
"""
import re, struct

def s(v, bits):  # inteiro com sinal -> campo sem sinal
    assert -(1 << (bits - 1)) <= v < (1 << bits), (v, bits)
    return v & ((1 << bits) - 1)

def bol(op, a, b, off):
    o = s(off, 16)
    return (((o >> 6) & 0xF) << 28) | (((o >> 10) & 0x3F) << 22) | ((o & 0x3F) << 16) | (b << 12) | (a << 8) | op
def rlc(op, a, c, const16, signed=True):
    return (c << 28) | (s(const16, 16) << 12 if signed else (const16 & 0xFFFF) << 12) | (a << 8) | op
def rc(op, op2, a, c, const9):
    return (c << 28) | (op2 << 21) | (s(const9, 9) << 12) | (a << 8) | op
def rr(op, op2, a, b, c):
    return (c << 28) | (op2 << 20) | (b << 12) | (a << 8) | op
def brc(op, a, k4, disp, neg):
    return (neg << 31) | (s(disp, 15) << 16) | (s(k4, 4) << 12) | (a << 8) | op
def brr(op, a, b, disp, neg):
    return (neg << 31) | (s(disp, 15) << 16) | (b << 12) | (a << 8) | op
def jmp(disp):
    d = s(disp, 24)
    return ((d & 0xFFFF) << 16) | ((d >> 16) << 8) | 0x1D

# mnemonico -> (opcode BOL)
LD = {"ld.b": 0x79, "ld.bu": 0x39, "ld.h": 0xC9, "ld.hu": 0xB9, "ld.w": 0x19, "ld.a": 0x99}   # BOL
LD_BO = {"ld.b": 0x20, "ld.bu": 0x21, "ld.h": 0x22, "ld.hu": 0x23, "ld.w": 0x24, "ld.a": 0x26}  # BO op1=0x09, base+off10
ST_BO = {"st.b": 0x20, "st.h": 0x22, "st.w": 0x24, "st.a": 0x26}                                  # BO op1=0x89
def bo(op1, op2, a, b, off):
    o = s(off, 10)
    return (((o >> 6) & 0xF) << 28) | (op2 << 22) | ((o & 0x3F) << 16) | (b << 12) | (a << 8) | op1
ST = {"st.b": 0xE9, "st.h": 0xF9, "st.w": 0x59, "st.a": 0xB5}
RCOPS = {"and": (0x8F, 0x08), "or": (0x8F, 0x0A), "xor": (0x8F, 0x0C), "sh": (0x8F, 0x00), "add": (0x8B, 0x00),
         "eq": (0x8B, 0x10), "ne": (0x8B, 0x11), "lt": (0x8B, 0x12), "ge": (0x8B, 0x14)}
RROPS = {"and": (0x0F, 0x08), "or": (0x0F, 0x0A), "xor": (0x0F, 0x0C), "add": (0x0B, 0x00), "sub": (0x0B, 0x08),
         "eq": (0x0B, 0x10), "ne": (0x0B, 0x11), "lt": (0x0B, 0x12), "ge": (0x0B, 0x14), "sh": (0x0F, 0x00)}
# saltos reg/const: (op, neg)
BRC = {"jeq": (0xDF, 0), "jne": (0xDF, 1), "jlt": (0xBF, 0), "jge": (0xFF, 0)}   # const4 com sinal
BRCU = {"jlt.u": (0xBF, 1), "jge.u": (0xFF, 1)}                                   # const4 sem sinal
BRR = {"jeq": (0x5F, 0), "jne": (0x5F, 1), "jlt": (0x3F, 0), "jge": (0x7F, 0), "jlt.u": (0x3F, 1), "jge.u": (0x7F, 1)}

# ABS: op | a<<8 | off[17:14]<<12 | off[5:0]<<16 | off[13:10]<<22 | op2<<26 | off[9:6]<<28 ; endereco = {off[17:14], 14'b0, off[13:0]}
LD_ABS = {"ld.b": (0x05, 0), "ld.bu": (0x05, 1), "ld.h": (0x05, 2), "ld.hu": (0x05, 3), "ld.w": (0x85, 0), "ld.a": (0x85, 2)}
ST_ABS = {"st.b": (0x25, 0), "st.h": (0x25, 2), "st.w": (0xA5, 0), "st.a": (0xA5, 2)}
def absf(op, op2, a, addr):
    assert addr & 0x0FFFC000 == 0, hex(addr)
    o = ((addr >> 28) << 14) | (addr & 0x3FFF)
    return (((o >> 6) & 0xF) << 28) | (op2 << 26) | (((o >> 10) & 0xF) << 22) | ((o & 0x3F) << 16) | ((o >> 14) << 12) | (a << 8) | op

def reg(t, k):
    m = re.fullmatch(k + r"(\d+)", t.strip()); assert m, t
    n = int(m.group(1)); assert 0 <= n < 16; return n
def num(t):
    t = t.strip().lstrip("#"); return int(t, 16) if "0x" in t.lower() else int(t)

def assemble_one(text, pc, labels=None, prefer="bo"):
    """Monta uma instrucao (texto no estilo Ghidra). Alvos de salto: endereco absoluto ou rotulo. Devolve 4 bytes."""
    labels = labels or {}
    m = re.match(r"^(\S+)\s*(.*)$", text.strip()); mn, ops = m.group(1), m.group(2)
    def tgt(t):
        t = t.strip()
        return labels[t] if t in labels else num(t)
    def disp(t, bits_halfwords=True):
        d = tgt(t) - pc; assert d % 2 == 0, (text, d); return d // 2
    m3 = re.fullmatch(r"(ld\.\w+) ([da]\d+),(0x[0-9a-fA-F]+)", text.strip())
    if m3 and m3.group(1) in LD_ABS:
        op, op2 = LD_ABS[m3.group(1)]
        return struct.pack("<I", absf(op, op2, reg(m3.group(2), "a" if m3.group(1) == "ld.a" else "d"), int(m3.group(3), 16)))
    m3 = re.fullmatch(r"(st\.\w+) (0x[0-9a-fA-F]+),([da]\d+)", text.strip())
    if m3 and m3.group(1) in ST_ABS:
        op, op2 = ST_ABS[m3.group(1)]
        return struct.pack("<I", absf(op, op2, reg(m3.group(3), "a" if m3.group(1) == "st.a" else "d"), int(m3.group(2), 16)))
    if mn in LD or mn in ST:
        if mn in LD:
            m2 = re.fullmatch(r"([da]\d+),\[(a\d+)\]#?(-?(?:0x[0-9a-fA-F]+|\d+))", ops.strip())
            r, b, off = reg(m2.group(1), mn == "ld.a" and "a" or "d"), reg(m2.group(2), "a"), num(m2.group(3))
            if prefer == "bo" and -512 <= off < 512:
                return struct.pack("<I", bo(0x09, LD_BO[mn], r, b, off))
            return struct.pack("<I", bol(LD[mn], r, b, off))
        m2 = re.fullmatch(r"\[(a\d+)\]#?(-?(?:0x[0-9a-fA-F]+|\d+)),([da]\d+)", ops.strip())
        b, off, r = reg(m2.group(1), "a"), num(m2.group(2)), reg(m2.group(3), mn == "st.a" and "a" or "d")
        if prefer == "bo" and -512 <= off < 512 and mn in ST_BO:
            return struct.pack("<I", bo(0x89, ST_BO[mn], r, b, off))
        return struct.pack("<I", bol(ST[mn], r, b, off))
    if mn == "lea":
        m2 = re.fullmatch(r"(a\d+),\[(a\d+)\](-?(?:0x[0-9a-fA-F]+|\d+))", ops.strip())
        a_, b_, o_ = reg(m2.group(1), "a"), reg(m2.group(2), "a"), num(m2.group(3))
        if prefer == "bo" and -512 <= o_ < 512:
            return struct.pack("<I", bo(0x49, 0x28, a_, b_, o_))
        return struct.pack("<I", bol(0xD9, a_, b_, o_))
    if mn in ("mov", "movh", "movh.a", "addi"):
        p = [x.strip() for x in ops.split(",")]
        if mn == "mov":
            return struct.pack("<I", rlc(0x3B, 0, reg(p[0], "d"), num(p[1])))
        if mn == "movh":
            return struct.pack("<I", rlc(0x7B, 0, reg(p[0], "d"), num(p[1]), signed=False))
        if mn == "movh.a":
            return struct.pack("<I", rlc(0x91, 0, reg(p[0], "a"), num(p[1]), signed=False))
        return struct.pack("<I", rlc(0x1B, reg(p[1], "d"), reg(p[0], "d"), num(p[2])))
    if mn in RCOPS or mn in RROPS:
        p = [x.strip() for x in ops.split(",")]
        if len(p) == 3 and p[2].startswith("#") and mn in RCOPS:
            op, op2 = RCOPS[mn]; return struct.pack("<I", rc(op, op2, reg(p[1], "d"), reg(p[0], "d"), num(p[2])))
        if len(p) == 3 and mn in RROPS:
            op, op2 = RROPS[mn]; return struct.pack("<I", rr(op, op2, reg(p[1], "d"), reg(p[2], "d"), reg(p[0], "d")))
    if mn == "j":
        return struct.pack("<I", jmp(disp(ops)))
    if mn == "call":
        return struct.pack("<I", (jmp(disp(ops)) & ~0xFF) | 0x6D)
    if mn in ("jz.a", "jnz.a"):
        p = [x.strip() for x in ops.split(",")]
        return struct.pack("<I", brr(0xBD, reg(p[0], "a"), 0, disp(p[1]), 0 if mn == "jz.a" else 1)) if mn == "jz.a" else \
               struct.pack("<I", (1 << 31) | brr(0xBD, reg(p[0], "a"), 0, disp(p[1]), 0))
    if mn in BRC or mn in BRCU or mn in BRR:
        p = [x.strip() for x in ops.split(",")]
        if p[1].startswith("#") and mn in BRC:
            op, neg = BRC[mn]; return struct.pack("<I", brc(op, reg(p[0], "d"), num(p[1]), disp(p[2]), neg))
        if p[1].startswith("#") and mn in BRCU:
            op, neg = BRCU[mn]; return struct.pack("<I", (neg << 31) | (s(disp(p[2]), 15) << 16) | ((num(p[1]) & 0xF) << 12) | (reg(p[0], "d") << 8) | op)
        if not p[1].startswith("#") and mn in BRR:
            op, neg = BRR[mn]; return struct.pack("<I", brr(op, reg(p[0], "d"), reg(p[1], "d"), disp(p[2]), neg))
    raise ValueError("instrucao nao suportada: " + text)

def assemble(prog, base):
    """prog: lista de linhas ('rotulo:' | 'instrucao' | ('.word', v)). Duas passagens (tudo 32 bits)."""
    labels, pc = {}, base
    for ln in prog:
        if isinstance(ln, tuple): pc += 4; continue
        ln = ln.strip()
        if ln.endswith(":"): labels[ln[:-1]] = pc
        elif ln: pc += 4
    out, pc = bytearray(), base
    for ln in prog:
        if isinstance(ln, tuple): out += struct.pack("<I", ln[1] & 0xFFFFFFFF); pc += 4; continue
        ln = ln.strip()
        if not ln or ln.endswith(":"): continue
        out += assemble_one(ln, pc, labels); pc += 4
    return bytes(out), labels
