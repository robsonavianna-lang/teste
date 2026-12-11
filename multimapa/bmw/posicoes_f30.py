#!/usr/bin/env python3
"""BMW 320 F30 (MEVD17.2.9, SW 9VT9G40B) - desenho das posicoes 2 a 4 (SO O LAYOUT, sem troca).

Gera:
  * F30_PREVIEW_4POS.bin  = bin v1 INERTE + copias de fabrica de cada estrutura de mapa nos slots
                            das posicoes 2, 3 e 4 (area livre 0xC3). Nenhum codigo aponta para os slots,
                            entao o comportamento continua identico ao original (so para o WinOLS mostrar
                            as 4 posicoes). NAO e um multimapa funcional.
  * F30_PREVIEW_4POS_WinOLS.csv = 251 mapas x 4 posicoes (+ os 247 mapas nao comutaveis numa pasta "Comum").
  * slots_f30.json        = tabela mapa -> (base original, tamanho, slot 2/3/4) para a v2 (maquina de estados).

Uso: python3 posicoes_f30.py --ori F30.bin --base F30_GANCHOS_v1_INERTE.bin --csv LISTA.csv --hooks f30_hooks.json --out saida/
So biblioteca padrao.
"""
import argparse, csv, hashlib, json, os, sys

SW_MARK = b"9VT9G40B"
SLOT_BASE = 0x3A6000          # depois dos stubs (0x3A0000..0x3A2990) e de folga para o codigo da v2
LIVRE_FIM = 0x3FFB70          # fim da area livre (0xC3) medido na F30
NPOS = 4
NOME = "MULTIMAPA F30"

def esz(org): return 1 if org == "eByte" else 2

