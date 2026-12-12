#!/usr/bin/env python3
"""Multimapa PROPRIO para o Polo 1.0 TSI (Bosch, TriCore, SW 10SW025758, arquivo de 2,5 MB) - codigo nosso, do zero.

Mesma ideia do motor da Toro (toro.py), adaptada ao jeito que ESTE firmware acha os mapas:
  * O codigo carrega o ponteiro de cada GRUPO de mapas com `ld.a aD,[a9]off1` (a9 = tabela de literais em 0x1E2650).
    Sao 12 grupos (12 valores de off1) e 216 pontos de leitura espalhados pelo codigo.
  * Para cada grupo existe uma REGIAO de dados [L, L+S) (mapas + eixos), copiada por inteiro, uma vez por posicao.
  * Cada `ld.a` (4 bytes) vira `j stub`.  O stub le o ponteiro do grupo NA RAM (12 palavras em 0xD001F100):
    zero = executa o `ld.a` original; diferente de zero = usa o ponteiro (inicio da copia da posicao).
  * Uma rotina de estado, chamada no ponto 0x8010D218, le o gatilho e a trava, soma/subtrai a posicao e copia a
    tabela de ponteiros da posicao para a RAM.  Posicao 4 = tudo zero = codigo original (fabrica).
  * Posicoes 1..3 = copias exatas dos dados de fabrica (editadas depois, no WinOLS, pelo CSV gerado aqui).

Uso:  python3 polo.py --ori "POLO ORIG.bin" --csv LISTA.csv --out saida/ [--sem-feedback] [--pos-inicial 4]
So biblioteca padrao.  O ORI e a lista de mapas (CSV do usuario) sao as unicas entradas; nada e copiado de binarios de terceiros.
"""
import argparse, csv, json, os, re, struct, sys, hashlib
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import tcasm, partida

BASE = 0x80000000
SW_ID = b"10SW025758"
TAM_ORI = 0x280000
N_POS, N_SLOTS = 4, 3                         # posicao 4 = fabrica (ponteiros zero); 1..3 = copias editaveis
# --- sinais do firmware (RAM do proprio ORI; semantica herdada da referencia de terceiros, NAO confirmada no carro)
SINAL_GATILHO = 0xD00090A4    # byte: bits 7:6 = 01 -> "posicao anterior", 10 -> "proxima" (botoes do piloto automatico)
SINAL_TRAVA = 0xD000A59A      # byte: bit 3 precisa estar setado (pedal do freio) para a troca valer
SAIDA_AGULHA = 0xD0008EF2     # escrita pelo codigo original (h) com o valor mostrado; usada so no feedback
FATOR_AGULHA = 2000           # feedback: (posicao+1) * 2000
# --- RAM livre (varredura: so 0xD001FF00+ e usado no topo) -> estado e tabela de ponteiros
RAM_ESTADO = 0xD001F000       # +0 posicao (0..3) +1 categoria anterior +2 flag "trocou" +4 cookie
RAM_TAB = 0xD001F100          # 12 palavras
RAM_FIM = 0xD001F140          # fim da faixa zerada na partida (estado + tabela)
ROT_INI = 0x1E3580            # rotina de partida (zera RAM_ESTADO..RAM_FIM), antes da rotina de estado
COOKIE = 0x504F4C31           # 'POL1': RAM suja/nao inicializada -> reinicia o estado
# --- flash livre (zeros) 0x1E3530..0x1FFF08; usamos 0x1E3600..0x1FF000
ROT_ESTADO, ROT_FEED, STUBS, TABS, SLOTS = 0x1E3600, 0x1E3900, 0x1E3A00, 0x1E5400, 0x1E6000
AREA_INI, AREA_FIM = 0x1E3530, 0x1FF000
SITIO_ESTADO = 0x8010D218      # `ld.a a15,[a9]0xae8`: aqui roda a rotina de estado
GANCHO_FEED = (0x111340, bytes.fromhex("d90f0abd"))     # lea a15,[a0]-0x2d36 ; volta em +6 (depois do ld.h d15,[a15]0)
VOLTA_FEED = BASE + 0x111346
MARGEM = 0x40                  # bytes copiados alem de S (dados de fabrica identicos; protege leituras um pouco alem)
EXCLUIDOS = {                  # pontos que NAO trocamos (continuam lendo o original)
    0x80091274: "usa o ponteiro como inteiro e soma indice dinamico * 0xA4 (nao da para garantir que fica na copia)",
}


