#!/usr/bin/env python3
"""Multimapa PROPRIO para a Toro (EDC17C69 / TC1797, SW 10SW0742021618G07C) - codigo nosso, do zero.

Idea (a mesma ideia geral de qualquer multimapa por ponteiros, implementada aqui sem copiar nada de terceiros):
  * O codigo original acha cada mapa por `ld.a aS,[a9]off1` + `lea a4,[aS]off2` (a tabela de literais de a9 esta na flash
    em 0x1D08C4; os valores usam a janela espelho 0x80800000 -> arquivo 0x200000+).  Sao 86 pontos que leem os 59 mapas.
  * Cada um desses 86 `lea` vira `j stub`.  O stub le o ponteiro do mapa NA RAM (tabela de 59 palavras em 0xD001F100):
    zero = executa o `lea` original; diferente de zero = usa o ponteiro (cópia do mapa na posicao escolhida).
  * Uma rotina de estado (gancho no `st.b 0xB0002CC1`, byte de flags de freio/botoes do piloto) soma/subtrai a posicao com
    as bordas dos botoes e copia a tabela de ponteiros da posicao para a RAM.
  * Posicao 0 = tudo zero = codigo original.  Posicoes 1..3 = copias exatas dos mapas de fabrica (editadas depois, no WinOLS).

Uso:  python3 toro.py --ori ORI.bin --csv LISTA_MAPAS.csv --out saida/ [--sem-feedback]
So biblioteca padrao.  Nada e copiado de binarios de terceiros: o ORI e a lista de mapas sao as unicas entradas.
"""
import argparse, csv, json, os, struct, sys, hashlib, re
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import tcasm, partida

BASE = 0x80000000
SW_ID = b"10SW0742021618G07C"
TAM_ORI = 0x400000
# tabela de literais (a9) e janela de espelho dos mapas (descobertas no ORI, ver MOTOR.md)
LIT_BASE = 0x1D08C4
JAN_ENDER, JAN_ARQ = 0x80800000, 0x200000
# RAM livre (nenhuma referencia no codigo original; confirmado por varredura) -> estado e tabela de ponteiros
RAM_ESTADO = 0xD001F000
RAM_TAB = 0xD001F100
RAM_FIM = 0xD001F200          # fim da faixa zerada na partida (estado + 59 ponteiros)
N_MAPAS = 59
# flash livre (preenchimento 0xC3 em 0x1D2000..0x1FFFFF)
ROT_ESTADO, ROT_FEEDBACK, STUBS, TABS, SLOTS = 0x1D2000, 0x1D2200, 0x1D2400, 0x1D3C00, 0x1D8000
LIVRE_FIM = 0x200000
ROT_INI = 0x1D4000            # rotina de partida (depois das tabelas de ponteiros, antes das copias)
AREA_FIM = 0x1FF000          # ultimos bytes do arquivo tem outro conteudo (nao tocar)
# ganchos (instrucoes de 4 bytes que viram `j rotina`)
GANCHO_ESTADO = (0x116FAE, bytes.fromhex("25b1c132"))      # st.b 0xB0002CC1,d1
GANCHO_FEED = (0x67FF2, bytes.fromhex("25bf7c38"))        # st.h 0xB00004FC,d15
VOLTA_ESTADO, VOLTA_FEED = BASE + 0x116FB2, BASE + 0x67FF6
SINAL_FLAGS = 0xB0002CC1     # byte: b0=freio (habilita), b1=botao "proxima", b2..b4=botao(oes) "anterior"
SINAL_VEL = 0xB000205C       # u16 com sinal; so troca se < LIM_VEL (carro parado)
LIM_VEL = 300
PASSO_TEMPO = 0xD0008B28     # u32: tempo decorrido por ciclo (somado em dezenas de temporizadores do ORI)
FEED_TEMPO = 1_500_000       # unidades do PASSO_TEMPO (us)
N_POS = 4


def hi_lo(addr):
    hi = ((addr + 0x8000) >> 16) & 0xFFFF
    lo = addr - (hi << 16)
    return hi, lo


