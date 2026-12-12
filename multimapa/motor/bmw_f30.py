#!/usr/bin/env python3
"""Motor de multimapa PROPRIO - BMW 320i F30 (Bosch MEVD17.2.9, N20, SW 9VT9G40B, TC1797, 4 MB).

O que faz (sem pacote de terceiros):
  * 4 posicoes. P1, P2, P3 = copias EXATAS dos 251 mapas comutaveis (para editar no WinOLS);
    P4 = fabrica (le o mapa original). Os outros 247 mapas da lista sao COMUNS a todas as posicoes.
  * 394 pontos do codigo que geram o endereco de um mapa comutavel viram `j stub`. O stub le um
    ponteiro na RAM: 0 = refaz a instrucao original (fabrica); != 0 = endereco da copia da posicao ativa.
  * Dois gestos escolhem a posicao (os dois funcionam; o que terminar por ultimo vale):
    A) BOTAO DE MODO DE CONDUCAO, CARRO PARADO (velocidade == 0) E ACELERADOR SOLTO (< 10 %), motor ligado ou nao:
       N trocas de modo (SPORT/COMFORT/ECO) com pelo menos 0,15 s entre elas e depois 2 s sem mexer:
       3 = P1, 4 = P2, 5 = P3, 6 = P4 (fabrica). 1, 2 ou 7+ trocas sao ignoradas (uso normal do botao nao muda nada).
       Troca mais rapida que 0,15 s (ruido) cancela a contagem. Carro andando ou acelerador pisado zera a contagem.
       Trocas de/para o modo 3 (SPORT temporario que a DME liga sozinha numa pisada rapida) nao contam.
       Sinais: modo usado pela DME 0xD00088A0 (escolhe os mapas de SPORT/ECO), velocidade 0xD0005B82.
    B) RESERVA - PEDAL, MOTOR DESLIGADO (ignicao ligada): pisar o acelerador ate o fim N vezes e esperar ~1,5 s:
       3 = P1, 4 = P2, 5 = P3, 6 = P4 (fabrica). Com o motor girando (>= 100 rpm) esse gesto nao conta.
       Pisar e segurar por 5 s cancela. Sinais: pedal 0xD0009CF0 (4096 = 100 %), rpm 0xD00000B2 (1 rpm/bit).
    Relogio: STM_TIM0 (90 MHz).
  * A rotina dos gestos roda logo depois do firmware gravar o pedal (0x8036A130).
  * Na partida (logo depois do startup zerar a .bss, 0x800F8126) uma rotina zera a RAM do multimapa.
    A area usada (0xD001D200..0xD001D640) NAO e zerada pelo startup original, por isso o gancho.
    Consequencia: toda vez que a ECU liga, comeca na P4 (fabrica).

Uso:  python3 -I bmw_f30.py --ori F30_ORI.bin --csv LISTA_WINOLS.csv --out saida/
So biblioteca padrao (+ tcasm.py deste diretorio). Validacao: valida_f30.py (emulacao Unicorn).
"""
import argparse, csv, hashlib, json, os, struct, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import tcasm, partida

BASE = 0x80000000
SW_ID = b"9VT9G40B"; TAM_ORI = 0x400000
AREA_INI, AREA_FIM = 0x3A0000, 0x3FFB70     # flash livre (preenchida com 0xC3) medida na F30
ROT_INI = 0x3A0000                          # zera a RAM do multimapa na partida
ROT_ESTADO = 0x3A0100                       # gestos (botao de modo / pedal) + troca da tabela de ponteiros
STUBS = 0x3A0800
TABS = 0x3A4000; TAB_PASSO = 0x400          # 4 tabelas de ponteiros (uma por posicao)
SLOTS = 0x3A5000                            # copias P1..P3
RAM_TAB = 0xD001D200                        # 251 ponteiros (um por mapa comutavel)
RAM_EST = 0xD001D600                        # +0 cookie, +4 posicao 0..3, +5 contagem pedal, +6 pisado, +7 aplicada,
                                            # +8 t_ultimo pedal, +12 modo anterior, +13 contagem botao, +16 t_ultima troca de modo