def hi_lo(addr):
    hi = ((addr + 0x8000) >> 16) & 0xFFFF
    return hi, addr - (hi << 16)


# ------------------------------------------------------------------------------------------------- lista de mapas
def le_lista(csv_path):
    """Linhas da lista WinOLS do usuario; usa as da 'POSICAO 4 (fabrica)' (enderecos de fabrica) como molde."""
    rows = list(csv.DictReader(open(csv_path, encoding="latin-1"), delimiter=";"))
    campos = list(rows[0].keys())
    fab = [r for r in rows if r["FolderName"].split("\\")[-1].startswith("POSICAO 4")]
    es = lambda o: 1 if o == "eByte" else 2
    mapas = []
    for r in fab:
        cols, lin = int(r["Columns"]), int(r["Rows"])
        itens = [("D", int(r["Fieldvalues.StartAddr"]), cols * lin * es(r["DataOrg"]))]
        for ax, n in (("X", cols), ("Y", lin)):
            if r[f"Axis{ax}.DataSrc"] == "eRom" and int(r[f"Axis{ax}.DataAddr"]) > 0:
                itens.append((ax, int(r[f"Axis{ax}.DataAddr"]), n * es(r[f"Axis{ax}.DataOrg"])))
        mapas.append({"row": r, "itens": itens})
    return campos, mapas


# ------------------------------------------------------------------------------------------------- pontos de leitura
def le_sitios(ori, caminho):
    d = json.load(open(caminho))
    grupos = []
    for g in d["grupos"]:
        L = struct.unpack_from("<I", ori, d["a9"] + g["off1"])[0]
        if L != g["L"] or not (BASE <= L < BASE + len(ori)):
            sys.exit(f"ERRO: literal do grupo 0x{g['off1']:X} difere do esperado ({L:#x} != {g['L']:#x})")
        grupos.append({"off1": g["off1"], "L": L - BASE, "S": g["S_piso"], "Seff": ((g["S_piso"] + MARGEM) + 3) & ~3})
    gi = {g["off1"]: i for i, g in enumerate(grupos)}
    sitios = []
    for s in d["sitios"]:
        off = s["pc"] - BASE
        w = struct.unpack_from("<I", ori, off)[0]
        o = (((w >> 28) & 0xF) << 6) | (((w >> 22) & 0x3F) << 10) | ((w >> 16) & 0x3F)
        if (w & 0xFF) != 0x99 or ((w >> 12) & 0xF) != 9 or o != s["off1"] or ((w >> 8) & 0xF) != s["aD"]:
            sys.exit(f"ERRO: instrucao inesperada em 0x{s['pc']:X} (nao e `ld.a a{s['aD']},[a9]{s['off1']:#x}`)")
        g = grupos[gi[s["off1"]]]
        s = dict(s, g=gi[s["off1"]])
        if s["pc"] in EXCLUIDOS: s["troca"], s["motivo"] = False, EXCLUIDOS[s["pc"]]
        elif s["max"] > g["S"] + MARGEM or s["min"] < 0:
            s["troca"], s["motivo"] = False, f"le ate +0x{s['max']:X}, alem da regiao copiada (0x{g['S'] + MARGEM:X})"
        else: s["troca"], s["motivo"] = True, ""
        sitios.append(s)
    assert any(s["pc"] == SITIO_ESTADO and s["troca"] for s in sitios)
    return grupos, sitios