# --------------------------------------------------------------------------------------------- lista de mapas
def le_mapas(csv_path):
    rows = list(csv.DictReader(open(csv_path, encoding="latin-1"), delimiter=";"))
    ok = [r for r in rows if r["FolderName"].split("\\")[1].startswith("Mapa 1")]
    if len(ok) != N_MAPAS:
        sys.exit(f"ERRO: esperava {N_MAPAS} mapas na posicao 'Mapa 1' do CSV, achei {len(ok)}")
    es = lambda o: 1 if o == "eByte" else 2
    mapas = []
    for r in ok:
        cols, lin = int(r["Columns"]), int(r["Rows"])
        partes = [(int(r["Fieldvalues.StartAddr"]), cols * lin * es(r["DataOrg"]))]
        for ax, n in (("X", cols), ("Y", lin)):
            if r[f"Axis{ax}.DataSrc"] == "eRom" and int(r[f"Axis{ax}.DataAddr"]) > 0:
                partes.append((int(r[f"Axis{ax}.DataAddr"]), n * es(r[f"Axis{ax}.DataOrg"])))
        lo, hi = min(a for a, _ in partes), max(a + n for a, n in partes)
        cab = 2 if lin == 1 else 4          # Kennlinie: {n}; Kennfeld: {nA, nB}
        mapas.append({"row": r, "cols": cols, "lin": lin, "lo": lo, "hi": hi, "p0": lo - cab, "ln": hi - (lo - cab)})
    return mapas


def confere_mapas(ori, mapas):
    for i, m in enumerate(mapas):
        p0 = m["p0"]
        h = struct.unpack_from("<HH", ori, p0)
        esperado = {m["cols"]} if m["lin"] == 1 else {m["cols"], m["lin"]}
        achado = {h[0]} if m["lin"] == 1 else {h[0], h[1]}
        if achado != esperado:
            sys.exit(f"ERRO: cabecalho do mapa {i} ({m['row']['Name']}) em 0x{p0:X}: {h} != {esperado}")


# --------------------------------------------------------------------------------------------- sitios de leitura
def le_sitios(ori, mapas, caminho):
    sitios = json.load(open(caminho))
    p0idx = {m["p0"]: i for i, m in enumerate(mapas)}
    for s in sitios:
        off = s["pc"] - BASE
        w = struct.unpack_from("<I", ori, off)[0]
        # lea a4,[aS]off  (BOL op 0xD9)
        o = (((w >> 28) & 0xF) << 6) | (((w >> 22) & 0x3F) << 10) | ((w >> 16) & 0x3F)
        o = o - 0x10000 if o >= 0x8000 else o
        if (w & 0xFF) != 0xD9 or ((w >> 8) & 0xF) != 4 or ((w >> 12) & 0xF) != s["aS"] or o != s["off"]:
            sys.exit(f"ERRO: instrucao inesperada em 0x{s['pc']:X} (nao e `lea a4,[a{s['aS']}]{s['off']:#x}`)")
        lit = struct.unpack_from("<I", ori, LIT_BASE + s["off1"])[0]
        alvo = lit + s["acc"] + s["off"]
        if not (JAN_ENDER <= alvo < JAN_ENDER + 0x200000):
            sys.exit(f"ERRO: alvo fora da janela em 0x{s['pc']:X}")
        arq = alvo - JAN_ENDER + JAN_ARQ
        if p0idx.get(arq) != s["idx"]:
            sys.exit(f"ERRO: o lea de 0x{s['pc']:X} nao aponta para o mapa {s['idx']} (aponta p/ arquivo 0x{arq:X})")
    if {s["idx"] for s in sitios} != set(range(N_MAPAS)):
        sys.exit("ERRO: nem todos os mapas tem pelo menos um ponto de leitura")
    return sitios


