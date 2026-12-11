#!/usr/bin/env python3
"""Valida o montador tcasm contra a desmontagem de um bin real: remonta cada linha de 32 bits e compara os bytes.
uso: verifica_tcasm.py <desmontagem.txt> <bin> [base=0x80000000]"""
import sys, re, collections
sys.path.insert(0, __file__.rsplit("/", 1)[0])
import tcasm
code, binp = sys.argv[1], sys.argv[2]
base = int(sys.argv[3], 16) if len(sys.argv) > 3 else 0x80000000
data = open(binp, "rb").read()
ok = collections.Counter(); bad = collections.Counter(); uns = collections.Counter(); ex = {}
for ln in open(code):
    ln = ln.rstrip("\n")
    p = ln.split(" ", 1)
    if len(p) < 2: continue
    pc = int(p[0], 16); text = p[1]
    off = pc - base
    if off < 0 or off + 4 > len(data) or not (data[off] & 1): continue
    mn = text.split()[0]
    try:
        got = tcasm.assemble_one(text, pc, prefer="bo")
        alt = tcasm.assemble_one(text, pc, prefer="bol")
    except (ValueError, AssertionError, AttributeError, KeyError):
        uns[mn] += 1; continue
    if data[off:off + 4] in (got, alt): ok[mn] += 1
    else:
        bad[mn] += 1; ex.setdefault(mn, (hex(pc), text, got.hex(), data[off:off+4].hex()))
print("OK  :", sum(ok.values()), dict(ok))
print("ERRO:", sum(bad.values()), dict(bad))
for k, v in ex.items(): print("  ex", k, v)
print("nao suportado (32 bits):", dict(uns))