RAM_FIM = 0xD001D640
COOKIE = 0x46333032                         # "F302"
GANCHO_INI = (0x800F8126, bytes.fromhex("0d00c004"))   # isync logo depois do laco que zera a .bss
GANCHO_EST = (0x8036A132, bytes.fromhex("910000fd"))   # movh.a a15,#0xd000 logo depois de gravar o pedal
SINAL_PEDAL, SINAL_RPM, STM_TIM0 = 0xD0009CF0, 0xD00000B2, 0xF0000210
PEDAL_ALTO, PEDAL_BAIXO = 3277, 410         # 80 % e 10 % (histerese)
RPM_PARADO = 100
SINAL_MODO, SINAL_VEL = 0xD00088A0, 0xD0005B82   # modo de conducao (byte) e velocidade (u16) - achados no arquivo
VEL_PARADO = 1                              # velocidade < 1 (== 0), igual ao criterio do launch control de fabrica
MODO_AUTO = 3                               # modo 3 = SPORT temporario que a DME liga sozinha (pisada rapida): nao conta
STM_HZ = 90_000_000
PAUSA, SEGURA = int(1.5 * STM_HZ), 5 * STM_HZ
PAUSA_MODO, TROCA_MIN = 2 * STM_HZ, int(0.15 * STM_HZ)
N_POS, N_SLOTS, FABRICA = 4, 3, 3           # FABRICA = indice (0..3) da posicao de fabrica (P4)


def hl(v):
    """divide v em (hi, lo) para movh + addi/lea (lo com sinal)"""
    lo = v & 0xFFFF
    if lo >= 0x8000: lo -= 0x10000
    return ((v - lo) >> 16) & 0xFFFF, lo

def j_para(de, para): return tcasm.assemble_one(f"j {para:#x}", de)

def mov_d_a(d, a):   # mov.d dX,aY (16 bits) + nop (16 bits)
    return (".word", 0x80 | (d << 8) | (a << 12))


