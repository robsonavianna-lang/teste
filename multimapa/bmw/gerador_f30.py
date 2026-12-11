#!/usr/bin/env python3
"""BMW 320 F30 (MEVD17.2.9 N20, SW 9VT9G40B) - camada de ganchos do multimapa, v1 (INERTE).

v1 faz o seguinte e NADA alem disso:
  * troca cada `lea aD,[aS]off` que monta o endereco de um mapa por `j stub`;
  * o stub le um ponteiro da tabela em RAM (TABELA_RAM + 4*mapa); se for 0 executa o lea original;
    se nao for 0 usa o ponteiro. A tabela NAO e escrita por nenhum codigo deste arquivo,
    portanto, com RAM zerada na partida, o comportamento e identico ao original.
  * NAO ha maquina de estados, gatilho, slots nem copias de mapas (v2).
Premissas que SO podem ser confirmadas na bancada: (1) RAM em TABELA_RAM e zero na partida;
(2) o espaco 0xC3 em STUB_BASE e gravavel/seguro; (3) checksum corrigido depois.
Uso:  python3 gerador_f30.py --ori F30.bin --out saida/ [--testar]
"""
import argparse, hashlib, json, os, struct, sys

HERE = os.path.dirname(os.path.abspath(__file__))
SW_MARK = b"9VT9G40B"
BASE = 0x80000000
STUB_BASE = 0x3A0000          # offset no arquivo (0x803A0000), area 0xC3 livre na F30
STUB_SIZE = 28
TABELA_RAM = 0xD001D200       # faixa sem referencias no codigo (0xD001CF00-0xD001DAFF)

# ---------- codificadores TriCore (validados contra o Ghidra e o Unicorn) ----------
def enc_movh_a(a, imm16):            # RLC op 0x91: dest = bits 31:28
    return struct.pack("<I", (a << 28) | ((imm16 & 0xFFFF) << 12) | 0x91)
def _bol(op, a, b, off):
    off &= 0xFFFF
    w = (((off >> 6) & 0xF) << 28) | (((off >> 10) & 0x3F) << 22) | ((off & 0x3F) << 16) | (b << 12) | (a << 8) | op
    return struct.pack("<I", w)
