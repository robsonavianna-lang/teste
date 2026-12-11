#!/usr/bin/env python3
"""Teste de ponta a ponta (Unicorn): chama as funcoes REAIS de interpolacao do ORI (0x800A726C = curva, 0x800A7286 = mapa 2-D)
com o ponteiro ORIGINAL de cada mapa e com o ponteiro de cada copia (posicoes 2-4) e compara o resultado.
uso: valida_lookup.py SAIDA.bin LISTA.csv"""
import sys, os, json, struct, random
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import toro, tcasm
from unicorn import *
from unicorn.tricore_const import *
import unicorn.tricore_const as C

def regs(n, k): return getattr(C, f"UC_TRICORE_REG_{k}{n}")

def main(out_p, csv_p, sit_p):
    out = open(out_p, "rb").read(); mapas = toro.le_mapas(csv_p); sitios = json.load(open(sit_p))
    rnd = random.Random(3)
    uc = Uc(UC_ARCH_TRICORE, UC_MODE_LITTLE_ENDIAN)
    uc.mem_map(0x80000000, 0x400000); uc.mem_write(0x80000000, out)
    uc.mem_map(0x80800000, 0x200000); uc.mem_write(0x80800000, out[0x200000:])      # janela espelho dos mapas
    uc.mem_map(0xD0000000, 0x20000); uc.mem_map(0xB0000000, 0x10000); uc.mem_map(0xF0000000, 0x10000)
    # CSA (call/ret): 40 areas de contexto
    csa0 = 0xD0012000; n = 40
    link = lambda a: ((a >> 28) << 16) | ((a >> 6) & 0xFFFF)
    for i in range(n):
        a = csa0 + 64 * i
        uc.mem_write(a, struct.pack("<I", link(csa0 + 64 * (i + 1)) if i < n - 1 else 0))
    uc.reg_write(C.UC_TRICORE_REG_FCX, link(csa0)); uc.reg_write(C.UC_TRICORE_REG_LCX, link(csa0 + 64 * (n - 1)))
    # trampolim fora do bin gravado (so na emulacao): call f ; nop
    tramp = 0x801FE000
    ok = ruim = pulados = 0
    for kind, fn in (("mapa2D", 0x800A7286), ("curva", 0x800A726C)):
        idxs = sorted({s["idx"] for s in sitios if s["call"] == fn})
        for idx in idxs:
            m = mapas[idx]
            orig = [s for s in sitios if s["idx"] == idx and s["call"] == fn][0]
            lit = struct.unpack_from("<I", out, toro.LIT_BASE + orig["off1"])[0]
            p_orig = lit + orig["acc"] + orig["off"]
            # pontos de teste: valores de eixo e arredores
            ax = struct.unpack_from("<%dH" % (m["cols"]), out, m["p0"] + (2 if m["lin"] == 1 else 4))
            teste = [(rnd.choice(list(ax)) + rnd.randrange(-50, 50)) & 0xFFFF for _ in range(12)] if kind == "curva" else None
            for p in range(1, toro.N_POS):
                ptr = struct.unpack_from("<I", out, toro.TABS + p * 236 + 4 * idx)[0]
                for t in range(24):
                    d4 = rnd.randrange(0, 0x7FFF) if kind == "mapa2D" else rnd.choice(teste)
                    d5 = rnd.randrange(0, 0x7FFF)
                    res = []
                    for a4 in (p_orig, ptr):
                        code, _ = tcasm.assemble([f"call {fn:#x}"], tramp)
                        uc.mem_write(tramp, code + b"\xc3" * 8)
                        uc.reg_write(C.UC_TRICORE_REG_PCXI, 0)
                        uc.reg_write(C.UC_TRICORE_REG_FCX, link(csa0)); uc.reg_write(C.UC_TRICORE_REG_LCX, link(csa0 + 64 * (n - 1)))
                        for i in range(n):
                            a = csa0 + 64 * i
                            uc.mem_write(a, struct.pack("<I", link(csa0 + 64 * (i + 1)) if i < n - 1 else 0))
                        uc.reg_write(C.UC_TRICORE_REG_A10, 0xD0011000); uc.reg_write(C.UC_TRICORE_REG_A0, 0xD0008800)
                        uc.reg_write(C.UC_TRICORE_REG_A9, 0x801D08C4)
                        uc.reg_write(C.UC_TRICORE_REG_A4, a4); uc.reg_write(C.UC_TRICORE_REG_D4, d4); uc.reg_write(C.UC_TRICORE_REG_D5, d5)
                        uc.emu_start(tramp, tramp + 4, count=20000)
                        res.append(uc.reg_read(C.UC_TRICORE_REG_D2))
                    if res[0] == res[1]: ok += 1
                    else:
                        ruim += 1
                        if ruim < 6: print("DIF", kind, idx, m["row"]["Name"][:40], p, hex(d4), hex(d5), [hex(x) for x in res])
    print(f"lookup real: {ok} chamadas iguais, {ruim} diferentes")
    return ruim

if __name__ == "__main__":
    sit_p = sys.argv[3] if len(sys.argv) > 3 else os.path.join(os.path.dirname(os.path.abspath(__file__)), "toro_sitios.json")
    sys.exit(1 if main(sys.argv[1], sys.argv[2], sit_p) else 0)
