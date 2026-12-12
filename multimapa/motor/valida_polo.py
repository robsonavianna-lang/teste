#!/usr/bin/env python3
"""Valida por EMULACAO (Unicorn/TriCore) o bin gerado por polo.py.
 1) cada ponto de leitura trocado: ponteiro 0 => aD == literal original; ponteiro != 0 => aD == ponteiro; mais nada muda
 2) rotina de estado (ponto 0x8010D218): sequencias aleatorias de gatilho/trava vs modelo em Python (RAM limpa, suja, persistente),
    ponteiro entregue em a15, tabela de ponteiros na RAM, registradores preservados
 3) feedback (valor do conta-giros) vs modelo
 P) rotina de partida: zera a RAM do multimapa (o startup original nao zera essa faixa)
 4) copias == dados de fabrica (mesmo alinhamento); tabelas de ponteiros; bytes alterados so na area livre + ganchos
 5) lookup REAL (funcao de interpolacao 2-D do ORI, 0x8013A5A0, pelo caminho do ponto 0x8010D218): resultado igual em todas as posicoes
    (e diferente quando editamos a copia = prova de que a copia e realmente lida)
 6) [opcional, --ref REF.bin] teste cruzado: a rotina de estado da referencia de terceiros e a nossa chegam a mesma posicao
    com as mesmas entradas
uso: valida_polo.py ORI.bin SAIDA.bin LISTA.csv [--ref REF.bin] [--sitios polo_sitios.json]"""
import sys, os, json, struct, random, argparse
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import polo, partida
from unicorn import *
import unicorn.tricore_const as C

R = {f"a{i}": getattr(C, f"UC_TRICORE_REG_A{i}") for i in range(16)}
R.update({f"d{i}": getattr(C, f"UC_TRICORE_REG_D{i}") for i in range(16)})
PC = C.UC_TRICORE_REG_PC
CSA0, NCSA = 0xD0012000, 40
link = lambda a: ((a >> 28) << 16) | ((a >> 6) & 0xFFFF)


def novo(img):
    uc = Uc(UC_ARCH_TRICORE, UC_MODE_LITTLE_ENDIAN)
    uc.mem_map(0x80000000, 0x280000); uc.mem_write(0x80000000, img)
    uc.mem_map(0xD0000000, 0x20000)
    return uc


def csa(uc):
    for i in range(NCSA):
        uc.mem_write(CSA0 + 64 * i, struct.pack("<I", link(CSA0 + 64 * (i + 1)) if i < NCSA - 1 else 0))
    uc.reg_write(C.UC_TRICORE_REG_PCXI, 0)
    uc.reg_write(C.UC_TRICORE_REG_FCX, link(CSA0)); uc.reg_write(C.UC_TRICORE_REG_LCX, link(CSA0 + 64 * (NCSA - 1)))