def rot_estado(volta, nmapas):
    hE, lE = hl(RAM_EST); hC, lC = hl(COOKIE); hP, lP = hl(SINAL_PEDAL)
    hPA, lPA = hl(PAUSA); hS, lS = hl(SEGURA); hT, lT = hl(BASE + TABS); hR, lR = hl(RAM_TAB)
    hM, lM = hl(SINAL_MODO); hV, lV = hl(SINAL_VEL); hPB, lPB = hl(PAUSA_MODO); hMI, lMI = hl(TROCA_MIN)
    return [
        "lea a10,[a10]-40",
        "st.a [a10]0,a2", "st.a [a10]4,a3", "st.w [a10]8,d0", "st.w [a10]12,d1", "st.w [a10]16,d2",
        "st.w [a10]20,d3", "st.w [a10]24,d4", "st.w [a10]28,d5", "st.w [a10]32,d6",
        f"movh.a a2,#{hE:#x}", f"lea a2,[a2]{lE}",
        f"ld.w d4,{STM_TIM0:#x}",                                   # d4 = relogio
        f"movh.a a3,#{hM:#x}", f"ld.bu d5,[a3]{lM}",                # d5 = modo de conducao atual
        "ld.w d0,[a2]0", f"movh d1,#{hC:#x}", f"addi d1,d1,#{lC}",
        "jeq d0,d1,Lok",
        # RAM sem o cookie: comeca na fabrica, contagens zeradas, forca recopiar a tabela
        "st.w [a2]0,d1", f"mov d0,#{FABRICA}", "st.b [a2]4,d0", "mov d0,#0", "st.b [a2]5,d0", "st.b [a2]6,d0",
        "st.b [a2]13,d0", "mov d0,#255", "st.b [a2]7,d0", "st.w [a2]8,d4", "st.b [a2]12,d5", "st.w [a2]16,d4",
        "Lok:",
        # ---- gesto A: botao de modo de conducao com o carro parado
        f"movh.a a3,#{hV:#x}", f"ld.hu d0,[a3]{lV}",                # d0 = velocidade
        "ld.bu d1,[a2]12", "st.b [a2]12,d5",                         # d1 = modo anterior; guarda o atual
        f"mov d2,#{VEL_PARADO}", "jge.u d0,d2,LBzera",
        f"movh.a a3,#{hP:#x}", f"ld.h d0,[a3]{lP}",                 # d0 = pedal
        f"mov d2,#{PEDAL_BAIXO}", "jlt d0,d2,LBparado",
        "LBzera:",
        "mov d0,#0", "st.b [a2]13,d0", "j LA",                       # andando ou acelerando: zera a contagem
        "LBparado:",
        "ld.w d2,[a2]16", "sub d3,d4,d2",                            # d3 = tempo desde a ultima troca de modo
        "ld.bu d0,[a2]13",
        "jeq d1,d5,LBigual",
        f"jeq d1,#{MODO_AUTO},LBigual", f"jeq d5,#{MODO_AUTO},LBigual",   # SPORT temporario automatico: nao conta
        "st.w [a2]16,d4",                                            # o modo mudou
        "jeq d0,#0,LBconta",
        f"movh d2,#{hMI:#x}", f"addi d2,d2,#{lMI}", "jge.u d3,d2,LBconta",
        "mov d0,#0", "st.b [a2]13,d0", "j LA",                       # troca rapida demais (ruido): cancela
        "LBconta:",
        "addi d0,d0,#1", "jlt.u d0,#15,LBc", "mov d0,#15",
        "LBc:", "st.b [a2]13,d0", "j LA",
        "LBigual:",
        "jeq d0,#0,LA",
        f"movh d2,#{hPB:#x}", f"addi d2,d2,#{lPB}", "jlt.u d3,d2,LA",
        "mov d2,#0", "st.b [a2]13,d2",                               # pausa: aplica e zera a contagem
        "addi d0,d0,#-3", "jge.u d0,#4,LA",                          # 3..6 trocas -> posicao 0..3
        "st.b [a2]4,d0",
        "LA:",
        # ---- gesto B (reserva): pedal com o motor desligado
        f"ld.h d0,{SINAL_RPM:#x}", f"mov d1,#{RPM_PARADO}",
        "jlt.u d0,d1,Lparado",
        "mov d0,#0", "st.b [a2]5,d0", "st.b [a2]6,d0", "j Lapl",          # motor girando: zera o gesto
        "Lparado:",
        f"movh.a a3,#{hP:#x}", f"ld.h d0,[a3]{lP}",                 # d0 = pedal
        "ld.bu d1,[a2]6", "ld.w d2,[a2]8", "sub d3,d4,d2",           # d3 = tempo desde o ultimo evento
        "jne d1,#0,Lpisado",
        f"mov d2,#{PEDAL_ALTO}", "jlt d0,d2,Lsolto",
        "mov d1,#1", "st.b [a2]6,d1", "st.w [a2]8,d4", "j Lapl",      # acabou de pisar
        "Lsolto:",
        "ld.bu d1,[a2]5", "jeq d1,#0,Lapl",
        f"movh d2,#{hPA:#x}", f"addi d2,d2,#{lPA}", "jlt.u d3,d2,Lapl",
        "mov d2,#0", "st.b [a2]5,d2",                                  # pausa: aplica e zera a contagem
        "addi d1,d1,#-3", "jge.u d1,#4,Lapl",                          # 3..6 pisadas -> posicao 0..3
        "st.b [a2]4,d1", "j Lapl",
        "Lpisado:",
        f"mov d2,#{PEDAL_BAIXO}", "jge d0,d2,Lsegura",
        "mov d1,#0", "st.b [a2]6,d1", "st.w [a2]8,d4",                 # soltou: conta uma pisada
        "ld.bu d1,[a2]5", "addi d1,d1,#1", "jlt.u d1,#15,Lcnt", "mov d1,#15",
        "Lcnt:", "st.b [a2]5,d1", "j Lapl",
        "Lsegura:",
        f"movh d2,#{hS:#x}", f"addi d2,d2,#{lS}", "jlt.u d3,d2,Lapl",
        "mov d1,#0", "st.b [a2]5,d1",                                  # segurou demais: cancela
        "Lapl:",
        "ld.bu d0,[a2]4", "and d0,d0,#3", "st.b [a2]4,d0",
        "ld.bu d1,[a2]7", "jeq d0,d1,Lfim",
        "st.b [a2]7,d0",
        f"movh.a a3,#{hT:#x}", f"lea a3,[a3]{lT}",
        "Lpos:", "jeq d0,#0,Lcp0", f"lea a3,[a3]{TAB_PASSO}", "addi d0,d0,#-1", "j Lpos",
        "Lcp0:", f"movh.a a2,#{hR:#x}", f"lea a2,[a2]{lR}", f"mov d1,#{nmapas}",
        "Lcp:", "ld.w d0,[a3]0", "st.w [a2]0,d0", "lea a3,[a3]4", "lea a2,[a2]4", "addi d1,d1,#-1", "jne d1,#0,Lcp",
        "Lfim:",
        "ld.a a2,[a10]0", "ld.a a3,[a10]4", "ld.w d0,[a10]8", "ld.w d1,[a10]12", "ld.w d2,[a10]16",
        "ld.w d3,[a10]20", "ld.w d4,[a10]24", "ld.w d5,[a10]28", "ld.w d6,[a10]32", "lea a10,[a10]40",
        "movh.a a15,#0xd000",                                          # instrucao original
        f"j {volta:#x}"]