def enc_ld_a(a, b, off): return _bol(0x99, a, b, off)
def enc_jz_a(a, disp_bytes):          # BRR op 0xBD, disp15 em halfwords, relativo ao proprio pc
    assert disp_bytes % 2 == 0
    return struct.pack("<I", (((disp_bytes // 2) & 0x7FFF) << 16) | (a << 8) | 0xBD)
def enc_j(pc, target):                # J op 0x1D, disp24 em halfwords
    d = (target - pc) // 2
    assert (target - pc) % 2 == 0 and -(1 << 23) <= d < (1 << 23)
    d &= 0xFFFFFF
    return struct.pack("<I", ((d & 0xFFFF) << 16) | ((d >> 16) << 8) | 0x1D)
def hi_lo(addr):
    hi = ((addr + 0x8000) >> 16) & 0xFFFF
    lo = addr - (hi << 16)
    return hi, lo

def planejar(hooks):
    maps = sorted(hooks, key=int)
    idx = {m: i for i, m in enumerate(maps)}
    sites = [(int(s[0]), s[1], s[2], s[3], idx[m], int(s[4])) for m in maps for s in hooks[m]]   # (pc, rD, rS, off, mapa, alvo)
    return sorted(sites), len(maps)

def aplicar(ori, hooks, strict=True):
    o = bytearray(ori)
    if SW_MARK not in o or len(o) != 0x400000: sys.exit("ERRO: este arquivo nao e o software 9VT9G40B (4 MB). Nada foi gerado.")
    sites, nmaps = planejar(hooks)
    fim = STUB_BASE + STUB_SIZE * len(sites)
    if any(b != 0xC3 for b in o[STUB_BASE:fim]): sys.exit("ERRO: a area de stubs nao esta livre (0xC3). Nada foi gerado.")
    rep = []
    for n, (pc, rd, rs, off, m, alvo) in enumerate(sites):
        d = rd if isinstance(rd, int) else int(rd[1:]); s = rs if isinstance(rs, int) else int(rs[1:])
        fo = pc - BASE
        orig = bytes(o[fo:fo + 4])
        if orig != _bol(0xD9, d, s, off):        # confere: e mesmo o lea esperado?
            sys.exit(f"ERRO: bytes inesperados em 0x{pc:08X}: {orig.hex()} (nao e o lea previsto). Nada foi gerado.")
        stub = BASE + STUB_BASE + STUB_SIZE * n
        ent = TABELA_RAM + 4 * m
        hi, lo = hi_lo(ent)
        ahi, alo = hi_lo(alvo)
        # tabela!=0 -> aD = ponteiro; tabela==0 -> aD = endereco original (constante; NAO depende do aS anterior,
        # pois quando aD==aS o carregamento da tabela destruiria a origem do lea)
        code = (enc_movh_a(d, hi) + enc_ld_a(d, d, lo) + enc_jz_a(d, 8) + enc_j(stub + 12, pc + 4)
                + enc_movh_a(d, ahi) + _bol(0xD9, d, d, alo) + enc_j(stub + 24, pc + 4))
        assert len(code) == STUB_SIZE
        o[STUB_BASE + STUB_SIZE * n: STUB_BASE + STUB_SIZE * (n + 1)] = code
        o[fo:fo + 4] = enc_j(pc, stub)
        rep.append({"pc": pc, "stub": stub, "mapa": m, "d": d, "s": s, "off": off, "alvo": alvo, "orig": orig.hex(), "entrada_ram": ent})
    return bytes(o), rep, nmaps

def testar(novo, ori, rep):
    try:
        from unicorn import Uc, UC_ARCH_TRICORE, UC_MODE_LITTLE_ENDIAN
        from unicorn.tricore_const import UC_TRICORE_REG_PC, UC_TRICORE_REG_A2
    except Exception as e:
        print("AVISO: unicorn indisponivel, autoteste de emulacao nao executado:", e); return False
    import random
    random.seed(1); falhas = 0
    areg = {i: getattr(__import__("unicorn.tricore_const", fromlist=["x"]), f"UC_TRICORE_REG_A{i}") for i in range(2, 16)}
    for r in rep:
        for caso in ("nulo", "ponteiro"):
            uc = Uc(UC_ARCH_TRICORE, UC_MODE_LITTLE_ENDIAN)
            uc.mem_map(0x80000000, 0x400000); uc.mem_write(0x80000000, novo)
            uc.mem_map(0xD0000000, 0x20000)
            ptr = 0x80400000 - 0x1000 - 16 * random.randrange(1, 200)
            valor = 0 if caso == "nulo" else ptr
            uc.mem_write(r["entrada_ram"], valor.to_bytes(4, "little"))
            src = random.randrange(0x80000000, 0x80300000) & ~1
            if r["s"] in areg: uc.reg_write(areg[r["s"]], src)
            uc.reg_write(UC_TRICORE_REG_PC, r["pc"])
            uc.emu_start(r["pc"], r["pc"] + 4, count=12)
            esperado = ptr if caso == "ponteiro" else r["alvo"]
            got = uc.reg_read(areg[r["d"]]); pc_fim = uc.reg_read(UC_TRICORE_REG_PC)
            s_ok = (r["d"] == r["s"]) or r["s"] not in areg or uc.reg_read(areg[r["s"]]) == src
            if got != esperado or pc_fim != r["pc"] + 4 or not s_ok:
                falhas += 1
                if falhas <= 5: print("FALHA", hex(r["pc"]), caso, hex(got), hex(esperado), hex(pc_fim), "S preservado" if s_ok else "S ALTERADO")
    print(f"autoteste de emulacao: {len(rep)} stubs x 2 casos, falhas = {falhas}")
    return falhas == 0

if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("--ori", required=True); ap.add_argument("--out", required=True); ap.add_argument("--testar", action="store_true")
    a = ap.parse_args()
    ori = open(a.ori, "rb").read(); hooks = json.load(open(os.path.join(HERE, "f30_hooks.json")))
    novo, rep, nmaps = aplicar(ori, hooks)
    os.makedirs(a.out, exist_ok=True)
    open(os.path.join(a.out, "F30_GANCHOS_v1_INERTE.bin"), "wb").write(novo)
    json.dump({"tabela_ram": TABELA_RAM, "stub_base": BASE + STUB_BASE, "mapas": nmaps, "sites": rep}, open(os.path.join(a.out, "relatorio_ganchos.json"), "w"), indent=0)
    diff = sum(1 for x, y in zip(ori, novo) if x != y)
    print(f"{len(rep)} ganchos em {nmaps} mapas; {diff} bytes alterados; tabela RAM 0x{TABELA_RAM:08X}..0x{TABELA_RAM+4*nmaps:08X}; sha1 {hashlib.sha1(novo).hexdigest()[:12]}")
    if a.testar and not testar(novo, ori, rep): sys.exit(2)