# --------------------------------------------------------------------------------------------- codigo
def rot_estado(feedback):
    ha, la = hi_lo(RAM_ESTADO)
    ht, lt = hi_lo(BASE + TABS)
    hp, lp = hi_lo(PASSO_TEMPO)
    p = [
        f"st.b {SINAL_FLAGS:#x},d1",                    # instrucao original que foi sobrescrita pelo gancho
        f"movh.a a2,#{ha:#x}", f"lea a2,[a2]{la}",       # a2 = estado
        # cookie: RAM nao inicializada -> zera o estado uma vez
        "ld.w d0,[a2]12", f"movh d2,#{hi_lo(COOKIE)[0]:#x}", f"addi d2,d2,#{hi_lo(COOKIE)[1]}",
        "jeq d0,d2,Lok", "mov d0,#0", "st.w [a2]0,d0", "st.w [a2]4,d0", "st.w [a2]8,d0", "st.w [a2]12,d2",
        "Lok:",
        # temporizador do feedback: cai pelo tempo de cada ciclo, trava em 0
        f"movh.a a3,#{hp:#x}", f"ld.w d2,[a3]{lp}", "ld.w d0,[a2]4",
        "jge.u d0,d2,Ldec", "mov d0,#0", "j Lst", "Ldec:", "sub d0,d0,d2", "Lst:", "st.w [a2]4,d0",
        # bordas de subida dos bits de entrada
        f"ld.bu d3,{SINAL_FLAGS:#x}", "ld.bu d4,[a2]1", "st.b [a2]1,d3", "xor d4,d4,#255", "and d4,d3,d4",
        "and d0,d3,#1", "jeq d0,#0,Lfim",                 # b0 (freio) precisa estar acionado
        f"ld.h d0,{SINAL_VEL:#x}", f"mov d2,#{LIM_VEL}", "jge d0,d2,Lfim",   # e o carro parado
        "ld.bu d5,[a2]0", "and d0,d4,#2", "jeq d0,#0,Lant", "addi d5,d5,#1", "j Lnova",
        "Lant:", "and d0,d4,#28", "jeq d0,#0,Lfim", "addi d5,d5,#-1",
        "Lnova:", "and d5,d5,#3", "st.b [a2]0,d5",
    ]
    if feedback:   # valor mostrado no conta-giros: (posicao+1)*2000 rpm por ~1,5 s
        hf, lf = hi_lo(FEED_TEMPO)
        p += ["addi d5,d5,#1", "sh d0,d5,#11", "sh d2,d5,#5", "sub d0,d0,d2", "sh d2,d5,#4", "sub d0,d0,d2", "st.h [a2]8,d0",
              f"movh d0,#{hf:#x}", f"addi d0,d0,#{lf}", "st.w [a2]4,d0"]
    p += [
        "Lfim:",
        # posicao valida + copia da tabela de ponteiros da posicao para a RAM
        "ld.bu d5,[a2]0", "and d5,d5,#3", "st.b [a2]0,d5",
        f"movh.a a3,#{ht:#x}", f"lea a3,[a3]{lt}",
        "Lpos:", "jeq d5,#0,Lcopia", f"lea a3,[a3]{N_MAPAS * 4}", "addi d5,d5,#-1", "j Lpos",
        "Lcopia:", f"lea a2,[a2]{RAM_TAB - RAM_ESTADO}", f"mov d3,#{N_MAPAS}",
        "Lcp:", "ld.w d0,[a3]0", "st.w [a2]0,d0", "lea a3,[a3]4", "lea a2,[a2]4", "addi d3,d3,#-1", "jne d3,#0,Lcp",
        f"j {VOLTA_ESTADO:#x}",
    ]
    return p


def rot_feedback():
    ha, la = hi_lo(RAM_ESTADO)
    hc, lc = hi_lo(COOKIE)
    return [f"movh.a a2,#{ha:#x}", f"lea a2,[a2]{la}", "ld.w d0,[a2]12", f"movh d2,#{hc:#x}", f"addi d2,d2,#{lc}",
            "jne d0,d2,Lsai",                                  # estado ainda nao inicializado -> nao mexe no sinal
            "ld.w d0,[a2]4", "jeq d0,#0,Lsai", "ld.hu d15,[a2]8",
            "Lsai:", f"st.h {0xB00004FC:#x},d15", f"j {VOLTA_FEED:#x}"]


COOKIE = 0x4D4D3031


def stub(idx, aS, off, back):
    h, l = hi_lo(RAM_TAB + 4 * idx)
    if aS != 4:
        return [f"movh.a a4,#{h:#x}", f"ld.a a4,[a4]{l}", "jz.a a4,Lorig", f"j {back:#x}",
                "Lorig:", f"lea a4,[a{aS}]{off}", f"j {back:#x}"]
    # aS == a4: precisa de um registrador de apoio -> empilha a2 (push/pop de verdade: seguro com interrupcoes)
    return ["lea a10,[a10]-8", "st.a [a10]0,a2", f"movh.a a2,#{h:#x}", f"ld.a a2,[a2]{l}", "jz.a a2,Lorig",
            "lea a4,[a2]0", "ld.a a2,[a10]0", "lea a10,[a10]8", f"j {back:#x}",
            "Lorig:", "ld.a a2,[a10]0", "lea a10,[a10]8", f"lea a4,[a4]{off}", f"j {back:#x}"]


