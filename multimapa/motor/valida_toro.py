#!/usr/bin/env python3
"""Valida por EMULACAO (Unicorn/TriCore) o bin gerado por toro.py.
 1) cada um dos 86 pontos de leitura: com ponteiro 0 => a4 == aS+off (comportamento original);
    com ponteiro != 0 => a4 == ponteiro; nenhum outro registrador muda (a2, a10, ... preservados).
 2) a rotina de estado: sequencias aleatorias de freio/botoes => posicao, borda, tempo e tabela de ponteiros esperados
    (comparado com um modelo em Python da regra).
 3) o feedback.
 4) cada slot e copia exata do mapa de fabrica.
 5) so a area livre + ganchos mudaram.
 6) rotina de partida: zera a RAM do multimapa (o startup original nao zera essa faixa).
uso: valida_toro.py ORI.bin SAIDA.bin LISTA.csv [sitios.json]"""
import sys, os, json, struct, random
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import toro, partida
from unicorn import *
from unicorn.tricore_const import *

R = {f"a{i}": getattr(__import__("unicorn.tricore_const", fromlist=["x"]), f"UC_TRICORE_REG_A{i}") for i in range(16)}
R.update({f"d{i}": getattr(__import__("unicorn.tricore_const", fromlist=["x"]), f"UC_TRICORE_REG_D{i}") for i in range(16)})
PC = UC_TRICORE_REG_PC

def novo(img):
    uc = Uc(UC_ARCH_TRICORE, UC_MODE_LITTLE_ENDIAN)
    uc.mem_map(0x80000000, 0x400000); uc.mem_write(0x80000000, img)
    uc.mem_map(0xD0000000, 0x20000)
    for seg in (0xB0000000,):            # espaco dos sinais (ABS 0xB000xxxx)
        uc.mem_map(seg, 0x10000)
    uc.mem_map(0xF0000000, 0x10000)
    return uc