def extensao(r):
    cols, rws = int(r["Columns"]), int(r["Rows"])
    d0 = int(r["Fieldvalues.StartAddr"])
    lo, hi = d0, d0 + cols * rws * esz(r["DataOrg"])
    for ax, n in (("X", cols), ("Y", rws)):
        if r[f"Axis{ax}.DataSrc"] == "eRom" and int(r[f"Axis{ax}.DataAddr"]) > 0:
            a = int(r[f"Axis{ax}.DataAddr"]); lo = min(lo, a); hi = max(hi, a + n * esz(r[f"Axis{ax}.DataOrg"]))
    return lo, hi

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--ori", required=True); ap.add_argument("--base", required=True)
    ap.add_argument("--csv", required=True); ap.add_argument("--hooks", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    ori = open(a.ori, "rb").read(); base = bytearray(open(a.base, "rb").read())
    assert len(ori) == len(base) == 0x400000 and SW_MARK in ori, "arquivo nao e o SW 9VT9G40B (4 MB)"
    hooks = json.load(open(a.hooks))
    rows = list(csv.DictReader(open(a.csv, encoding="latin-1"), delimiter=";"))
    cols = list(rows[0].keys())

    # 1) plano de slots
    plano = []
    cur = SLOT_BASE
    for p in range(2, NPOS + 1):
        for k in sorted(hooks, key=lambda x: min(s[4] for s in hooks[x])):
            r = rows[int(k)]
            b = min(s[4] for s in hooks[k]) - 0x80000000
            lo, hi = extensao(r)
            assert 0 <= lo - b <= 4, (k, r["Name"])
            plano.append(dict(row=int(k), pos=p, base=b, size=hi - b, slot=cur))
            cur = (cur + (hi - b) + 3) & ~3
    assert cur <= LIVRE_FIM, "nao cabe na area livre"
    # 2) escreve as copias (so em area 0xC3 e sem sobreposicao)
    usado = bytearray(len(base))
    for s in plano:
        dst = base[s["slot"]:s["slot"] + s["size"]]
        assert all(x == 0xC3 for x in dst), "slot fora da area livre %x" % s["slot"]
        assert not any(usado[s["slot"]:s["slot"] + s["size"]]), "slots sobrepostos"
        usado[s["slot"]:s["slot"] + s["size"]] = b"\x01" * s["size"]
        base[s["slot"]:s["slot"] + s["size"]] = ori[s["base"]:s["base"] + s["size"]]
    os.makedirs(a.out, exist_ok=True)
    binp = os.path.join(a.out, "F30_PREVIEW_4POS.bin"); open(binp, "wb").write(base)

    # 3) CSV: posicao 1 = enderecos de fabrica; 2-4 = enderecos dos slots
    out = []
    por_row = {s["row"]: [] for s in plano}
    for s in plano: por_row[s["row"]].append(s)
    def pasta(r): return r["FolderName"].replace("STAGEX\\", "", 1)
    def clone(r, p, delta, nome_pos):
        n = dict(r)
        n["Name"] = f"{r['Name']} [{nome_pos}]"
        n["IdName"] = f"{r['IdName']}_M{p}"
        n["FolderName"] = f"{NOME}\\{nome_pos}\\{pasta(r)}"
        n["Fieldvalues.StartAddr"] = str(int(r["Fieldvalues.StartAddr"]) + delta)
        for ax in "XY":
            if r[f"Axis{ax}.DataSrc"] == "eRom" and int(r[f"Axis{ax}.DataAddr"]) > 0:
                n[f"Axis{ax}.DataAddr"] = str(int(r[f"Axis{ax}.DataAddr"]) + delta)
                n[f"Axis{ax}.IdName"] = f"{r[f'Axis{ax}.IdName']}_M{p}"
        return n
    for i, r in enumerate(rows):
        k = str(i)
        if k in hooks:
            out.append(clone(r, 1, 0, "Mapa 1 (ATUAL)"))
        else:
            n = dict(r); n["FolderName"] = f"{NOME}\\Comum a todas as posicoes\\{pasta(r)}"; out.append(n)
    for p in range(2, NPOS + 1):
        for s in [x for x in plano if x["pos"] == p]:
            out.append(clone(rows[s["row"]], p, s["slot"] - s["base"], f"Mapa {p}"))
    csvp = os.path.join(a.out, "F30_PREVIEW_4POS_WinOLS.csv")
    with open(csvp, "w", encoding="latin-1", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols, delimiter=";", lineterminator="\r\n"); w.writeheader(); w.writerows(out)
    json.dump([dict(s, base_hex=hex(s["base"]), slot_hex=hex(s["slot"])) for s in plano],
              open(os.path.join(a.out, "slots_f30.json"), "w"), indent=0)

    # 4) verificacoes (releitura dos arquivos gravados)
    chk = list(csv.DictReader(open(csvp, encoding="latin-1"), delimiter=";"))
    b2 = open(binp, "rb").read()
    n_ok = n_bad = 0
    for r in chk:
        if "\\Mapa " not in r["FolderName"]: continue
        orig_row = next(x for x in rows if x["IdName"] == r["IdName"].rsplit("_M", 1)[0])
        c, rw = int(r["Columns"]), int(r["Rows"])
        ln = c * rw * esz(r["DataOrg"]); d = int(r["Fieldvalues.StartAddr"]); d0 = int(orig_row["Fieldvalues.StartAddr"])
        iguais = b2[d:d + ln] == ori[d0:d0 + ln]
        for ax, n in (("X", c), ("Y", rw)):
            if r[f"Axis{ax}.DataSrc"] == "eRom" and int(r[f"Axis{ax}.DataAddr"]) > 0:
                m = n * esz(r[f"Axis{ax}.DataOrg"]); x = int(r[f"Axis{ax}.DataAddr"]); x0 = int(orig_row[f"Axis{ax}.DataAddr"])
                iguais &= b2[x:x + m] == ori[x0:x0 + m]
        if iguais: n_ok += 1
        else: n_bad += 1
    diff_fora = sum(1 for i in range(len(b2)) if b2[i] != base[i])
    print("mapas comutaveis:", len(hooks), "| posicoes:", NPOS, "| linhas no CSV:", len(chk))
    print("slots: %d, bytes por posicao: %d, ultimo slot termina em 0x%X (limite 0x%X)" %
          (len(plano), sum(s['size'] for s in plano if s['pos'] == 2), cur, LIVRE_FIM))
    print("linhas Mapa 1..4 conferidas contra o original: %d ok, %d com diferenca" % (n_ok, n_bad))
    ch = sum(1 for i in range(len(b2)) if b2[i] != ori[i])
    print("bytes diferentes do ORI no preview:", ch, "(v1: 12156 de ganchos/stubs + slots)")
    print("sha1 preview:", hashlib.sha1(b2).hexdigest()[:12])
    assert n_bad == 0

if __name__ == "__main__":
    main()
