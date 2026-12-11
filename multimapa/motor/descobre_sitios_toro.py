#!/usr/bin/env python3
"""Acha, SO a partir do ORI + desmontagem linear (Ghidra) + lista de mapas, todos os `lea a4,[aS]off` que calculam o
ponteiro de um dos 59 mapas (ld.a aS,[a9]off1 -> tabela de literais na flash em 0x1D08C4 -> janela espelho).
uso: descobre_sitios_toro.py desmontagem.txt ORI.bin LISTA.csv saida.json
A desmontagem e gerada com o Ghidra (script em ../ghidra/).  O resultado (toro_sitios.json) fica versionado: o gerador
`toro.py` NAO precisa do Ghidra, ele so reconfere cada ponto contra o ORI."""
import sys, os, re, json, struct
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from resolver import Prog
import toro

def main(code, ori_p, csv_p, dest):
    ori = open(ori_p, "rb").read(); P = Prog(code, ori_p)
    mapas = toro.le_mapas(csv_p); p0idx = {m["p0"]: i for i, m in enumerate(mapas)}
    re_lea = re.compile(r"^lea (a\d+),\[(a\d+)\](-?0x[0-9a-f]+)$")
    sit = []
    for i, (pc, t) in enumerate(zip(P.pc, P.tx)):
        m = re_lea.match(t)
        if not m or m.group(1) != "a4": continue
        aS, off = m.group(2), int(m.group(3), 16)
        sym = P.resolve_sym(i, aS)
        if sym is None:   # a base pode ter sido carregada mais longe (funcao longa): procura o ld.a aS,[a9] mais proximo sem redefinicao
            for j in range(i - 1, i - 600, -1):
                mm = re.match(rf"^ld\.a {aS},\[a9\](#?-?0x[0-9a-f]+)$", P.tx[j])
                if mm: sym = ("a9", int(mm.group(1).replace("#", ""), 16), 0); break
                if re.match(rf"^(ld\.a|lea|movh\.a|mov\.a|mov\.aa|mov\.d|add\.a|addsc\.a) {aS},", P.tx[j]): break
        if sym is None or sym[0] != "a9": continue
        lit = struct.unpack_from("<I", ori, toro.LIT_BASE + sym[1])[0]
        alvo = lit + sym[2] + off
        if not (toro.JAN_ENDER <= alvo < toro.JAN_ENDER + 0x200000): continue
        arq = alvo - toro.JAN_ENDER + toro.JAN_ARQ
        if arq in p0idx:
            call = None
            for j in range(i + 1, i + 14):
                tt = P.tx[j]
                if tt.startswith("call "): call = int(tt.split()[1], 16); break
                if tt.startswith(("j ", "ret")): break
            sit.append({"pc": pc, "aS": int(aS[1:]), "off": off, "off1": sym[1], "acc": sym[2], "idx": p0idx[arq], "call": call})
    json.dump(sit, open(dest, "w"), indent=0)
    print(len(sit), "pontos de leitura,", len({s["idx"] for s in sit}), "mapas distintos ->", dest)

if __name__ == "__main__": main(*sys.argv[1:5])