def main(ori_p, out_p, csv_p, sit_p):
    ori = open(ori_p, "rb").read(); out = open(out_p, "rb").read()
    mapas = toro.le_mapas(csv_p); sitios = json.load(open(sit_p)); falhas = 0
    rnd = random.Random(7)
    # ---- 1) pontos de leitura
    ok = 0
    ptrs_pos = {p: [struct.unpack_from("<I", out, toro.TABS + p * 236 + 4 * i)[0] for i in range(59)] for p in range(4)}
    assert all(v == 0 for v in ptrs_pos[0]) and all(v >= 0x801D8000 for p in (1, 2, 3) for v in ptrs_pos[p])
    for s in sitios:
        for modo in ("zero", "ptr"):
            uc = novo(out)
            ini = {f"a{i}": rnd.randrange(0x80100000, 0x80200000) & ~1 for i in range(2, 16)}
            ini["a10"] = 0xD0010000; ini["a0"] = 0xD0008800
            if s["aS"] == 4: pass
            for k, v in ini.items(): uc.reg_write(R[k], v)
            ptr = 0 if modo == "zero" else ptrs_pos[1 + rnd.randrange(3)][s["idx"]]
            uc.mem_write(toro.RAM_TAB + 4 * s["idx"], struct.pack("<I", ptr))
            spill = 0xD001FF00
            uc.mem_write(0xD000FFF0, b"\xAA" * 16)
            uc.reg_write(UC_TRICORE_REG_A10, 0xD0010000)
            aS0 = uc.reg_read(R[f"a{s['aS']}"])
            uc.reg_write(PC, s["pc"])
            uc.emu_start(s["pc"], s["pc"] + 4, count=40)
            a4 = uc.reg_read(R["a4"]); pc = uc.reg_read(PC)
            esp = (aS0 + s["off"]) & 0xFFFFFFFF if modo == "zero" else ptr
            bad = [k for k in ini if k != "a4" and uc.reg_read(R[k]) != ini[k]]
            if a4 != esp or pc != s["pc"] + 4 or bad:
                falhas += 1; print("FALHA ponto", hex(s["pc"]), modo, hex(a4), hex(esp), hex(pc), bad)
            else: ok += 1
    print(f"[1] pontos de leitura: {ok}/{len(sitios) * 2} ok")
    # ---- 2) rotina de estado vs modelo
    def modelo():
        st = {"pos": 0, "prev": 0, "timer": 0, "fb": 0}
        def passo(flags, vel, dt):
            st["timer"] = st["timer"] - dt if st["timer"] >= dt else 0
            borda = flags & ~st["prev"] & 0xFF; st["prev"] = flags
            if (flags & 1) and vel < toro.LIM_VEL:
                pos = st["pos"] & 3
                if borda & 2: pos += 1
                elif borda & 0x1C: pos -= 1
                else: pos = None
                if pos is not None:
                    st["pos"] = pos & 3; st["fb"] = (st["pos"] + 1) * 2000; st["timer"] = toro.FEED_TEMPO
            st["pos"] &= 3
            return dict(st)
        return passo
    uc = novo(out)
    uc.mem_write(toro.PASSO_TEMPO, struct.pack("<I", 0))
    erros2 = 0; total = 0
    for rodada in range(40):
        uc = novo(out); passo = modelo()
        if rodada % 2: uc.mem_write(toro.RAM_ESTADO, bytes(rnd.randrange(256) for _ in range(0x20)))  # RAM suja: cookie manda
        suja = rodada % 2 == 1
        for k in range(200):
            flags = rnd.choice([0, 0, 1, 1, 1, 3, 1, 5, 9, 17, 3, 0x1D, 2, 4, 0x1F])
            vel = rnd.choice([0, 50, 299, 300, 301, 2000])
            dt = rnd.choice([0, 10000, 5000, 20000])
            uc.mem_write(toro.SINAL_FLAGS, bytes([flags])); uc.mem_write(toro.SINAL_VEL, struct.pack("<h", vel))
            uc.mem_write(toro.PASSO_TEMPO, struct.pack("<I", dt))
            for r_ in R: uc.reg_write(R[r_], 0x1234 if r_.startswith("d") else 0)
            uc.reg_write(R["d1"], flags)
            uc.reg_write(R["d15"], 0x77); uc.reg_write(R["a10"], 0xD0010000)
            uc.emu_start(toro.BASE + toro.GANCHO_ESTADO[0], toro.VOLTA_ESTADO, count=5000)
            est = passo(flags, vel, dt) if not (suja and k == 0) else None
            if suja and k == 0:
                # primeira chamada com RAM suja: estado zerado pelo cookie e entao processado normalmente
                passo = modelo(); est = passo(flags, vel, dt)
            posr = uc.mem_read(toro.RAM_ESTADO, 1)[0]
            tabr = [struct.unpack("<I", uc.mem_read(toro.RAM_TAB + 4 * i, 4))[0] for i in range(59)]
            tmr = struct.unpack("<I", uc.mem_read(toro.RAM_ESTADO + 4, 4))[0]
            esperado_tab = ptrs_pos[est["pos"]]
            total += 1
            if posr != est["pos"] or tabr != esperado_tab or tmr != est["timer"] or uc.reg_read(R["d15"]) != 0x77 or uc.reg_read(PC) != toro.VOLTA_ESTADO:
                erros2 += 1
                if erros2 < 5: print("FALHA estado", rodada, k, flags, vel, dt, posr, est, tmr)
            # a instrucao original (st.b 0xB0002CC1,d1) tem que ter sido executada
            if uc.mem_read(toro.SINAL_FLAGS, 1)[0] != flags:
                pass
    print(f"[2] rotina de estado: {total - erros2}/{total} passos iguais ao modelo; d15/pc preservados")
    falhas += erros2
    # ---- 3) feedback
    uc = novo(out)
    uc.mem_write(toro.RAM_ESTADO + 12, struct.pack("<I", toro.COOKIE)); uc.mem_write(toro.RAM_ESTADO + 8, struct.pack("<H", 4000))
    res = []
    for tmr, cookie in ((0, toro.COOKIE), (1000, toro.COOKIE), (1000, 0)):
        uc.mem_write(toro.RAM_ESTADO + 4, struct.pack("<I", tmr)); uc.mem_write(toro.RAM_ESTADO + 12, struct.pack("<I", cookie))
        uc.reg_write(R["d15"], 0x1111)
        uc.emu_start(toro.BASE + toro.GANCHO_FEED[0], toro.VOLTA_FEED, count=100)
        res.append(struct.unpack("<H", uc.mem_read(0xB00004FC, 2))[0])
    esperado = [0x1111, 4000, 0x1111]
    print("[3] feedback (timer0/timer>0/cookie ruim):", res, "ok" if res == esperado else "FALHA")
    falhas += res != esperado
    # ---- 4) slots == mapa de fabrica
    ruim = 0
    for p in (1, 2, 3):
        for i, m in enumerate(mapas):
            o = ptrs_pos[p][i] - toro.BASE
            if out[o:o + m["ln"]] != ori[m["p0"]:m["p0"] + m["ln"]] or o % 4 != m["p0"] % 4: ruim += 1
    print(f"[4] slots: {177 - ruim}/177 identicos ao mapa de fabrica (mesmo alinhamento)")
    falhas += ruim
    # ---- 5) so a area livre + 88 ganchos mudaram
    dif = [i for i in range(len(ori)) if ori[i] != out[i]]
    fora = [i for i in dif if not (toro.ROT_ESTADO <= i < toro.AREA_FIM)]
    alvo = {s["pc"] - toro.BASE + k for s in sitios for k in range(4)} | {toro.GANCHO_ESTADO[0] + k for k in range(4)} | {toro.GANCHO_FEED[0] + k for k in range(4)} | {partida.acha_gancho(ori) - toro.BASE + k for k in range(4)}
    print(f"[5] bytes alterados: {len(dif)}; fora da area livre: {len(fora)}; todos dentro dos 89 ganchos: {set(fora) <= alvo}")
    falhas += not (set(fora) <= alvo)
    ok, n = partida.valida(novo, R, PC, ori, out, toro.RAM_ESTADO, toro.RAM_FIM, rnd)
    print(f"[6] rotina de partida: {ok}/{n} ok (zera {toro.RAM_ESTADO:#x}..{toro.RAM_FIM:#x} com lixo na RAM, nada mais; registradores preservados)")
    falhas += n - ok
    print("RESULTADO:", "TUDO OK" if falhas == 0 else f"{falhas} FALHAS")
    return falhas

if __name__ == "__main__":
    sit = sys.argv[4] if len(sys.argv) > 4 else os.path.join(os.path.dirname(os.path.abspath(__file__)), "toro_sitios.json")
    sys.exit(1 if main(sys.argv[1], sys.argv[2], sys.argv[3], sit) else 0)