# ------------------------------------------------------------------------------------------------- codigo
def rot_estado(back, pos_inicial):
    he, le = hi_lo(RAM_ESTADO); hc, lc = hi_lo(COOKIE)
    hg, lg = hi_lo(SINAL_GATILHO); ht, lt = hi_lo(SINAL_TRAVA); hb, lb = hi_lo(BASE + TABS)
    hp, lp = hi_lo(RAM_TAB + 4 * GIDX_ESTADO)
    return [
        "lea a10,[a10]-32", "st.a [a10]0,a2", "st.a [a10]4,a3", "st.w [a10]8,d0", "st.w [a10]12,d1", "st.w [a10]16,d2", "st.w [a10]20,d3",
        f"movh.a a2,#{he:#x}", f"lea a2,[a2]{le}",
        # cookie: RAM nao inicializada -> comeca na posicao inicial, sem borda pendente
        "ld.w d0,[a2]4", f"movh d1,#{hc:#x}", f"addi d1,d1,#{lc}", "jeq d0,d1,Lok",
        f"mov d0,#{pos_inicial}", "st.b [a2]0,d0", "mov d0,#0", "st.b [a2]1,d0", "st.b [a2]2,d0", "st.w [a2]4,d1",
        "Lok:",
        # categoria do gatilho: bits 7:6 do byte (1 = anterior, 2 = proxima, 0/3 = nada)
        f"movh.a a3,#{hg:#x}", f"ld.bu d0,[a3]{lg}", "sh d0,d0,#-6", "and d0,d0,#3", "jne d0,#3,L1", "mov d0,#0", "L1:",
        "ld.bu d1,[a2]1", "st.b [a2]1,d0",
        "jeq d0,d1,Lfim", "jeq d0,#0,Lfim",                      # so na borda de subida de uma categoria
        f"movh.a a3,#{ht:#x}", f"ld.bu d2,[a3]{lt}", "and d2,d2,#8", "jeq d2,#0,Lfim",     # e com a trava (freio) acionada
        "ld.bu d3,[a2]0", "jeq d0,#1,Lant", "addi d3,d3,#1", "j Lnova", "Lant:", "addi d3,d3,#-1",
        "Lnova:", "and d3,d3,#3", "st.b [a2]0,d3", "mov d2,#1", "st.b [a2]2,d2",
        "Lfim:",
        # posicao valida + copia da tabela de ponteiros da posicao para a RAM
        "ld.bu d3,[a2]0", "and d3,d3,#3", "st.b [a2]0,d3",
        f"movh.a a3,#{hb:#x}", f"lea a3,[a3]{lb}",
        "Lpos:", "jeq d3,#0,Lcopia", f"lea a3,[a3]{len(GRUPOS_G) * 4}", "addi d3,d3,#-1", "j Lpos",
        "Lcopia:", f"lea a2,[a2]{RAM_TAB - RAM_ESTADO}", f"mov d3,#{len(GRUPOS_G)}",
        "Lcp:", "ld.w d0,[a3]0", "st.w [a2]0,d0", "lea a3,[a3]4", "lea a2,[a2]4", "addi d3,d3,#-1", "jne d3,#0,Lcp",
        "ld.a a2,[a10]0", "ld.a a3,[a10]4", "ld.w d0,[a10]8", "ld.w d1,[a10]12", "ld.w d2,[a10]16", "ld.w d3,[a10]20", "lea a10,[a10]32",
        # o `ld.a a15,[a9]0xae8` original, agora com o ponteiro novo
        f"movh.a a15,#{hp:#x}", f"ld.a a15,[a15]{lp}", "jz.a a15,Lorig", f"j {back:#x}",
        "Lorig:", f"ld.a a15,[a9]{OFF1_ESTADO}", f"j {back:#x}",
    ]


def rot_feedback():
    he, le = hi_lo(RAM_ESTADO); hc, lc = hi_lo(COOKIE); ht, lt = hi_lo(SINAL_TRAVA)
    return [
        "lea a15,[a0]-11574", "ld.h d15,[a15]0",                       # as duas instrucoes originais (0x111340 / 0x111344)
        "lea a10,[a10]-16", "st.a [a10]0,a2", "st.w [a10]4,d0", "st.w [a10]8,d1",
        f"movh.a a2,#{he:#x}", f"lea a2,[a2]{le}",
        "ld.w d0,[a2]4", f"movh d1,#{hc:#x}", f"addi d1,d1,#{lc}", "jne d0,d1,Lsai",   # estado ainda nao iniciado
        f"movh.a a15,#{ht:#x}", f"ld.bu d0,[a15]{lt}", "and d0,d0,#8", "jne d0,#0,Lativo",
        "mov d0,#0", "st.b [a2]2,d0", "j Lsai",                          # freio solto: apaga o aviso
        "Lativo:", "ld.bu d0,[a2]2", "jeq d0,#0,Lsai",
        "ld.bu d0,[a2]0", "addi d0,d0,#1",                                # (posicao+1) * 2000 = x*2048 - x*32 - x*16
        "sh d1,d0,#11", "sh d15,d0,#5", "sub d1,d1,d15", "sh d15,d0,#4", "sub d15,d1,d15",
        "Lsai:", "ld.a a2,[a10]0", "ld.w d0,[a10]4", "ld.w d1,[a10]8", "lea a10,[a10]16", f"j {VOLTA_FEED:#x}",
    ]


def stub(aD, gi, off1, back):
    h, l = hi_lo(RAM_TAB + 4 * gi)
    return [f"movh.a a{aD},#{h:#x}", f"ld.a a{aD},[a{aD}]{l}", f"jz.a a{aD},Lorig", f"j {back:#x}",
            "Lorig:", f"ld.a a{aD},[a9]{off1}", f"j {back:#x}"]


