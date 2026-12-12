#!/usr/bin/env python3
"""BMW F30 (MEVD17.2.9, SW 9VT9G40B): monta f30_sitios.json = todos os pontos do codigo que geram o
endereco de um mapa comutavel, para o motor `bmw_f30.py` desviar.

Fontes:
  * f30_hooks.json (bmw/): 380 pontos `movh.a aR,#hi` + `lea aD,[aR]lo` que apontam para o INICIO de um
    dos 251 mapas comutaveis (achados por hooks_f30.py na analise anterior).
  * varredura extra (este script): leituras desses mesmos mapas que NAO comecam no inicio
    (ex.: `lea a2,[a15]-0x58aa` = base+4) e enderecos montados em registrador de DADOS
    (`movh d1,#hi` + `addi d1,d1,#lo`, depois `sel`/`mov.a`). Sem desviar esses pontos, o codigo
    continuaria lendo o mapa de fabrica mesmo com outra posicao ativa.

Cada ponto e conferido: o `movh` que da o valor do registrador base esta no MESMO bloco basico
(nenhum desvio cai entre o movh e o ponto, nem no proprio ponto), ninguem reescreve o registrador
no meio, e a instrucao do ponto tem 4 bytes (cabe um `j`).

Uso: python3 -I descobre_sitios_f30.py DUMP_GHIDRA.txt F30_ORI.bin LISTA_WINOLS.csv f30_hooks.json saida.json
"""
import csv, json, re, struct, sys, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import descobre_sitios_polo as D

JANELA = 16  # o movh tem que estar ate 16 instrucoes antes do ponto

def esz(o): return 1 if o == "eByte" else 2
def extensao(r):
    c, rw = int(r["Columns"]), int(r["Rows"]); d = int(r["Fieldvalues.StartAddr"])
    lo, hi = d, d + c * rw * esz(r["DataOrg"])
    for ax, n in (("X", c), ("Y", rw)):
        if r[f"Axis{ax}.DataSrc"] == "eRom" and int(r[f"Axis{ax}.DataAddr"]) > 0:
            a = int(r[f"Axis{ax}.DataAddr"]); lo = min(lo, a); hi = max(hi, a + n * esz(r[f"Axis{ax}.DataOrg"]))
    return lo, hi

def escreve_regs(t):
    """registradores (a/d) escritos pela instrucao: 1o operando (se nao for store/salto) e base pos/pre-incrementada"""
    mn = t.split()[0]; ops = t.split(" ", 1)[1] if " " in t else ""
    w = set(re.findall(r"\[\+?(a\d+)\+?\]", ops)) if re.search(r"\[\+|\+\]", ops) else set()
    if mn.startswith(("st.", "j", "call", "ret", "loop", "nop", "isync", "dsync", "debug", "mtcr", "fcall", "swap", "cmpswap")):
        return w
    m = re.match(r"([ad]\d+)", ops)
    if m: w.add(m.group(1))
    m = re.match(r"e(\d+)", ops)            # registrador estendido e2 = d2/d3
    if m: w |= {"d%d" % int(m.group(1)), "d%d" % (int(m.group(1)) + 1)}
    return w