def stub(s, mi, volta):
    """s = ponto de f30_sitios.json; mi = indice do mapa na tabela de ponteiros"""
    hP, lP = hl(RAM_TAB + 4 * mi); d = s["delta"]
    if s["tipo"] == "lea":
        aD, aS = s["rD"], s["rS"]
        p = [f"movh.a {aD},#{hP:#x}", f"ld.a {aD},[{aD}]{lP}", f"jz.a {aD},Lo"]
        if d: p.append(f"lea {aD},[{aD}]{d}")
        p += [f"j {volta:#x}", "Lo:"]
        if aD == aS: p += [f"movh.a {aD},#{s['hi']:#x}", f"lea {aD},[{aD}]{s['off']}"]   # aS == movh (mesmo bloco)
        else: p += [f"lea {aD},[{aS}]{s['off']}"]
        return p + [f"j {volta:#x}"]
    # endereco em registrador de dados: addi dX,dX,#lo  (dX ainda tem o valor do movh)
    dX = s["rD"]; assert dX == s["rS"]
    p = ["lea a10,[a10]-8", "st.a [a10]0,a2", f"movh.a a2,#{hP:#x}", f"ld.a a2,[a2]{lP}", "jz.a a2,Lo"]
    if d: p.append(f"lea a2,[a2]{d}")
    p += [mov_d_a(int(dX[1:]), 2), "ld.a a2,[a10]0", "lea a10,[a10]8", f"j {volta:#x}",
          "Lo:", "ld.a a2,[a10]0", "lea a10,[a10]8", f"addi {dX},{dX},#{s['off']}", f"j {volta:#x}"]
    return p


def esz(o): return 1 if o == "eByte" else 2

def itens(r):
    c, rw = int(r["Columns"]), int(r["Rows"])
    it = [("D", int(r["Fieldvalues.StartAddr"]), c * rw * esz(r["DataOrg"]))]
    for ax, n in (("X", c), ("Y", rw)):
        if r[f"Axis{ax}.DataSrc"] == "eRom" and int(r[f"Axis{ax}.DataAddr"]) > 0:
            it.append((ax, int(r[f"Axis{ax}.DataAddr"]), n * esz(r[f"Axis{ax}.DataOrg"])))
    return it


