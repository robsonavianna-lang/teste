#!/usr/bin/env python3
"""Valida por EMULACAO (Unicorn/TriCore) o bin gerado por bmw_f30.py.
 1) cada ponto de leitura (394): ponteiro 0 => resultado IGUAL ao da instrucao original do ORI;
    ponteiro != 0 => endereco da copia (+ delta); nenhum outro registrador muda; volta para pc+4
 2) rotina de partida: zera exatamente a RAM do multimapa, nada fora dela, registradores preservados
 3) rotina dos gestos vs modelo em Python: sequencias aleatorias de modo de conducao/velocidade/pedal/rpm/relogio
    (RAM zerada, suja, com estado), tabela de ponteiros na RAM, a15 = 0xD0000000 (instrucao original), registradores preservados
 4) cenarios em tempo real (chamada a cada 10 ms):
    botao de modo com o carro parado: 3/4/5/6 trocas -> P1/P2/P3/P4; 1, 2, 7 trocas, carro andando, acelerador pisado,
    ruido rapido e o modo 3 automatico (pisada rapida) ignoram;
    pedal (reserva): 3/4/5/6 pisadas -> P1/P2/P3/P4, motor ligado ignora, contagem errada ignora, segurar cancela
 5) copias == dados de fabrica, tabelas, bytes alterados so na area livre + ganchos
 6) leitura REAL: a partir de cada ponto, o codigo do ORI segue rodando (150 instrucoes do firmware) com ponteiro 0 e com a copia P1:
    os valores lidos do mapa e os registradores de dados tem que ser iguais, e com a copia nenhum byte do mapa
    original pode ser lido
uso: python3 -I valida_f30.py ORI.bin SAIDA.bin [--sitios f30_sitios.json]"""
import sys, os, json, struct, random, argparse
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bmw_f30 as M, partida
from unicorn import *
import unicorn.tricore_const as C

R = {f"a{i}": getattr(C, f"UC_TRICORE_REG_A{i}") for i in range(16)}
R.update({f"d{i}": getattr(C, f"UC_TRICORE_REG_D{i}") for i in range(16)})
PC = C.UC_TRICORE_REG_PC
CSA0, NCSA = 0xD0012000, 60
PILHA = 0xD0010000
link = lambda a: ((a >> 28) << 16) | ((a >> 6) & 0xFFFF)


def novo(img):
    uc = Uc(UC_ARCH_TRICORE, UC_MODE_LITTLE_ENDIAN)
    uc.mem_map(0x80000000, 0x400000); uc.mem_write(0x80000000, bytes(img))
    uc.mem_map(0xD0000000, 0x20000)
    uc.mem_map(0xF0000000, 0x10000)   # pagina minima do unicorn-tricore
    return uc

def csa(uc):
    for i in range(NCSA):
        uc.mem_write(CSA0 + 64 * i, struct.pack("<I", link(CSA0 + 64 * (i + 1)) if i < NCSA - 1 else 0))
    uc.reg_write(C.UC_TRICORE_REG_PCXI, 0)
    uc.reg_write(C.UC_TRICORE_REG_FCX, link(CSA0)); uc.reg_write(C.UC_TRICORE_REG_LCX, link(CSA0 + 64 * (NCSA - 1)))

def regs_aleatorios(rnd):
    ini = {f"a{i}": rnd.randrange(0x80100000, 0x80300000) & ~3 for i in range(2, 16)}
    ini.update({f"d{i}": rnd.randrange(1 << 32) for i in range(16)})
    ini["a10"] = PILHA; ini["a0"] = 0xD0009800; ini["a1"] = 0x80035E58
    return ini

def u32(b, o): return struct.unpack_from("<I", b, o)[0]