def main(dump, orip, csvp, hooksp, saida):
    L = [l.rstrip("\n").split(" ", 1) for l in open(dump)]
    pc = [int(a, 16) for a, _ in L]; tx = [t for _, t in L]; idx = {p: i for i, p in enumerate(pc)}
    ori = open(orip, "rb").read()
    rows = list(csv.DictReader(open(csvp, encoding="latin-1"), delimiter=";"))
    hooks = json.load(open(hooksp))
    tgt = set()
    for t in tx:
        m = re.search(r"(0x80[0-9a-f]{6})$", t)
        if m and re.match(r"^(j|loop|call|fcall)", t): tgt.add(int(m.group(1), 16))
    mapas = {}
    for k, ss in hooks.items():
        lo, hi = extensao(rows[int(k)]); base = min(s[4] for s in ss) - 0x80000000
        assert 0 <= lo - base <= 4
        mapas[int(k)] = (base, hi)
    def mapa_de(f):
        for k, (b, hi) in mapas.items():
            if b <= f < hi: return k
        return None

    def confere_bloco(i, reg, kind):
        """procura o movh(.a) de `reg` ate JANELA instrucoes antes; devolve (pc_movh, hi) ou motivo"""
        pat = r"^movh\.a %s,#(0x[0-9a-f]+)$" % reg if kind == "a" else r"^movh %s,#(0x[0-9a-f]+)$" % reg
        if pc[i] in tgt: return "desvio cai no ponto"
        for j in range(i - 1, max(i - 1 - JANELA, -1), -1):
            m = re.match(pat, tx[j])
            if m: return (pc[j], int(m.group(1), 16))
            if pc[j] in tgt: return "desvio cai entre o movh e o ponto"
            if re.match(r"^(ret|rfe|j |ji|jl |fcall)", tx[j]): return "fluxo quebra antes do ponto"
            # call/calla/calli salvam o contexto superior (a10..a15, d8..d15): esses registradores sobrevivem
            if re.match(r"^(call|calla|calli) ", tx[j]) and int(reg[1:]) < (10 if kind == "a" else 8):
                return "call apaga o registrador"
            if reg in escreve_regs(tx[j]): return "registrador reescrito antes do ponto"
        return "movh nao achado"

    sitios, recusados = [], []
    vistos = set()
    def add(i, tipo, rD, rS, off, k, alvo_f, origem):
        p = pc[i]
        if p in vistos: return
        if i + 1 < len(pc) and pc[i + 1] - p != 4:
            recusados.append((hex(p), "instrucao nao tem 4 bytes")); return
        r = confere_bloco(i, rS, "a" if tipo == "lea" else "d")
        if isinstance(r, str): recusados.append((hex(p), tx[i], r)); return
        movh_pc, hi = r
        b, end = mapas[k]
        vistos.add(p)
        sitios.append(dict(pc=p, tipo=tipo, rD=rD, rS=rS, off=off, hi=hi, movh_pc=movh_pc, mapa=k,
                           alvo=alvo_f, delta=alvo_f - b, origem=origem, texto=tx[i]))

    # 1) os 380 pontos ja conhecidos
    for k, ss in hooks.items():
        for s in ss:
            add(idx[s[0]], "lea", s[1], s[2], s[3], int(k), s[4] - 0x80000000, "inicio_do_mapa")
    n_conhecidos = len(sitios)
    # 2) varredura extra: lea/ld/st com base montada por movh.a (call preserva a10..a15)
    regs = {}
    for i, t in enumerate(tx):
        m = re.match(r"^movh\.a (a\d+),#(0x[0-9a-f]+)$", t)
        if m: regs[m.group(1)] = int(m.group(2), 16) << 16; continue
        m = re.match(r"^(lea|ld\.\w+|st\.\w+) ([ad]\d+),\[(a\d+)\]#?(-?0x[0-9a-f]+)$", t)
        if m and m.group(3) in regs:
            a = (regs[m.group(3)] + int(m.group(4), 16)) & 0xffffffff
            if 0x80000000 <= a < 0x80400000 and pc[i] not in vistos:
                k = mapa_de(a - 0x80000000)
                if k is not None:
                    if m.group(1) == "lea":
                        add(i, "lea", m.group(2), m.group(3), int(m.group(4), 16), k, a - 0x80000000, "leitura_extra")
                    else:
                        recusados.append((hex(pc[i]), t, "acesso direto (nao lea) a mapa comutavel"))
            if m.group(1) == "lea" or m.group(1) == "ld.a":
                regs.pop(m.group(2), None)
            continue
        m = re.match(r"^\S+ (a\d+)", t)
        if m and m.group(1) in regs: regs.pop(m.group(1))
        if re.match(r"^(ret|j |ji)", t): regs.clear()
        elif re.match(r"^(call|calla|fcall)", t): regs = {r: v for r, v in regs.items() if int(r[1:]) >= 10}
    # 3) enderecos em registrador de dados: movh dX + addi dX,dX,#lo
    dregs = {}
    for i, t in enumerate(tx):
        m = re.match(r"^movh (d\d+),#(0x[0-9a-f]+)$", t)
        if m: dregs[m.group(1)] = int(m.group(2), 16) << 16; continue
        m = re.match(r"^addi (d\d+),(d\d+),#(-?0x[0-9a-f]+)$", t)
        if m and m.group(2) in dregs:
            a = (dregs[m.group(2)] + int(m.group(3), 16)) & 0xffffffff
            if 0x80000000 <= a < 0x80400000:
                k = mapa_de(a - 0x80000000)
                if k is not None:
                    assert m.group(1) == m.group(2), t
                    add(i, "addi", m.group(1), m.group(2), int(m.group(3), 16), k, a - 0x80000000, "endereco_em_reg_dados")
            dregs.pop(m.group(1), None); continue
        m = re.match(r"^\S+ (d\d+)", t)
        if m and m.group(1) in dregs: dregs.pop(m.group(1))
        if re.match(r"^(ret|j |ji)", t): dregs.clear()
        elif re.match(r"^(call|calla|fcall)", t): dregs = {r: v for r, v in dregs.items() if int(r[1:]) >= 8}

    # 4) extensao dos acessos a partir de cada ponto lea (tem que ficar dentro do mapa copiado)
    fora = []
    for s in sitios:
        if s["tipo"] != "lea": continue
        i = idx[s["pc"]]; save = tx[i]; tx[i] = "ld.a %s,[a9]0x0" % s["rD"]
        _, acc, flags = D.scan(tx, pc, i); tx[i] = save
        b, hi = mapas[s["mapa"]]
        for a, sz, mn, pp in acc:
            if not (0 <= s["delta"] + a and s["delta"] + a + max(sz, 0) <= hi - b):
                fora.append((hex(s["pc"]), hex(pp), mn, s["delta"] + a)); break
        s["flags"] = flags
    # 5) os bytes do ORI conferem com o texto
    for s in sitios:
        w = struct.unpack_from("<I", ori, s["pc"] - 0x80000000)[0]
        if s["tipo"] == "lea":
            assert w & 0xFF == 0xD9 or (w & 0xFF == 0x49 and (w >> 22) & 0x3F == 0x28), hex(s["pc"])
        else:
            assert w & 0xFF == 0x1B, hex(s["pc"])
        assert ((s["hi"] << 16) + s["off"]) & 0xFFFFFFFF == s["alvo"] + 0x80000000

    out = dict(software="9VT9G40B", mapas={str(k): dict(base=b, fim=hi) for k, (b, hi) in sorted(mapas.items())},
               sitios=sorted(sitios, key=lambda s: s["pc"]), recusados=recusados, acessos_fora_do_mapa=fora)
    json.dump(out, open(saida, "w"), indent=0)
    print("mapas comutaveis:", len(mapas))
    print("pontos: %d conhecidos + %d extras = %d" % (n_conhecidos, len(sitios) - n_conhecidos, len(sitios)))
    for s in sitios[n_conhecidos:]:
        print("  extra %x %-28s mapa %3d %-45s delta %d" % (s["pc"], s["texto"], s["mapa"], rows[s["mapa"]]["Name"][:45], s["delta"]))
    print("recusados:", recusados)
    print("acessos fora do mapa:", fora)

if __name__ == "__main__":
    main(*sys.argv[1:6])