def construir(ori_path, csv_path, saida, sitios_json):
    ori = open(ori_path, "rb").read()
    if len(ori) != TAM_ORI or SW_ID not in ori:
        sys.exit(f"ERRO: o arquivo nao e o ORI da F30 ({SW_ID.decode()}, {TAM_ORI:#x} bytes).")
    sj = json.load(open(sitios_json))
    rows = list(csv.DictReader(open(csv_path, encoding="latin-1"), delimiter=";"))
    campos = list(rows[0].keys())
    mapas = {int(k): (v["base"], v["fim"]) for k, v in sj["mapas"].items()}
    ordem = sorted(mapas)                                  # indice na tabela de ponteiros
    mi = {k: i for i, k in enumerate(ordem)}
    sitios = sj["sitios"]
    if set(ori[AREA_INI:AREA_FIM]) != {0xC3}: sys.exit("ERRO: a area livre de flash nao esta vazia (0xC3)")
    for (pc, b) in (GANCHO_INI, GANCHO_EST):
        if ori[pc - BASE:pc - BASE + 4] != b: sys.exit(f"ERRO: gancho {pc:#x} nao encontra a instrucao esperada")
    for s in sitios:
        lo, hi = mapas[s["mapa"]]
        assert 0 <= s["delta"] < hi - lo
    out = bytearray(ori); log = []

    def poe(off, dados, rotulo):
        assert AREA_INI <= off and off + len(dados) <= AREA_FIM and set(ori[off:off + len(dados)]) == {0xC3}, hex(off)
        assert all(x == 0xC3 for x in out[off:off + len(dados)]), f"sobreposicao em {off:#x}"
        out[off:off + len(dados)] = dados; log.append((off, len(dados), rotulo))

    def gancho(pc, alvo, rotulo):
        out[pc - BASE:pc - BASE + 4] = j_para(pc, BASE + alvo); log.append((pc - BASE, 4, rotulo))

    # --- copias P1..P3 (mesmo alinhamento mod 4 do original)
    slot = [{} for _ in range(N_SLOTS)]
    cur = SLOTS
    for p in range(N_SLOTS):
        ini = cur
        for k in sorted(mapas, key=lambda x: mapas[x][0]):
            b, hi = mapas[k]
            while cur % 4 != b % 4: cur += 1
            slot[p][k] = cur; cur += hi - b
        log.append((ini, cur - ini, f"copias posicao {p + 1}"))
    if cur > AREA_FIM: sys.exit("ERRO: as copias nao cabem na area livre")
    for p in range(N_SLOTS):
        for k, (b, hi) in mapas.items():
            poe(slot[p][k], ori[b:hi], f"copia P{p + 1} mapa {k}")
    # --- tabelas de ponteiros (P4 = zeros = fabrica)
    for p in range(N_POS):
        v = [BASE + slot[p][k] if p < N_SLOTS else 0 for k in ordem]
        poe(TABS + p * TAB_PASSO, b"".join(struct.pack("<I", x) for x in v), f"tabela de ponteiros P{p + 1}")
    # --- rotinas
    assert partida.acha_gancho(ori) == GANCHO_INI[0]
    cod, _ = tcasm.assemble(partida.rotina(RAM_TAB, RAM_FIM, GANCHO_INI[0] + 4), BASE + ROT_INI); assert len(cod) <= ROT_ESTADO - ROT_INI
    poe(ROT_INI, cod, "rotina de partida (zera a RAM do multimapa)"); gancho(GANCHO_INI[0], ROT_INI, "gancho da partida")
    cod, lab = tcasm.assemble(rot_estado(GANCHO_EST[0] + 4, len(ordem)), BASE + ROT_ESTADO); assert len(cod) <= STUBS - ROT_ESTADO
    poe(ROT_ESTADO, cod, "rotina dos gestos (botao de modo / pedal)"); gancho(GANCHO_EST[0], ROT_ESTADO, "gancho dos gestos (depois de gravar o pedal)")
    # --- stubs
    cur = STUBS
    for s in sitios:
        cod, _ = tcasm.assemble(stub(s, mi[s["mapa"]], s["pc"] + 4), BASE + cur)
        assert cur + len(cod) <= TABS
        poe(cur, cod, f"stub {s['pc']:#x}"); gancho(s["pc"], cur, "ponto de leitura")
        s["stub"] = BASE + cur; cur += (len(cod) + 3) & ~3
    os.makedirs(saida, exist_ok=True)
    nb = os.path.join(saida, "BMW_F30_MULTIMAPA_PROPRIO.bin"); open(nb, "wb").write(out)
    comuns_tocados = escreve_csv(os.path.join(saida, "BMW_F30_MULTIMAPA_PROPRIO_WinOLS.csv"), campos, rows, mapas, slot, out, ori)
    dif = sum(1 for a, b in zip(ori, out) if a != b)
    rel = {"sha1_ori": hashlib.sha1(ori).hexdigest(), "sha1_saida": hashlib.sha1(out).hexdigest(), "bytes_alterados": dif,
           "mapas_comutaveis": len(mapas), "mapas_comuns": len(rows) - len(mapas), "posicoes": N_POS,
           "pontos_de_leitura_trocados": len(sitios),
           "pontos_extras_alem_do_inicio_do_mapa": [{"pc": hex(s["pc"]), "instrucao": s["texto"], "mapa": rows[s["mapa"]]["Name"],
                                                     "delta": s["delta"]} for s in sitios if s["origem"] != "inicio_do_mapa"],
           "gestos": {
               "A_botao_de_modo": {"condicao": f"carro parado (velocidade == 0) e acelerador solto (< {PEDAL_BAIXO} = 10 %), motor ligado ou desligado",
                                   "nao_conta": f"trocas de/para o modo {MODO_AUTO} (SPORT temporario automatico da DME)",
                                   "toque": "cada troca de modo de conducao (SPORT/COMFORT/ECO) conta 1",
                                   "intervalo_minimo_entre_trocas_s": TROCA_MIN / STM_HZ,
                                   "troca_mais_rapida": "cancela a contagem (ruido)",
                                   "pausa_para_aplicar_s": PAUSA_MODO / STM_HZ,
                                   "trocas": {"3": "P1", "4": "P2", "5": "P3", "6": "P4 (fabrica)"},
                                   "ignorado": "1, 2 ou 7+ trocas; carro andando ou acelerador pisado zera a contagem"},
               "B_reserva_pedal": {"condicao": f"rpm < {RPM_PARADO} (motor desligado, ignicao ligada)",
                                   "pisada": f"pedal >= {PEDAL_ALTO} (80 %) e depois <= {PEDAL_BAIXO} (10 %)",
                                   "pausa_para_aplicar_s": PAUSA / STM_HZ, "segurar_cancela_s": SEGURA / STM_HZ,
                                   "pisadas": {"3": "P1", "4": "P2", "5": "P3", "6": "P4 (fabrica)"}},
               "posicao_ao_ligar": "P4 (fabrica)"},
           "sinais": {"modo_de_conducao": hex(SINAL_MODO), "velocidade": hex(SINAL_VEL), "pedal": hex(SINAL_PEDAL), "rpm": hex(SINAL_RPM), "relogio": f"STM_TIM0 {STM_TIM0:#x} @ {STM_HZ} Hz"},
           "ganchos": {"partida": hex(GANCHO_INI[0]), "gestos": hex(GANCHO_EST[0])},
           "ram": {"tabela": hex(RAM_TAB), "estado": hex(RAM_EST), "fim": hex(RAM_FIM)},
           "mapas_comuns_que_dividem_bytes_com_um_comutavel": comuns_tocados,
           "regioes": [{"off": hex(a), "len": n, "o_que": r} for a, n, r in log if n > 4 and not r.startswith(("copia P", "stub"))]}
    json.dump(rel, open(os.path.join(saida, "relatorio_bmw_f30.json"), "w"), indent=1, ensure_ascii=False)
    return out, rows, mapas, slot, sitios, ordem