def montar(linhas, base):
    # as constantes dos `j` sao enderecos absolutos de 32 bits (BASE + flash) ou rotulos
    return tcasm.assemble(linhas, base + BASE)


def j_para(origem, destino):
    return tcasm.assemble_one(f"j {destino:#x}", origem)


# --------------------------------------------------------------------------------------------- construcao
def construir(ori_path, csv_path, saida, sitios_json, feedback=True):
    ori = open(ori_path, "rb").read()
    if len(ori) != TAM_ORI or SW_ID not in ori:
        sys.exit(f"ERRO: o arquivo nao e o ORI da Toro ({SW_ID.decode()}, {TAM_ORI:#x} bytes).")
    mapas = le_mapas(csv_path)
    confere_mapas(ori, mapas)
    sitios = le_sitios(ori, mapas, sitios_json)
    if set(ori[ROT_ESTADO:AREA_FIM]) != {0xC3}:
        sys.exit("ERRO: a area livre de flash (0x1D2000..0x1FF000) nao esta vazia (0xC3)")
    for (a, b) in (GANCHO_ESTADO, GANCHO_FEED):
        if ori[a:a + 4] != b: sys.exit(f"ERRO: gancho em 0x{a:X} nao encontra a instrucao esperada")
    out = bytearray(ori)
    log = []

    def poe(off, dados, rotulo):
        assert set(ori[off:off + len(dados)]) <= {0xC3}, f"sobrescreve codigo em 0x{off:X}"
        out[off:off + len(dados)] = dados; log.append((off, len(dados), rotulo))

    # --- slots: copias exatas dos mapas de fabrica; mesmo alinhamento (mod 4) do ponteiro original
    ptr = [[0] * N_MAPAS for _ in range(N_POS)]
    cur = SLOTS
    for p in range(1, N_POS):
        ini = cur
        for i, m in enumerate(mapas):
            while cur % 4 != m["p0"] % 4: cur += 1
            out[cur:cur + m["ln"]] = ori[m["p0"]:m["p0"] + m["ln"]]
            ptr[p][i] = BASE + cur
            m.setdefault("slot", {})[p] = cur
            cur += m["ln"]
        log.append((ini, cur - ini, f"slots posicao {p}"))
    assert cur <= AREA_FIM
    # --- tabelas de ponteiros por posicao (posicao 0 = zeros = original)
    for p in range(N_POS):
        poe(TABS + p * N_MAPAS * 4, b"".join(struct.pack("<I", v) for v in ptr[p]), f"tabela de ponteiros pos {p}")
    # --- partida: o startup NAO zera a faixa da RAM do multimapa (ver partida.py); zera aqui, antes de qualquer tarefa
    g_ini = partida.acha_gancho(ori)
    cod, _ = montar(partida.rotina(RAM_ESTADO, RAM_FIM, g_ini + 4), ROT_INI); assert ROT_INI + len(cod) <= SLOTS
    poe(ROT_INI, cod, "rotina de partida (zera a RAM do multimapa)")
    out[g_ini - BASE:g_ini - BASE + 4] = j_para(g_ini, BASE + ROT_INI); log.append((g_ini - BASE, 4, "gancho da partida"))
    # --- rotinas
    cod, _ = montar(rot_estado(feedback), ROT_ESTADO); assert len(cod) <= ROT_FEEDBACK - ROT_ESTADO, len(cod)
    poe(ROT_ESTADO, cod, "rotina de estado")
    out[GANCHO_ESTADO[0]:GANCHO_ESTADO[0] + 4] = j_para(BASE + GANCHO_ESTADO[0], BASE + ROT_ESTADO); log.append((GANCHO_ESTADO[0], 4, "gancho estado"))
    if feedback:
        cod, _ = montar(rot_feedback(), ROT_FEEDBACK); assert len(cod) <= STUBS - ROT_FEEDBACK
        poe(ROT_FEEDBACK, cod, "rotina de feedback")
        out[GANCHO_FEED[0]:GANCHO_FEED[0] + 4] = j_para(BASE + GANCHO_FEED[0], BASE + ROT_FEEDBACK); log.append((GANCHO_FEED[0], 4, "gancho feedback"))
    # --- stubs (um por ponto de leitura)
    cur = STUBS
    for s in sitios:
        back = s["pc"] + 4
        cod, _ = montar(stub(s["idx"], s["aS"], s["off"], back), cur)
        assert cur + len(cod) <= TABS
        poe(cur, cod, f"stub 0x{s['pc']:X}")
        out[s["pc"] - BASE:s["pc"] - BASE + 4] = j_para(s["pc"], BASE + cur)
        log.append((s["pc"] - BASE, 4, "ponto de leitura"))
        s["stub"] = cur
        cur += (len(cod) + 3) & ~3
    os.makedirs(saida, exist_ok=True)
    nb = os.path.join(saida, "TORO_MULTIMAPA_PROPRIO.bin")
    open(nb, "wb").write(out)
    escreve_csv(os.path.join(saida, "TORO_MULTIMAPA_PROPRIO_WinOLS.csv"), csv_path, mapas)
    dif = sum(1 for a, b in zip(ori, out) if a != b)
    rel = {"sha1_ori": hashlib.sha1(ori).hexdigest(), "sha1_saida": hashlib.sha1(out).hexdigest(), "bytes_alterados": dif,
           "pontos_de_leitura": len(sitios), "mapas": N_MAPAS, "posicoes": N_POS, "feedback_conta_giros": feedback,
           "slots_inicio": hex(SLOTS), "slots_fim": hex(max(m["slot"][N_POS - 1] + m["ln"] for m in mapas)),
           "regioes": [{"off": hex(a), "len": n, "o_que": r} for a, n, r in log if n > 4 or "tabela" in r]}
    json.dump(rel, open(os.path.join(saida, "relatorio_toro.json"), "w"), indent=1)
    return out, mapas, sitios