def main(ori_p, out_p, csv_p, sit_p, ref_p):
    ori = open(ori_p, "rb").read(); out = open(out_p, "rb").read()
    campos, mapas = polo.le_lista(csv_p); grupos, sitios = polo.le_sitios(ori, sit_p)
    polo.GRUPOS_G = grupos
    ng = len(grupos); falhas = 0; rnd = random.Random(11)
    tab = {p: [struct.unpack_from("<I", out, polo.TABS + p * ng * 4 + 4 * g)[0] for g in range(ng)] for p in range(4)}
    assert all(v == 0 for v in tab[3]) and all(v >= 0x801E6000 for p in range(3) for v in tab[p])
    A9 = polo.BASE + 0x1E2650
    est = next(s for s in sitios if s["pc"] == polo.SITIO_ESTADO)
    inicial = struct.unpack("<I", ori[0x1E2650 + 0xAE8:0x1E2650 + 0xAE8 + 4])[0]
    # ---------------------------------------------------------------- 1) pontos de leitura
    ok = 0; n = 0
    for s in sitios:
        if not s["troca"] or s["pc"] == polo.SITIO_ESTADO: continue
        for modo in ("zero", "ptr"):
            uc = novo(out); n += 1
            ini = {f"a{i}": rnd.randrange(0x80100000, 0x80200000) & ~1 for i in range(2, 16)}
            ini.update({f"d{i}": rnd.randrange(1 << 32) for i in range(16)})
            ini["a10"] = 0xD0010000; ini["a9"] = A9; ini["a0"] = 0xD000B5F0
            for k, v in ini.items(): uc.reg_write(R[k], v)
            ptr = 0 if modo == "zero" else tab[rnd.randrange(3)][s["g"]]
            uc.mem_write(polo.RAM_TAB + 4 * s["g"], struct.pack("<I", ptr))
            uc.mem_write(0xD000FFE0, b"\xAA" * 32)
            uc.emu_start(s["pc"], s["pc"] + 4, count=60)
            lit = struct.unpack_from("<I", out, 0x1E2650 + s["off1"])[0]
            esp = lit if modo == "zero" else ptr
            aD = f"a{s['aD']}"
            ruim = [k for k in ini if k != aD and uc.reg_read(R[k]) != ini[k]]
            if uc.reg_read(R[aD]) != esp or uc.reg_read(PC) != s["pc"] + 4 or ruim:
                falhas += 1; print("FALHA ponto", hex(s["pc"]), modo, hex(uc.reg_read(R[aD])), hex(esp), ruim)
            else: ok += 1
    print(f"[1] pontos de leitura: {ok}/{n} ok (registradores e pilha preservados)")
    # ---------------------------------------------------------------- 2) rotina de estado vs modelo
    def modelo(pos_ini):
        st = {"pos": pos_ini, "prev": 0, "flag": 0, "ok": False}
        def passo(B, gate, limpo):
            if limpo or not st["ok"]: st.update(pos=pos_ini, prev=0, flag=0, ok=True)
            cat = (B >> 6) & 3; cat = 0 if cat == 3 else cat
            prev, st["prev"] = st["prev"], cat
            if cat != prev and cat != 0 and (gate & 8):
                st["pos"] = (st["pos"] + (3 if cat == 1 else 1)) & 3; st["flag"] = 1
            return dict(st)
        return passo
    erros = total = 0
    pos_ini = polo_pos_inicial(out)
    for rodada in range(60):
        uc = novo(out); passo = modelo(pos_ini)
        modo_ram = rodada % 3                  # 0 = RAM zerada, 1 = RAM suja, 2 = RAM com estado valido preexistente
        if modo_ram == 1: uc.mem_write(polo.RAM_ESTADO, bytes(rnd.randrange(256) for _ in range(0x20)))
        if modo_ram == 2:
            uc.mem_write(polo.RAM_ESTADO, bytes([rnd.randrange(4), rnd.randrange(3), 0, 0]) + struct.pack("<I", polo.COOKIE))
            e0 = uc.mem_read(polo.RAM_ESTADO, 4); st0 = {"pos": e0[0], "prev": e0[1], "flag": e0[2], "ok": True}
            def passo(B, gate, limpo, st=st0):
                cat = (B >> 6) & 3; cat = 0 if cat == 3 else cat
                prev, st["prev"] = st["prev"], cat
                if cat != prev and cat != 0 and (gate & 8):
                    st["pos"] = (st["pos"] + (3 if cat == 1 else 1)) & 3; st["flag"] = 1
                return dict(st)
        for k in range(150):
            B = rnd.choice([0, 0x40, 0x80, 0xC0, 0x41, 0x7F, 0x81, 0xBF, 0x3F, 0xFF, rnd.randrange(256)])
            gate = rnd.choice([0, 8, 0xFF, 0xF7, 0x08, rnd.randrange(256)])
            uc.mem_write(polo.SINAL_GATILHO, bytes([B])); uc.mem_write(polo.SINAL_TRAVA, bytes([gate]))
            ini = {f"a{i}": rnd.randrange(0x80100000, 0x80200000) & ~1 for i in range(2, 16)}
            ini.update({f"d{i}": rnd.randrange(1 << 32) for i in range(16)}); ini["a10"] = 0xD0010000; ini["a9"] = A9
            for kk, v in ini.items(): uc.reg_write(R[kk], v)
            uc.emu_start(polo.SITIO_ESTADO, polo.SITIO_ESTADO + 4, count=2000)
            e = passo(B, gate, False); total += 1
            m = uc.mem_read(polo.RAM_ESTADO, 3)
            tabr = [struct.unpack("<I", uc.mem_read(polo.RAM_TAB + 4 * g, 4))[0] for g in range(ng)]
            a15 = uc.reg_read(R["a15"]); esp15 = tab[e["pos"]][est["g"]] or inicial
            ruim = [kk for kk in ini if kk != "a15" and uc.reg_read(R[kk]) != ini[kk]]
            if m[0] != e["pos"] or m[2] != e["flag"] or tabr != tab[e["pos"]] or a15 != esp15 or ruim or uc.reg_read(PC) != polo.SITIO_ESTADO + 4:
                erros += 1
                if erros < 6: print("FALHA estado", rodada, k, hex(B), hex(gate), list(m), e, hex(a15), hex(esp15), ruim)
    print(f"[2] rotina de estado: {total - erros}/{total} passos iguais ao modelo (RAM limpa/suja/persistente); a15, tabela e registradores ok")
    falhas += erros
    # ---------------------------------------------------------------- 3) feedback
    erros = total = 0
    for rodada in range(400):
        uc = novo(out)
        cook = rnd.choice([polo.COOKIE, polo.COOKIE, polo.COOKIE ^ 1])
        pos, flag = rnd.randrange(4), rnd.randrange(2)
        gate = rnd.choice([0, 8, 0x18, 0xF7, 0xFF, rnd.randrange(256)])
        orig_h = rnd.randrange(0x10000)
        uc.mem_write(polo.RAM_ESTADO, bytes([pos, 0, flag, 0]) + struct.pack("<I", cook))
        uc.mem_write(polo.SINAL_TRAVA, bytes([gate]))
        uc.mem_write(0xD000B5F0 - 0x2D36, struct.pack("<H", orig_h))
        ini = {f"a{i}": rnd.randrange(0x80100000, 0x80200000) & ~1 for i in range(2, 15)}
        ini.update({f"d{i}": rnd.randrange(1 << 32) for i in range(15)}); ini["a10"] = 0xD0010000; ini["a0"] = 0xD000B5F0
        for kk, v in ini.items(): uc.reg_write(R[kk], v)
        uc.emu_start(polo.BASE + 0x111340, polo.BASE + 0x11134C, count=500)   # ate depois do st.h original
        # esperado: valor original (ld.h com sinal) ou (pos+1)*2000
        orig_se = orig_h - 0x10000 if orig_h >= 0x8000 else orig_h
        mostra = cook == polo.COOKIE and (gate & 8) and flag
        esp = ((pos + 1) * 2000) & 0xFFFF if mostra else orig_h
        esp_flag = 0 if (cook == polo.COOKIE and not (gate & 8)) else flag
        got = struct.unpack("<H", uc.mem_read(polo.SAIDA_AGULHA, 2))[0]
        ruim = [kk for kk in ini if kk not in ("a15", "d15") and uc.reg_read(R[kk]) != ini[kk]]
        total += 1
        if got != esp or uc.mem_read(polo.RAM_ESTADO + 2, 1)[0] != esp_flag or ruim:
            erros += 1
            if erros < 6: print("FALHA feedback", pos, flag, hex(gate), hex(got), hex(esp), ruim)
    print(f"[3] feedback: {total - erros}/{total} casos ok")
    falhas += erros
    ok, n = partida.valida(novo, R, PC, ori, out, polo.RAM_ESTADO, polo.RAM_FIM, rnd)
    print(f"[P] rotina de partida: {ok}/{n} ok (zera {polo.RAM_ESTADO:#x}..{polo.RAM_FIM:#x} com lixo na RAM, nada mais; registradores preservados)")
    falhas += n - ok
    # ---------------------------------------------------------------- 4) copias, alinhamento, bytes alterados
    ruim = 0; conta = 0
    for p in range(3):
        for g, gr in enumerate(grupos):
            o = tab[p][g] - polo.BASE; conta += 1
            if out[o:o + gr["Seff"]] != ori[gr["L"]:gr["L"] + gr["Seff"]] or o % 4 != gr["L"] % 4: ruim += 1
    print(f"[4] copias: {conta - ruim}/{conta} identicas ao dado de fabrica (mesmo alinhamento)")
    falhas += ruim
    dif = [i for i in range(len(ori)) if ori[i] != out[i]]
    alvo = {s["pc"] - polo.BASE + k for s in sitios if s["troca"] for k in range(4)} | {polo.GANCHO_FEED[0] + k for k in range(4)} \
        | {partida.acha_gancho(ori) - polo.BASE + k for k in range(4)}
    fora = [i for i in dif if not (polo.AREA_INI <= i < polo.AREA_FIM)]
    ok5 = set(fora) <= alvo
    print(f"    bytes alterados: {len(dif)}; fora da area livre: {len(fora)}; todos dentro dos {len(alvo) // 4} ganchos: {ok5}")
    falhas += not ok5
    # nenhum gancho substitui algo que nao seja a instrucao esperada: `ld.a` (pontos) / lea (feedback)
    for s in sitios:
        if s["troca"]:
            assert ori[s["pc"] - polo.BASE:s["pc"] - polo.BASE + 4] != out[s["pc"] - polo.BASE:s["pc"] - polo.BASE + 4]
        else:
            assert ori[s["pc"] - polo.BASE:s["pc"] - polo.BASE + 4] == out[s["pc"] - polo.BASE:s["pc"] - polo.BASE + 4]
    # ---------------------------------------------------------------- 5) lookup real
    ok5 = ruim5 = 0
    tramp = 0x8027F000
    def roda(img, pos, d2, h, edit=None):
        uc = novo(img); csa(uc)
        if edit is not None: uc.mem_write(*edit)
        uc.mem_write(polo.RAM_ESTADO, bytes([pos, 0, 0, 0]) + struct.pack("<I", polo.COOKIE))
        uc.mem_write(0xD0000ED4, struct.pack("<H", h))
        code, _ = polo.tcasm.assemble([f"call {polo.SITIO_ESTADO:#x}"], tramp)
        uc.mem_write(tramp, code + b"\x00" * 8)
        for kk in R: uc.reg_write(R[kk], 0)
        uc.reg_write(R["a10"], 0xD0011000); uc.reg_write(R["a0"], 0xD000B5F0); uc.reg_write(R["a9"], A9)
        uc.reg_write(R["d2"], d2); uc.reg_write(R["a4"], 0xD0010100); uc.reg_write(R["a5"], 0xD0010200); uc.reg_write(R["a6"], 0xD0010300)
        uc.emu_start(tramp, tramp + 4, count=30000)
        return uc.reg_read(R["d2"]), uc.reg_read(PC)
    ent = [(rnd.randrange(1 << 16), rnd.randrange(0, 1 << 16)) for _ in range(40)]
    ref_vals = [roda(ori, 3, d2, h) for d2, h in ent]
    assert all(pc == tramp + 4 for _, pc in ref_vals), "o lookup original nao retornou (falta modelar algo na emulacao?)"
    for pos in range(4):
        for (d2, h), (r0, _) in zip(ent, ref_vals):
            r1, pc = roda(out, pos, d2, h)
            if r1 == r0 and pc == tramp + 4: ok5 += 1
            else:
                ruim5 += 1
                if ruim5 < 5: print("DIF lookup", pos, hex(d2), hex(h), hex(r0), hex(r1), hex(pc))
    # prova de que a copia e a que e lida: edita 1 byte do dado dentro da copia da posicao 1 e confere se algum resultado muda
    g = est["g"]; cp = tab[0][g] - polo.BASE
    mudou = 0
    for d2, h in ent[:20]:
        a, _ = roda(out, 0, d2, h)
        b, _ = roda(out, 0, d2, h, edit=(polo.BASE + cp + 4, bytes([0x11]) * (grupos[g]["Seff"] - 4)))   # miolo da copia trocado
        mudou += a != b
    print(f"[5] lookup real (2-D, caminho do ponto 0x{polo.SITIO_ESTADO:X}): {ok5}/{ok5 + ruim5} iguais ao ORI nas 4 posicoes; "
          f"copia editada muda o resultado em {mudou}/20 casos")
    falhas += ruim5 + (mudou == 0)
    # ---------------------------------------------------------------- 6) teste cruzado com a rotina de estado da referencia
    if ref_p:
        ref = open(ref_p, "rb").read()
        ERRO = 0; passos = 0; trocas = 0; mostradas = 0; ult = [3]
        for rodada in range(30):
            ur = novo(ref); um = novo(out)
            # nossa rotina comeca na posicao inicial (4 -> indice 3); a da referencia le a posicao inicial da propria config (0x0D = 3)
            for k in range(200):
                B = rnd.choice([0, 0x40, 0x80, 0xC0, 0x41, 0x7F, 0x81, 0xBF, 0x3F, 0xFF, rnd.randrange(256)])
                gate = rnd.choice([0, 8, 0xFF, 0xF7, rnd.randrange(256)])
                for u in (ur, um):
                    u.mem_write(polo.SINAL_GATILHO, bytes([B])); u.mem_write(polo.SINAL_TRAVA, bytes([gate]))
                for kk in R: ur.reg_write(R[kk], 0); um.reg_write(R[kk], 0)
                ur.reg_write(R["a10"], 0xD0010000); um.reg_write(R["a10"], 0xD0010000); um.reg_write(R["a9"], A9)
                ur.emu_start(polo.SITIO_ESTADO, 0x8010D21C, count=20000)
                um.emu_start(polo.SITIO_ESTADO, polo.SITIO_ESTADO + 4, count=20000)
                pr = ur.mem_read(0xD001D750, 1)[0]; pm = um.mem_read(polo.RAM_ESTADO, 1)[0]
                fr = ur.mem_read(0xD001D750 + 0x14, 1)[0]; fm = um.mem_read(polo.RAM_ESTADO + 2, 1)[0]
                passos += 1
                trocas += pr != ult[0]; ult[0] = pr
                # feedback: mesma entrada nas duas, compara o valor que sai no sinal do conta-giros
                h = rnd.randrange(0x10000)
                for u in (ur, um):
                    u.mem_write(0xD000B5F0 - 0x2D36, struct.pack("<H", h))
                    for kk in R: u.reg_write(R[kk], 0)
                    u.reg_write(R["a0"], 0xD000B5F0); u.reg_write(R["a10"], 0xD0010000)
                ur.emu_start(0x801E7000, 0x801E7098, count=2000)
                um.emu_start(polo.BASE + 0x111340, polo.BASE + 0x11134C, count=2000)
                vr = struct.unpack("<H", ur.mem_read(polo.SAIDA_AGULHA, 2))[0]; vm = struct.unpack("<H", um.mem_read(polo.SAIDA_AGULHA, 2))[0]
                if vr != vm: ERRO += 1; print("DIVERGE feedback", hex(B), hex(gate), hex(vr), hex(vm))
                if vr != h: mostradas += 1
                fr2 = ur.mem_read(0xD001D750 + 0x14, 1)[0]; fm2 = um.mem_read(polo.RAM_ESTADO + 2, 1)[0]
                if fr2 != fm2: ERRO += 1; print("DIVERGE flag apos feedback", fr2, fm2)
                if pr != pm or fr != fm:
                    ERRO += 1
                    if ERRO < 6: print("DIVERGE da referencia:", rodada, k, hex(B), hex(gate), "ref pos", pr, "flag", fr, "nossa", pm, fm)
        print(f"[6] teste cruzado com a referencia: {passos} passos (posicao, aviso e valor do conta-giros iguais; "
              f"{trocas} trocas de posicao e {mostradas} avisos exibidos no total) -> {ERRO} divergencias")
        falhas += ERRO
    print("RESULTADO:", "TUDO OK" if falhas == 0 else f"{falhas} FALHAS")
    return falhas


def polo_pos_inicial(out):
    # a posicao inicial gravada: le o `mov d0,#N` da rotina de estado (instrucao logo depois do jeq do cookie)
    cod = out[polo.ROT_ESTADO:polo.ROT_ESTADO + 0x80]
    for i in range(0, 0x80, 4):
        w = struct.unpack_from("<I", cod, i)[0]
        if (w & 0xFF) == 0x3B and ((w >> 8) & 0xF) == 0 and i > 40:      # primeiro `mov d0,#imm` apos o prologo
            return (w >> 12) & 0xFFFF
    raise SystemExit("nao achei a posicao inicial")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("ori"); ap.add_argument("saida"); ap.add_argument("csv")
    ap.add_argument("--ref"); ap.add_argument("--sitios", default=os.path.join(os.path.dirname(os.path.abspath(__file__)), "polo_sitios.json"))
    a = ap.parse_args()
    sys.exit(1 if main(a.ori, a.saida, a.csv, a.sitios, a.ref) else 0)
