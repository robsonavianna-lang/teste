#!/usr/bin/env python3
"""Acha, no ORI do Polo (SW 10SW025758, TriCore), os pontos onde o codigo carrega o ponteiro de um grupo de mapas:
        ld.a aD,[a9]off1          (a9 = 0x801E2650 = tabela de literais; 12 valores de off1 = 12 grupos)
e, para cada um, olha o que o codigo faz com o ponteiro nas proximas instrucoes (acessos constantes, indices dinamicos,
chamadas) para saber ate onde a regiao do grupo e lida.
Entrada: desmontagem linear do Ghidra (linhas "enderecohex instrucao") + ORI.  Saida: polo_sitios.json.
uso: descobre_sitios_polo.py DESMONTAGEM.txt ORI.bin [polo_sitios.json]"""
import sys, re, json, struct, collections

A9 = 0x1E2650                      # tabela de literais (arquivo 0x1E2650 = endereco 0x801E2650)
BASE = 0x80000000
# grupos: off1 -> tamanho S da regiao copiada por posicao (valor usado e validado em carro pela referencia de terceiros
# nos espacamentos entre as copias; aqui so e usado como piso, o gerador ainda confere contra o que o codigo le)
GRUPOS = {0x280: 0x1c0, 0x284: 0x570, 0x4d8: 0x980, 0x5e8: 0x1110, 0x820: 0x4d0, 0x82c: 0x400,
          0xae8: 0x210, 0xc18: 0x470, 0xc20: 0xa90, 0xc30: 0xe0, 0xc34: 0x190, 0xc38: 0x410}
SZ = {"b": 1, "bu": 1, "h": 2, "hu": 2, "w": 4, "a": 4, "d": 8, "da": 8, "t": 1, "q": 2, "dd": 8}
A = r"a\d+"
re_ld = re.compile(r"^ld\.a (a\d+),\[a9\](0x[0-9a-f]+)$")
num = lambda s: int(s, 16)


def dest_areg(t):
    m = re.match(r"^(?:lea|mov\.aa|mov\.a|movh\.a|ld\.a|addsc\.a|add\.a|sub\.a|addih\.a|ld\.da) (a\d+)", t)
    return m.group(1) if m else None


def scan(tx, pc, i0, maxn=120):
    """segue o ponteiro carregado em tx[i0] por ate maxn instrucoes; devolve (acessos constantes, flags)."""
    m = re_ld.match(tx[i0]); aD = m.group(1)
    R = {aD: 0}; acc = []; flags = []
    for j in range(i0 + 1, min(i0 + maxn, len(tx))):
        t = tx[j]; mn = t.split()[0]; p = pc[j]
        mm = re.match(rf"^lea ({A}),\[({A})\](-?0x[0-9a-f]+)$", t)
        if mm:
            d, s_, off = mm.group(1), mm.group(2), num(mm.group(3))
            if s_ in R: R[d] = R[s_] + off; acc.append((R[d], 0, "lea", p))
            else: R.pop(d, None)
        else:
            mm = re.match(rf"^mov\.aa ({A}),({A})$", t)
            if mm:
                d, s_ = mm.groups()
                if s_ in R: R[d] = R[s_]
                else: R.pop(d, None)
            else:
                mm = re.match(rf"^(?:addsc\.a|add\.a) ({A}),({A}),", t)
                if mm:
                    d, s_ = mm.groups()
                    if s_ in R: flags.append("dinamico"); R[d] = R[s_]
                    elif d in R: R.pop(d)
                else:
                    mm = re.match(rf"^(ld|st|ldmst|swap|cmpswap)\.?(\w*) .*?\[({A})(\+?)\]#?(-?0x[0-9a-f]+)?", t)
                    if mm:
                        s_ = mm.group(3)
                        if s_ in R:
                            off = num(mm.group(5)) if mm.group(5) else 0
                            if mm.group(4): flags.append("postinc")
                            else: acc.append((R[s_] + off, SZ.get(mm.group(2), 4), mn, p))
                        d = dest_areg(t)
                        if d and d in R and not (d == s_ and mm.group(4)): R.pop(d)
                    else:
                        d = dest_areg(t)
                        if d and d in R: R.pop(d)
        if mn == "mov.d" and re.findall(A, t) and re.findall(A, t)[0] in R: flags.append("ponteiro_vira_inteiro")
        if mn.startswith(("call", "fcall")):
            if any(r in R for r in ("a4", "a5", "a6", "a7")): flags.append("passa_como_argumento")
            for r in list(R):
                if r in ("a2", "a3", "a4", "a5", "a6", "a7"): R.pop(r)
        if mn in ("ret", "j", "ji", "jli"): break
        if not R: break
    return aD, acc, sorted(set(flags))


def main(dump, ori_p, saida):
    ori = open(ori_p, "rb").read()
    L = [l.rstrip("\n").split(" ", 1) for l in open(dump)]
    pc = [int(a, 16) for a, _ in L]; tx = [t for _, t in L]
    lit = {o: struct.unpack_from("<I", ori, A9 + o)[0] for o in GRUPOS}
    sitios = []
    for i, t in enumerate(tx):
        m = re_ld.match(t)
        if not m or num(m.group(2)) not in GRUPOS: continue
        aD, acc, flags = scan(tx, pc, i)
        off1 = num(m.group(2)); S = GRUPOS[off1]
        cons = [(a, sz) for a, sz, mn, p in acc]
        w = struct.unpack_from("<I", ori, pc[i] - BASE)[0]          # confere a codificacao BOL (ld.a = 0x99)
        o = (((w >> 28) & 0xF) << 6) | (((w >> 22) & 0x3F) << 10) | ((w >> 16) & 0x3F)
        assert (w & 0xFF) == 0x99 and ((w >> 12) & 0xF) == 9 and o == off1 and f"a{(w >> 8) & 0xF}" == aD, hex(pc[i])
        sitios.append({"pc": pc[i], "aD": int(aD[1:]), "off1": off1,
                       "min": min([a for a, s in cons], default=0), "max": max([a + max(s, 0) for a, s in cons], default=0),
                       "flags": flags})
    grupos = [{"off1": o, "L": lit[o], "S_piso": S} for o, S in sorted(GRUPOS.items())]
    # outras cargas do mesmo literal, como INTEIRO (ld.w dD,[a9]off1): o codigo soma um deslocamento e guarda o endereco em RAM
    # (descritores montados fora dos pontos `ld.a`). O motor NAO troca estas; ficam no relatorio.
    inteiros = []
    for i, t in enumerate(tx):
        m = re.match(r"^ld\.w (d\d+),\[a9\](0x[0-9a-f]+)$", t)
        if not m or num(m.group(2)) not in GRUPOS: continue
        imm = None
        for j in range(i + 1, min(i + 8, len(tx))):
            mm = re.match(rf"^(?:add|addi) (d\d+),{m.group(1)},#(-?0x[0-9a-f]+)$", tx[j])
            if mm: imm = num(mm.group(2)); break
        inteiros.append({"pc": pc[i], "off1": num(m.group(2)), "soma": imm})
    json.dump({"a9": A9, "grupos": grupos, "sitios": sitios, "cargas_como_inteiro": inteiros}, open(saida, "w"), indent=0)
    print(len(sitios), "pontos ld.a;", len(inteiros), "cargas ld.w do literal (nao trocadas);", collections.Counter(s["off1"] for s in sitios).most_common(3), "...")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2], sys.argv[3] if len(sys.argv) > 3 else "polo_sitios.json")