def escreve_csv(destino, campos, rows, mapas, slot, out, ori):
    def pasta(r): return r["FolderName"].replace("STAGEX\\", "", 1)
    saida, usados, tocados = [], set(), []
    regioes = sorted(mapas.items(), key=lambda x: x[1][0])
    for p in range(1, N_POS + 1):
        for k in sorted(mapas):
            r0 = rows[k]; r = dict(r0); b, hi = mapas[k]
            r["Name"] = r0["Name"] + (" P4 ORI" if p == 4 else f" P{p}")
            if p == 4:
                r["FolderName"] = f"F30\\POSICAO 4 (fabrica)\\{pasta(r0)}"
                r["Comment"] = f"POSICAO 4 - MAPA DE FABRICA (ORI) | {r0['Comment']}"
            else:
                dl = slot[p - 1][k] - b
                r["FolderName"] = f"F30\\POSICAO {p}\\{pasta(r0)}"
                r["IdName"] = f"{r0['IdName']}_P{p}"
                r["Fieldvalues.StartAddr"] = str(int(r0["Fieldvalues.StartAddr"]) + dl)
                for ax in "XY":
                    if r0[f"Axis{ax}.DataSrc"] == "eRom" and int(r0[f"Axis{ax}.DataAddr"]) > 0:
                        r[f"Axis{ax}.DataAddr"] = str(int(r0[f"Axis{ax}.DataAddr"]) + dl)
                        if r0[f"Axis{ax}.IdName"]: r[f"Axis{ax}.IdName"] = f"{r0[f'Axis{ax}.IdName']}_P{p}"
                r["Comment"] = f"POSICAO {p} | copia do mapa de fabrica em {int(r0['Fieldvalues.StartAddr']):06X} (edite aqui) | {r0['Comment']}"
                for (_, a, n), (_, a0, n0) in zip(itens(r), itens(r0)):
                    assert out[a:a + n] == ori[a0:a0 + n0], f"copia diferente {r['Name']}"
            assert r["IdName"] not in usados, r["IdName"]; usados.add(r["IdName"]); saida.append(r)
    for i, r0 in enumerate(rows):
        if i in mapas: continue
        r = dict(r0); r["FolderName"] = f"F30\\COMUM (todas as posicoes)\\{pasta(r0)}"
        toca = [k for _, a, n in itens(r0) for k, (b, hi) in regioes if a < hi and a + n > b]
        aviso = ""
        if toca:
            aviso = " | ATENCAO: divide bytes com " + ", ".join(rows[k]["Name"] for k in sorted(set(toca))) + \
                    " (comutavel): editar aqui muda so a fabrica (P4) desse mapa"
            tocados.append({"mapa_comum": r0["Name"], "comutaveis": [rows[k]["Name"] for k in sorted(set(toca))]})
        r["Comment"] = f"COMUM: vale para todas as posicoes{aviso} | {r0['Comment']}"
        assert r["IdName"] not in usados; usados.add(r["IdName"]); saida.append(r)
    with open(destino, "w", encoding="latin-1", newline="") as f:
        w = csv.DictWriter(f, fieldnames=campos, delimiter=";", lineterminator="\r\n"); w.writeheader(); w.writerows(saida)
    return tocados


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--ori", required=True); ap.add_argument("--csv", required=True); ap.add_argument("--out", default="saida")
    ap.add_argument("--sitios", default=os.path.join(os.path.dirname(os.path.abspath(__file__)), "f30_sitios.json"))
    a = ap.parse_args()
    out, rows, mapas, slot, sitios, ordem = construir(a.ori, a.csv, a.out, a.sitios)
    print(f"ok: {len(sitios)} pontos de leitura trocados, {len(mapas)} mapas comutaveis x {N_POS} posicoes, "
          f"{len(rows) - len(mapas)} mapas comuns")
    print("LEMBRETE: corrija o checksum antes de gravar na ECU e teste primeiro na bancada.")