def j_para(origem, destino):
    return tcasm.assemble_one(f"j {destino:#x}", origem)


GRUPOS_G = []
GIDX_ESTADO = OFF1_ESTADO = None


# ------------------------------------------------------------------------------------------------- construcao
def construir(ori_path, csv_path, saida, sitios_json, feedback=True, pos_inicial=4):
    global GRUPOS_G, GIDX_ESTADO, OFF1_ESTADO
    ori = open(ori_path, "rb").read()
    if len(ori) != TAM_ORI or ori[0x1A:0x1A + len(SW_ID)] != SW_ID:
        sys.exit(f"ERRO: o arquivo nao e o ORI do Polo ({SW_ID.decode()}, {TAM_ORI:#x} bytes).")
    if not 1 <= pos_inicial <= 4: sys.exit("ERRO: --pos-inicial vai de 1 a 4")
    campos, mapas = le_lista(csv_path)
    grupos, sitios = le_sitios(ori, sitios_json)
    GRUPOS_G = grupos
    inteiros = json.load(open(sitios_json)).get("cargas_como_inteiro", [])
    est = next(s for s in sitios if s["pc"] == SITIO_ESTADO)
    GIDX_ESTADO, OFF1_ESTADO = est["g"], est["off1"]
    if set(ori[AREA_INI:AREA_FIM]) != {0}: sys.exit("ERRO: a area livre de flash nao esta vazia (zeros)")
    if ori[GANCHO_FEED[0]:GANCHO_FEED[0] + 4] != GANCHO_FEED[1]: sys.exit("ERRO: gancho do feedback nao encontra a instrucao esperada")
    out = bytearray(ori); log = []

    def poe(off, dados, rotulo):
        assert AREA_INI <= off and off + len(dados) <= AREA_FIM and set(ori[off:off + len(dados)]) == {0}, hex(off)
        out[off:off + len(dados)] = dados; log.append((off, len(dados), rotulo))

    # --- cobertura: cada item da lista cai em exatamente um grupo (ou em nenhum = eixo compartilhado fora das regioes)
    sobrepostos = []
    def grupo_de(a, n):
        r = [i for i, g in enumerate(grupos) if g["L"] <= a and a + n <= g["L"] + g["S"]]
        parcial = [i for i, g in enumerate(grupos) if a < g["L"] + g["S"] and a + n > g["L"] and i not in r]
        if len(r) > 1: sys.exit(f"ERRO: item em 0x{a:X} (+{n}) cabe inteiro em mais de uma regiao: {r}")
        if parcial and not r: sys.exit(f"ERRO: item em 0x{a:X} (+{n}) cruza o limite de uma regiao sem caber em nenhuma")
        if parcial: sobrepostos.append({"item": f"0x{a:X}+{n}", "grupo": hex(grupos[r[0]]["off1"]), "tambem_toca": [hex(grupos[i]["off1"]) for i in parcial]})
        return r[0] if r else None
    for m in mapas:
        m["g"] = [grupo_de(a, n) for _, a, n in m["itens"]]
        if m["g"][0] is None: sys.exit(f"ERRO: dados de '{m['row']['Name']}' fora de qualquer regiao")
    # --- slots: copia exata da regiao de cada grupo, uma vez por posicao editavel, mesmo alinhamento (mod 4) do original
    slot = [[0] * len(grupos) for _ in range(N_SLOTS)]
    cur = SLOTS
    for p in range(N_SLOTS):
        ini = cur
        for gi, g in enumerate(grupos):
            while cur % 4 != g["L"] % 4: cur += 1
            slot[p][gi] = cur
            cur += g["Seff"]
        log.append((ini, cur - ini, f"copias posicao {p + 1}"))
    assert cur <= AREA_FIM, hex(cur)
    for p in range(N_SLOTS):
        for gi, g in enumerate(grupos):
            poe(slot[p][gi], ori[g["L"]:g["L"] + g["Seff"]], f"copia pos {p + 1} grupo 0x{g['off1']:X}")
    # --- tabelas de ponteiros por posicao (posicao 4 = zeros = original)
    for p in range(N_POS):
        v = [BASE + slot[p][gi] if p < N_SLOTS else 0 for gi in range(len(grupos))]
        poe(TABS + p * len(grupos) * 4, b"".join(struct.pack("<I", x) for x in v), f"tabela de ponteiros pos {p + 1}")
    # --- partida: o startup NAO zera a faixa da RAM do multimapa (ver partida.py); zera aqui, antes de qualquer tarefa
    g_ini = partida.acha_gancho(ori)
    cod, _ = tcasm.assemble(partida.rotina(RAM_ESTADO, RAM_FIM, g_ini + 4), BASE + ROT_INI); assert len(cod) <= ROT_ESTADO - ROT_INI
    poe(ROT_INI, cod, "rotina de partida (zera a RAM do multimapa)")
    out[g_ini - BASE:g_ini - BASE + 4] = j_para(g_ini, BASE + ROT_INI); log.append((g_ini - BASE, 4, "gancho da partida"))
    # --- rotinas
    cod, _ = tcasm.assemble(rot_estado(est["pc"] + 4, pos_inicial - 1), BASE + ROT_ESTADO)
    assert len(cod) <= ROT_FEED - ROT_ESTADO, len(cod)
    poe(ROT_ESTADO, cod, "rotina de estado")
    out[SITIO_ESTADO - BASE:SITIO_ESTADO - BASE + 4] = j_para(SITIO_ESTADO, BASE + ROT_ESTADO)
    log.append((SITIO_ESTADO - BASE, 4, "ponto de leitura / gancho da rotina de estado"))
    if feedback:
        cod, _ = tcasm.assemble(rot_feedback(), BASE + ROT_FEED); assert len(cod) <= STUBS - ROT_FEED
        poe(ROT_FEED, cod, "rotina de feedback")
        out[GANCHO_FEED[0]:GANCHO_FEED[0] + 4] = j_para(BASE + GANCHO_FEED[0], BASE + ROT_FEED)
        log.append((GANCHO_FEED[0], 4, "gancho feedback"))
    # --- stubs (um por ponto de leitura trocado)
    cur = STUBS
    for s in sitios:
        if not s["troca"] or s["pc"] == SITIO_ESTADO: continue
        cod, _ = tcasm.assemble(stub(s["aD"], s["g"], s["off1"], s["pc"] + 4), BASE + cur)
        assert cur + len(cod) <= TABS
        poe(cur, cod, f"stub 0x{s['pc']:X}")
        out[s["pc"] - BASE:s["pc"] - BASE + 4] = j_para(s["pc"], BASE + cur)
        log.append((s["pc"] - BASE, 4, "ponto de leitura"))
        s["stub"] = cur; cur += (len(cod) + 3) & ~3
    os.makedirs(saida, exist_ok=True)
    nb = os.path.join(saida, "POLO_MULTIMAPA_PROPRIO.bin")
    open(nb, "wb").write(out)
    compartilhados = escreve_csv(os.path.join(saida, "POLO_MULTIMAPA_PROPRIO_WinOLS.csv"), campos, mapas, grupos, slot, out, ori)
    dif = sum(1 for a, b in zip(ori, out) if a != b)
    trocados = [s for s in sitios if s["troca"]]
    gi = {g["off1"]: g for g in grupos}
    inteiros_info = []
    for c in inteiros:
        g = gi[c["off1"]]; alvo = g["L"] + (c["soma"] or 0)
        itens = sorted({m["row"]["Name"].replace(" P4 ORI", "") + f" ({k})" for m in mapas for k, a, n in m["itens"] if a <= alvo < a + n})
        inteiros_info.append({"pc": hex(c["pc"]), "grupo": hex(c["off1"]), "soma": c["soma"], "aponta_para": hex(alvo), "mapas_da_lista": itens})
    rel = {"sha1_ori": hashlib.sha1(ori).hexdigest(), "sha1_saida": hashlib.sha1(out).hexdigest(), "bytes_alterados": dif,
           "pontos_de_leitura_total": len(sitios), "pontos_trocados": len(trocados),
           "pontos_nao_trocados": [{"pc": hex(s["pc"]), "motivo": s["motivo"]} for s in sitios if not s["troca"]],
           "grupos": [{"off1": hex(g["off1"]), "origem": hex(g["L"]), "bytes_por_copia": g["Seff"],
                       "copias": [hex(slot[p][i]) for p in range(N_SLOTS)]} for i, g in enumerate(grupos)],
           "cargas_do_literal_como_inteiro_nao_trocadas": inteiros_info,
           "mapas": len(mapas), "posicoes": N_POS, "posicao_inicial": pos_inicial, "feedback_conta_giros": feedback,
           "eixos_compartilhados_fora_das_regioes": compartilhados,
           "itens_que_tocam_a_borda_de_outro_grupo": sobrepostos,
           "ram": {"estado": hex(RAM_ESTADO), "tabela": hex(RAM_TAB), "zerada_na_partida": [hex(RAM_ESTADO), hex(RAM_FIM)]},
           "gancho_partida": hex(g_ini),
           "regioes": [{"off": hex(a), "len": n, "o_que": r} for a, n, r in log if n > 4]}
    json.dump(rel, open(os.path.join(saida, "relatorio_polo.json"), "w"), indent=1)
    return out, mapas, grupos, slot, sitios