def main(ori_p, out_p, sit_p):
    ori = open(ori_p, "rb").read(); out = open(out_p, "rb").read()
    sj = json.load(open(sit_p)); sitios = sj["sitios"]
    mapas = {int(k): (v["base"], v["fim"]) for k, v in sj["mapas"].items()}
    ordem = sorted(mapas); mi = {k: i for i, k in enumerate(ordem)}; nm = len(ordem)
    tab = {p: [u32(out, M.TABS + p * M.TAB_PASSO + 4 * i) for i in range(nm)] for p in range(4)}
    rnd = random.Random(30); falhas = 0
    assert all(v == 0 for v in tab[3])

    # ------------------------------------------------------------ 1) pontos de leitura
    ok = n = 0
    for s in sitios:
        for modo in ("zero", "ptr"):
            n += 1
            ini = regs_aleatorios(rnd)
            ini[s["rS"]] = (s["hi"] << 16) & 0xFFFFFFFF       # valor que o movh deixou no registrador base
            # esperado (zero): roda a instrucao ORIGINAL no ORI
            u0 = novo(ori)
            for k, v in ini.items(): u0.reg_write(R[k], v)
            u0.emu_start(s["pc"], s["pc"] + 4, count=1)
            esp0 = u0.reg_read(R[s["rD"]])
            uc = novo(out)
            for k, v in ini.items(): uc.reg_write(R[k], v)
            ptr = 0 if modo == "zero" else tab[rnd.randrange(3)][mi[s["mapa"]]]
            uc.mem_write(M.RAM_TAB + 4 * mi[s["mapa"]], struct.pack("<I", ptr))
            uc.emu_start(s["pc"], s["pc"] + 4, count=40)
            esp = esp0 if modo == "zero" else (ptr + s["delta"]) & 0xFFFFFFFF
            ruim = [k for k in ini if k != s["rD"] and uc.reg_read(R[k]) != ini[k]]
            if uc.reg_read(R[s["rD"]]) != esp or uc.reg_read(PC) != s["pc"] + 4 or ruim:
                falhas += 1; print("FALHA ponto", hex(s["pc"]), modo, hex(uc.reg_read(R[s["rD"]])), hex(esp), ruim)
            else: ok += 1
    print(f"[1] pontos de leitura: {ok}/{n} ok (ponteiro 0 = instrucao original do ORI; copia = endereco certo; registradores preservados)")

    # ------------------------------------------------------------ 2) rotina de partida
    ok, n = partida.valida(novo, R, PC, ori, out, M.RAM_TAB, M.RAM_FIM, rnd)
    falhas += n - ok
    print(f"[2] rotina de partida: {ok}/{n} ok (zera {M.RAM_TAB:#x}..{M.RAM_FIM:#x}, nada mais; registradores preservados)")

    # ------------------------------------------------------------ 3) rotina do gesto vs modelo
    def modelo():
        st = {"ok": False}
        def passo(pedal, rpm, t, ram_valida, modo=0, vel=0):
            modo &= 0xFF; vel &= 0xFFFF
            if not st.get("ok") and not ram_valida:
                st.update(ok=True, pos=M.FABRICA, cnt=0, pis=0, t=t, modo=modo, cntb=0, tb=t)
            ant = st["modo"]; st["modo"] = modo                      # gesto A: botao de modo, carro parado
            if vel >= M.VEL_PARADO or pedal >= M.PEDAL_BAIXO:
                st["cntb"] = 0
            else:
                dtb = (t - st["tb"]) & 0xFFFFFFFF
                if ant != modo and M.MODO_AUTO not in (ant, modo):
                    st["tb"] = t
                    if st["cntb"] and dtb < M.TROCA_MIN: st["cntb"] = 0
                    else: st["cntb"] = min(st["cntb"] + 1, 15)
                elif st["cntb"] and dtb >= M.PAUSA_MODO:
                    c = st["cntb"] - 3; st["cntb"] = 0
                    if 0 <= c < 4: st["pos"] = c
            if (rpm & 0xFFFFFFFF) >= M.RPM_PARADO:                    # gesto B: pedal, motor desligado
                st["cnt"] = 0; st["pis"] = 0
            else:
                dt = (t - st["t"]) & 0xFFFFFFFF
                if not st["pis"]:
                    if pedal >= M.PEDAL_ALTO: st["pis"] = 1; st["t"] = t
                    elif st["cnt"] and dt >= M.PAUSA:
                        c = st["cnt"] - 3; st["cnt"] = 0
                        if 0 <= c < 4: st["pos"] = c
                else:
                    if pedal < M.PEDAL_BAIXO: st["pis"] = 0; st["t"] = t; st["cnt"] = min(st["cnt"] + 1, 15)
                    elif dt >= M.SEGURA: st["cnt"] = 0
            st["pos"] &= 3
            return dict(st)
        return passo, st
    def roda_gesto(uc, pedal, rpm, t, rnd, modo=0, vel=0):
        uc.mem_write(M.SINAL_PEDAL, struct.pack("<h", pedal)); uc.mem_write(M.SINAL_RPM, struct.pack("<h", rpm))
        uc.mem_write(M.SINAL_MODO, bytes([modo & 0xFF])); uc.mem_write(M.SINAL_VEL, struct.pack("<H", vel & 0xFFFF))
        uc.mem_write(M.STM_TIM0, struct.pack("<I", t & 0xFFFFFFFF))
        ini = regs_aleatorios(rnd)
        for k, v in ini.items(): uc.reg_write(R[k], v)
        uc.emu_start(M.GANCHO_EST[0], M.GANCHO_EST[0] + 4, count=5000)
        ruim = [k for k in ini if k != "a15" and uc.reg_read(R[k]) != ini[k]]
        return ruim, uc.reg_read(R["a15"]), uc.reg_read(PC)
    erros = total = 0
    for rodada in range(60):
        uc = novo(out); passo, st = modelo(); modo = rodada % 3
        t = rnd.randrange(1 << 32)
        if modo == 1: uc.mem_write(M.RAM_TAB, bytes(rnd.randrange(256) for _ in range(M.RAM_FIM - M.RAM_TAB)))
        valida = False
        if modo == 2:   # estado valido preexistente (ex.: reset a quente)
            p0, c0, s0 = rnd.randrange(4), rnd.randrange(8), rnd.randrange(2)
            m0, cb0, tb0 = rnd.randrange(4), rnd.randrange(8), (t - rnd.randrange(400_000_000)) & 0xFFFFFFFF
            uc.mem_write(M.RAM_EST, struct.pack("<IBBBBIBBBBI", M.COOKIE, p0, c0, s0, p0, t, m0, cb0, 0, 0, tb0))
            uc.mem_write(M.RAM_TAB, b"".join(struct.pack("<I", x) for x in tab[p0]))
            st.update(ok=True, pos=p0, cnt=c0, pis=s0, t=t, modo=m0, cntb=cb0, tb=tb0); valida = True
        modo = rnd.randrange(4)
        for k in range(200):
            t = (t + rnd.choice([rnd.randrange(1, 2_000_000), rnd.randrange(10_000_000, 20_000_000), rnd.randrange(50_000_000, 200_000_000),
                                 rnd.randrange(1, 600_000_000)])) & 0xFFFFFFFF
            pedal = rnd.choice([0, 100, 409, 410, 411, 2000, 3276, 3277, 4096, 0x7FFF, -5, rnd.randrange(-32768, 32768)])
            rpm = rnd.choice([0, 0, 0, 50, 99, 100, 101, 800, 3000, -1])
            if rnd.random() < 0.5: modo = rnd.choice([0, 1, 2, 3, 3, modo ^ 1, rnd.randrange(256)])
            vel = rnd.choice([0, 0, 0, 0, 1, 2, 5, 300, 0xFFFF, rnd.randrange(0x10000)])
            ruim, a15, pc = roda_gesto(uc, pedal, rpm, t, rnd, modo, vel)
            e = passo(pedal, rpm, t, valida, modo, vel); total += 1
            m = uc.mem_read(M.RAM_EST, 20)
            tabr = [u32(uc.mem_read(M.RAM_TAB + 4 * i, 4), 0) for i in range(nm)]
            if (m[4], m[5], m[6]) != (e["pos"], e["cnt"], e["pis"]) or u32(m, 8) != e["t"] or tabr != tab[e["pos"]] \
                    or (m[12], m[13], u32(m, 16)) != (e["modo"], e["cntb"], e["tb"]) \
                    or a15 != 0xD0000000 or ruim or pc != M.GANCHO_EST[0] + 4:
                erros += 1
                if erros < 6: print("FALHA gesto", rodada, k, pedal, rpm, list(m), e, hex(a15), ruim)
    falhas += erros
    print(f"[3] rotina dos gestos: {total - erros}/{total} passos iguais ao modelo (RAM zerada/suja/com estado); tabela, a15 e registradores ok")

    # ------------------------------------------------------------ 4) cenarios em tempo real
    def cenario(pisadas, rpm=0, segura=False, pos_ini=None):
        uc = novo(out); t = 123456789; dt = M.STM_HZ // 100       # chamada a cada 10 ms
        uc.mem_write(M.RAM_TAB, bytes(M.RAM_FIM - M.RAM_TAB))      # como depois da rotina de partida
        seq = [0] * 50
        for _ in range(pisadas): seq += [4096] * 25 + [0] * 25      # 0,25 s pisado + 0,25 s solto
        if segura: seq += [4096] * 600
        seq += [0] * 250                                             # 2,5 s parado
        for v in seq:
            roda_gesto(uc, v, rpm, t, rnd); t += dt
        return uc.mem_read(M.RAM_EST + 4, 1)[0], [u32(uc.mem_read(M.RAM_TAB + 4 * i, 4), 0) for i in range(nm)]
    casos = [(3, 0, False, 0), (4, 0, False, 1), (5, 0, False, 2), (6, 0, False, 3), (2, 0, False, 3), (7, 0, False, 3),
             (1, 0, False, 3), (3, 800, False, 3), (5, 2500, False, 3), (2, 0, True, 3)]
    ok = 0
    for p, rpm, seg, esp in casos:
        pos, tabr = cenario(p, rpm, seg)
        if pos == esp and tabr == tab[esp]: ok += 1
        else: falhas += 1; print("FALHA cenario", p, rpm, seg, pos, esp)
    print(f"[4a] pedal (reserva): {ok}/{len(casos)} ok (3/4/5/6 pisadas = P1/P2/P3/P4; 1, 2 e 7 ignoradas; motor ligado ignora; segurar cancela)")

    def cenario_modo(passos, pos_ini=None):
        """passos = lista de (n_trocas, intervalo_s, velocidade, rpm); entre um e outro 3 s parado. Chamada a cada 10 ms."""
        uc = novo(out); t = 987654321; dt = M.STM_HZ // 100; modo = 0
        uc.mem_write(M.RAM_TAB, bytes(M.RAM_FIM - M.RAM_TAB))
        def anda(n, vel, rpm, pedal=0):
            nonlocal t
            for _ in range(n): roda_gesto(uc, pedal, rpm, t, rnd, modo, vel); t += dt
        anda(100, 0, 800)
        for passo in passos:
            if passo[0] == "kick":                                  # pisada rapida parado: a DME poe o modo 3 e volta
                for _ in range(passo[1]):
                    base = modo; modo = M.MODO_AUTO; anda(20, 0, 3000, 4096); anda(10, 0, 3000, 0)
                    modo = base; anda(50, 0, 800, 0)
                anda(300, 0, 800); continue
            trocas, intervalo, vel, rpm = passo[:4]; pedal = passo[4] if len(passo) > 4 else 0
            for _ in range(trocas):
                modo ^= 1                                            # COMFORT <-> SPORT
                anda(max(1, int(intervalo * 100)), vel, rpm, pedal)
            anda(300, vel, rpm)
        return uc.mem_read(M.RAM_EST + 4, 1)[0], [u32(uc.mem_read(M.RAM_TAB + 4 * i, 4), 0) for i in range(nm)]
    casos_m = [([(3, .4, 0, 800)], 0), ([(4, .4, 0, 800)], 1), ([(5, .4, 0, 0)], 2), ([(6, .4, 0, 800)], 3),
               ([(1, .4, 0, 800)], 3), ([(2, .4, 0, 800)], 3), ([(7, .4, 0, 800)], 3),
               ([(3, .4, 25, 2000)], 3),                                  # carro andando: ignora
               ([(6, .01, 0, 800)], 3),                                   # trocas a cada 10 ms (ruido): ignora
               ([(3, .4, 0, 800), (6, .4, 0, 800)], 3),                   # P1 e depois volta para a fabrica
               ([(3, .4, 0, 800), (1, .4, 0, 800), (2, .4, 0, 800)], 0),  # uso normal depois nao muda a posicao
               ([(5, .4, 0, 800), (4, 1.5, 0, 800)], 1),                  # P3 e depois P2 com toques lentos (1,5 s)
               ([(4, .4, 0, 2500, 3000)], 3),                             # acelerando (pedal 73 %): ignora
               ([("kick", 5)], 3),                                        # 5 pisadas rapidas parado (modo 3 automatico): ignora
               ([(3, .4, 0, 800), ("kick", 4)], 0)]                       # P1 e depois pisadas: continua P1
    okm = 0
    for passos, esp in casos_m:
        pos, tabr = cenario_modo(passos)
        if pos == esp and tabr == tab[esp]: okm += 1
        else: falhas += 1; print("FALHA cenario modo", passos, pos, esp)
    print(f"[4b] botao de modo: {okm}/{len(casos_m)} ok (3/4/5/6 trocas = P1/P2/P3/P4; 1, 2 e 7 ignoradas; carro andando ignora; "
          f"ruido rapido ignora; acelerando ignora; SPORT automatico (modo 3) ignora; uso normal depois nao muda)")

    # ------------------------------------------------------------ 5) copias, tabelas e bytes alterados
    ok = n = 0
    slots = {}
    for p in range(3):
        for k in ordem:
            b, hi = mapas[k]; a = tab[p][mi[k]] - 0x80000000; n += 1
            slots[(p, k)] = a
            if out[a:a + hi - b] == ori[b:hi] and a % 4 == b % 4: ok += 1
            else: falhas += 1; print("FALHA copia", p, k)
    ganchos = {s["pc"] - 0x80000000 for s in sitios} | {M.GANCHO_INI[0] - 0x80000000, M.GANCHO_EST[0] - 0x80000000}
    fora = [i for i in range(len(ori)) if ori[i] != out[i] and not (M.AREA_INI <= i < M.AREA_FIM) and not any(g <= i < g + 4 for g in ganchos)]
    nganchos = sum(1 for g in ganchos if ori[g:g + 4] != out[g:g + 4])
    if fora: falhas += 1; print("FALHA bytes fora da area/ganchos:", [hex(x) for x in fora[:10]])
    print(f"[5] copias: {ok}/{n} iguais a fabrica (mesmo alinhamento); bytes fora da area livre: {len(fora)}; ganchos gravados: {nganchos}/{len(ganchos)}")

    # ------------------------------------------------------------ 6) leitura real a partir de cada ponto
    def segue(img, s, ptr, ini, ram):
        uc = novo(img); csa(uc)
        uc.mem_map(0xC0000000, 0x10000); uc.mem_map(0xA0000000, 0x400000); uc.mem_write(0xA0000000, bytes(img))
        uc.mem_write(0xD0000000, ram)
        uc.mem_write(M.RAM_TAB + 4 * mi[s["mapa"]], struct.pack("<I", ptr))
        for k, v in ini.items(): uc.reg_write(R[k], v)
        lidos = []
        def rd(uc_, acc, addr, size, val, ud):
            if 0x80180000 <= addr < 0x80400000 or 0xA0180000 <= addr < 0xA0400000:
                v = int.from_bytes(uc_.mem_read(addr, size), "little"); lidos.append((addr & 0x0FFFFFFF, size, v))
        n_ins = [0]
        def cod(uc_, addr, size, ud):     # conta so instrucoes do firmware (fora dos stubs): mesmo trecho nos dois casos
            if not (0x80000000 <= addr < 0x80400000): uc_.emu_stop(); return
            if not (0x80000000 + M.AREA_INI <= addr < 0x80000000 + M.SLOTS):
                n_ins[0] += 1
                if n_ins[0] > 150: uc_.emu_stop()
        uc.hook_add(UC_HOOK_MEM_READ, rd); uc.hook_add(UC_HOOK_CODE, cod)
        try: uc.emu_start(s["pc"], 0, count=20000)
        except UcError: pass
        return lidos, [uc.reg_read(R[f"d{i}"]) for i in range(16)]
    ok = n = 0; com_leitura = 0
    for s in sitios:
        b, hi = mapas[s["mapa"]]; sl = slots[(0, s["mapa"])]
        ini = regs_aleatorios(rnd); ini[s["rS"]] = (s["hi"] << 16) & 0xFFFFFFFF
        for i in range(16): ini[f"d{i}"] = rnd.randrange(0, 8)   # indices pequenos: o teste comeca NO ponto e pula as checagens de limite feitas antes dele
        ini[s["rS"]] = (s["hi"] << 16) & 0xFFFFFFFF
        ram = bytes(0x20000)
        l0, d0 = segue(out, s, 0, ini, ram)
        l1, d1 = segue(out, s, tab[0][mi[s["mapa"]]], ini, ram)
        def rel(l, ini_, fim_): return [(a - ini_, sz, v) for a, sz, v in l if ini_ <= a < fim_]
        r0, r1 = rel(l0, b, hi), rel(l1, sl, sl + hi - b)
        leu_orig_com_copia = rel(l1, b, hi)
        n += 1
        if r0: com_leitura += 1
        # endereco da copia guardado em registrador de dados (aritmetica de ponteiro) = mesmo deslocamento no original
        nv = lambda v: (v & 0xF0000000) | ((v & 0x0FFFFFFF) - sl + b) if (v >> 28) in (0x8, 0xA) and sl <= (v & 0x0FFFFFFF) < sl + hi - b + 0x40 else v
        dif = [i for i in range(16) if d0[i] != nv(d1[i])]
        if r0 == r1 and not dif and not leu_orig_com_copia: ok += 1
        else:
            falhas += 1
            if falhas < 20: print("FALHA leitura real", hex(s["pc"]), len(r0), len(r1), [(i, hex(d0[i]), hex(d1[i])) for i in dif], len(leu_orig_com_copia), hex(b), hex(sl))
    print(f"[6] leitura real: {ok}/{n} pontos com o mesmo resultado na fabrica e na copia P1 ({com_leitura} deles leram o mapa "
          f"dentro de 150 instrucoes do firmware); com a copia nenhum byte do mapa original foi lido")
    print("TUDO OK" if falhas == 0 else f"FALHAS: {falhas}")
    return falhas



if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("ori"); ap.add_argument("saida")
    ap.add_argument("--sitios", default=os.path.join(os.path.dirname(os.path.abspath(__file__)), "f30_sitios.json"))
    a = ap.parse_args()
    sys.exit(1 if main(a.ori, a.saida, a.sitios) else 0)
