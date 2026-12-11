#!/usr/bin/env python3
"""Teste diferencial: para cada gancho, executa a janela [movh.a ... lea] do codigo ORIGINAL e do MODIFICADO
(tabela RAM = 0) com registradores/RAM aleatorios e compara todos os registradores e a RAM escrita."""
import json, os, random, re, sys, importlib
from unicorn import *
from unicorn.tricore_const import *
HERE = os.path.dirname(os.path.abspath(__file__))
ori_path, novo_path, listing = sys.argv[1], sys.argv[2], sys.argv[3]
ori, novo = open(ori_path, "rb").read(), open(novo_path, "rb").read()
rep = json.load(open(os.path.join(os.path.dirname(novo_path), "relatorio_ganchos.json")))["sites"]
L = [l.rstrip("\n").split(" ", 1) for l in open(listing)]
pc = [int(a, 16) for a, _ in L]; tx = [t for _, t in L]; where = {p: i for i, p in enumerate(pc)}
A = [getattr(__import__("unicorn.tricore_const", fromlist=["x"]), f"UC_TRICORE_REG_A{i}") for i in range(16)]
D = [getattr(__import__("unicorn.tricore_const", fromlist=["x"]), f"UC_TRICORE_REG_D{i}") for i in range(16)]
def run(blob, start, stop, seed):
    rnd = random.Random(seed)
    uc = Uc(UC_ARCH_TRICORE, UC_MODE_LITTLE_ENDIAN)
    uc.mem_map(0x80000000, 0x400000); uc.mem_write(0x80000000, blob)
    for base, size in ((0xF0000000, 0x400000), (0xB0000000, 0x400000), (0xC0000000, 0x100000), (0xA0000000, 0x400000), (0xD0020000, 0x40000)):
        uc.mem_map(base, size)
    uc.mem_map(0xD0000000, 0x20000); uc.mem_write(0xD0000000, bytes(rnd.randrange(256) for _ in range(0x20000)))
    uc.mem_write(0xD001D200, bytes(1004))                                    # tabela zerada
    for i in range(16):
        if i not in (10, 11): uc.reg_write(A[i], rnd.randrange(0xD0000000, 0xD0010000) & ~3)
        uc.reg_write(D[i], rnd.randrange(1 << 32))
    uc.emu_start(start, stop, count=64)
    regs = [uc.reg_read(A[i]) for i in range(16) if i not in (10, 11)] + [uc.reg_read(D[i]) for i in range(16)]
    ram = bytes(uc.mem_read(0xD0000000, 0x20000))
    return regs, ram, uc.reg_read(UC_TRICORE_REG_PC)
bad = skipped = ok = 0
for r in rep:
    j = where.get(r["pc"])
    if j is None: skipped += 1; continue
    # acha o movh.a do mesmo registrador de origem (ate 8 instr antes)
    i0 = None
    for k in range(j - 1, max(j - 9, 0), -1):
        if re.match(r"^movh\.a a%d,#" % r["s"], tx[k]): i0 = k; break
    if i0 is None: skipped += 1; continue
    janela = tx[i0:j]
    if any(re.match(r"^(call|calla|j|jl|ja|ret|jne|jeq|jge|jlt|jz|jnz|loop)", t) for t in janela[1:]): skipped += 1; continue
    # escrita no registrador entre movh.a e lea invalida a premissa 'alvo'
    if any(re.match(r"^\S+ a%d," % r["s"], t) and not t.startswith(("st.", "cmp")) for t in janela[1:]) or any("[a%d+]" % r["s"] in t for t in janela[1:]):
        print("PREMISSA QUEBRADA: registrador reescrito entre movh.a e lea em 0x%08x" % r["pc"]); bad += 1; continue
    for seed in range(3):
        try: a = run(ori, pc[i0], r["pc"] + 4, seed)
        except UcError: skipped += 1; break          # janela do original nao e executavel isolada
        try: b = run(novo, pc[i0], r["pc"] + 4, seed)
        except UcError: b = None
        if a != b:
            bad += 1
            if bad <= 5: print("DIFERENCA em 0x%08x seed %d: regs iguais=%s ram igual=%s pc %x/%x" % (r["pc"], seed, a[0] == b[0], a[1] == b[1], a[2], b[2]))
            break
    else: ok += 1
print(f"teste diferencial em contexto: {ok} ganchos identicos, {bad} diferencas, {skipped} janelas ignoradas (sem movh.a proximo ou com desvio)")
sys.exit(1 if bad else 0)