def escreve_csv(destino, csv_origem, mapas):
    rows = list(csv.DictReader(open(csv_origem, encoding="latin-1"), delimiter=";"))
    campos = list(rows[0].keys())
    raiz = mapas[0]["row"]["FolderName"].split("\\")[0]
    saida = []
    nome_pos = {0: "Mapa 1 (ATUAL)", 1: "Mapa 2", 2: "Mapa 3", 3: "Mapa 4"}
    for p in range(N_POS):
        for i, m in enumerate(mapas):
            r = dict(m["row"])
            delta = 0 if p == 0 else m["slot"][p] - m["p0"]
            antes = "Mapa 1 (ATUAL)"
            r["FolderName"] = r["FolderName"].replace(antes, nome_pos[p])
            r["Name"] = r["Name"].replace(f"[{antes}]", f"[{nome_pos[p]}]")
            r["IdName"] = re.sub(r"^SX_", "MM_", r["IdName"]); r["IdName"] = re.sub(r"_M\d+$", f"_M{p + 1}", r["IdName"])
            for k in ("AxisX.IdName", "AxisY.IdName"):
                if k in r: r[k] = re.sub(r"^SX_", "MM_", r[k]) + (f"_M{p + 1}" if p and r[k] not in ("", "-") else "")
            r["Comment"] = re.sub(r"^StageX:\s*", "", r.get("Comment", ""))
            r["Fieldvalues.StartAddr"] = str(int(r["Fieldvalues.StartAddr"]) + delta)
            for ax in ("X", "Y"):
                if r[f"Axis{ax}.DataSrc"] == "eRom" and int(r[f"Axis{ax}.DataAddr"]) > 0:
                    r[f"Axis{ax}.DataAddr"] = str(int(r[f"Axis{ax}.DataAddr"]) + delta)
            saida.append(r)
    with open(destino, "w", encoding="latin-1", newline="") as f:
        w = csv.DictWriter(f, fieldnames=campos, delimiter=";", lineterminator="\n"); w.writeheader(); w.writerows(saida)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--ori", required=True); ap.add_argument("--csv", required=True); ap.add_argument("--out", default="saida")
    ap.add_argument("--sitios", default=os.path.join(os.path.dirname(os.path.abspath(__file__)), "toro_sitios.json"))
    ap.add_argument("--sem-feedback", action="store_true", help="nao mexe no sinal do conta-giros")
    a = ap.parse_args()
    out, mapas, sitios = construir(a.ori, a.csv, a.out, a.sitios, feedback=not a.sem_feedback)
    print(f"ok: {len(sitios)} pontos de leitura, {len(mapas)} mapas x {N_POS} posicoes")
    print("LEMBRETE: corrija o checksum antes de gravar na ECU e teste primeiro na bancada.")
