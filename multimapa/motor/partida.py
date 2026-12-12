#!/usr/bin/env python3
"""Gancho de PARTIDA comum aos tres softwares (Polo ME17, Toro EDC17C69, BMW MEVD17.2.9).

Os tres usam o mesmo startup da Bosch: um laco percorre uma tabela (inicio, tamanho) e zera as
secoes .bss, mas so as 5 primeiras entradas (`mov.a a5,#4` + `loop`). A 6a entrada, que vai do fim
da .bss ate o topo da RAM (Polo 0xD0015BF0..0xD0020000, Toro 0xD0019370..0xD0020000,
BMW 0xD0016550..0xD001F000), NAO e zerada. A RAM do multimapa fica nessa faixa: sem este gancho a
tabela de ponteiros poderia ter lixo ao ligar, e um stub seguiria esse lixo antes da rotina de
estado rodar pela primeira vez.

O gancho substitui o `isync` logo depois do laco (mesmos bytes nos tres) por `j rotina`; a rotina
executa o isync, zera [ini, fim) e volta. Roda uma vez, em toda partida, antes de qualquer tarefa.
"""
import struct

BASE = 0x80000000
ISYNC = bytes.fromhex("0d00c004")
# mov.a a5,#4 ; ld.a a15,[a4+] ; ld.w d15,[a4+] ; jz d15 ; sh d15,#-2 ; add d15,#-1 ; mov.a a14,d15 ;
# mov d15,#0 ; st.w [a15+],d15 ; loop a14 ; loop a5   + isync
LACO_BSS = bytes.fromhex("a045c44f444f6e0706efc2ff60fe820f64fffceffc57")


def acha_gancho(ori):
    """endereco (0x80...) do isync logo depois do laco que zera a .bss; exige ocorrencia unica"""
    pad = LACO_BSS + ISYNC
    i = ori.find(pad)
    if i < 0 or ori.find(pad, i + 1) >= 0:
        raise SystemExit("ERRO: laco de limpeza da RAM do startup nao encontrado (ou repetido)")
    return BASE + i + len(LACO_BSS)


def rotina(ini, fim, volta):
    """programa (tcasm) que executa o isync original, zera as palavras de [ini, fim) e volta"""
    assert ini % 4 == 0 and fim % 4 == 0 and fim > ini
    lo = ini & 0xFFFF
    if lo >= 0x8000: lo -= 0x10000
    hi = ((ini - lo) >> 16) & 0xFFFF
    return [(".word", struct.unpack("<I", ISYNC)[0]),
            "lea a10,[a10]-16", "st.a [a10]0,a3", "st.w [a10]4,d0", "st.w [a10]8,d1",
            f"movh.a a3,#{hi:#x}", f"lea a3,[a3]{lo}", "mov d0,#0", f"mov d1,#{(fim - ini) // 4}",
            "Lz:", "st.w [a3]0,d0", "lea a3,[a3]4", "addi d1,d1,#-1", "jne d1,#0,Lz",
            "ld.a a3,[a10]0", "ld.w d0,[a10]4", "ld.w d1,[a10]8", "lea a10,[a10]16",
            f"j {volta:#x}"]


def valida(novo, R, PC, ori, img, ini, fim, rnd, rodadas=20):
    """emulacao: com lixo na RAM, roda o `img` do gancho ate a volta; a faixa [ini, fim) fica zerada, o resto intacto,
    registradores preservados. O gancho e achado no `ori` (no bin gerado o isync ja virou `j`).
    `novo(img)` cria o emulador; R = nome -> registrador do unicorn; PC = registrador do PC. Devolve (ok, total)."""
    g = acha_gancho(ori); ok = 0
    for _ in range(rodadas):
        uc = novo(img)
        lixo = bytes(rnd.randrange(256) for _ in range(fim - ini + 0x400))
        uc.mem_write(ini - 0x200, lixo)
        regs = {f"a{i}": rnd.randrange(0x80000000, 0x80200000) & ~3 for i in range(2, 16)}
        regs.update({f"d{i}": rnd.randrange(1 << 32) for i in range(16)}); regs["a10"] = 0xD0010000
        for k, v in regs.items(): uc.reg_write(R[k], v)
        uc.emu_start(g, g + 4, count=5000)
        dep = bytes(uc.mem_read(ini - 0x200, len(lixo)))
        a, b = 0x200, 0x200 + fim - ini
        if dep[a:b] == bytes(b - a) and dep[:a] == lixo[:a] and dep[b:] == lixo[b:] and uc.reg_read(PC) == g + 4 \
                and all(uc.reg_read(R[k]) == v for k, v in regs.items()):
            ok += 1
    return ok, rodadas