def escreve_csv(destino, campos, mapas, grupos, slot, out, ori):
    saida, usados, compartilhados = [], set(), []
    for p in range(1, N_POS + 1):
        for m in mapas:
            r = dict(m["row"]); fab_data = m["itens"][0][1]
            r["FolderName"] = "POLO\\POSICAO 4 (fabrica)" if p == 4 else f"POLO\\POSICAO {p}"
            r["Name"] = re.sub(r" P4 ORI$", "", r["Name"]) + (" P4 ORI" if p == 4 else f" P{p}")
            novo = {}
            for (k, a, n), gi in zip(m["itens"], m["g"]):
                if p < 4 and gi is not None:
                    novo[k] = slot[p - 1][gi] + (a - grupos[gi]["L"])
                    assert out[novo[k]:novo[k] + n] == ori[a:a + n], f"copia diferente em {a:#x}"
                else:
                    novo[k] = a
                    if p == 4 and gi is None and k != "D": compartilhados.append({"mapa": r["Name"], "eixo": k, "endereco": hex(a)})
            fora = [(k, a) for (k, a, n), gi in zip(m["itens"], m["g"]) if k != "D" and gi is None]
            aviso = ""
            if fora:
                aviso = " | ATENCAO: eixo " + " e ".join(f"{k} em {a:06X}" for k, a in fora) + \
                        " e COMPARTILHADO (o firmware le fora das copias): editar vale para todas as posicoes"
            if p < 4:
                r["Fieldvalues.StartAddr"] = str(novo["D"])
                r["IdName"] = f"MM_{novo['D']:06X}"
                for ax in ("X", "Y"):
                    if ax in novo:
                        r[f"Axis{ax}.DataAddr"] = str(novo[ax])
                        if novo[ax] != dict((k, a) for k, a, _ in m["itens"])[ax]:
                            r[f"Axis{ax}.IdName"] = f"AX_{novo[ax]:06X}_{ax}"
                r["Comment"] = f"POSICAO {p} | copia do mapa de fabrica em {fab_data:06X} (edite aqui)" + aviso
            else:
                r["Comment"] = f"POSICAO 4 - MAPA DE FABRICA (ORI) | {fab_data:06X}" + aviso
            assert r["IdName"] not in usados, r["IdName"]; usados.add(r["IdName"])
            saida.append(r)
    with open(destino, "w", encoding="latin-1", newline="") as f:
        w = csv.DictWriter(f, fieldnames=campos, delimiter=";", lineterminator="\n"); w.writeheader(); w.writerows(saida)
    por_eixo = {}
    for c in compartilhados: por_eixo.setdefault((c["endereco"], c["eixo"]), []).append(c["mapa"])
    unicos = [{"eixo": k, "endereco": e, "usado_por": v} for (e, k), v in sorted(por_eixo.items())]
    return unicos


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--ori", required=True); ap.add_argument("--csv", required=True); ap.add_argument("--out", default="saida")
    ap.add_argument("--sitios", default=os.path.join(os.path.dirname(os.path.abspath(__file__)), "polo_sitios.json"))
    ap.add_argument("--sem-feedback", action="store_true", help="nao mexe no valor mostrado no conta-giros")
    ap.add_argument("--pos-inicial", type=int, default=4, help="posicao ao ligar (1-3 = copias, 4 = fabrica; padrao 4)")
    a = ap.parse_args()
    out, mapas, grupos, slot, sitios = construir(a.ori, a.csv, a.out, a.sitios, feedback=not a.sem_feedback, pos_inicial=a.pos_inicial)
    print(f"ok: {sum(s['troca'] for s in sitios)}/{len(sitios)} pontos de leitura trocados, {len(grupos)} grupos, "
          f"{len(mapas)} mapas x {N_POS} posicoes")
    print("LEMBRETE: corrija o checksum antes de gravar na ECU e teste primeiro na bancada.")
