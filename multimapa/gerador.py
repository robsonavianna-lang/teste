#!/usr/bin/env python3
"""Gerador de multimapa. Modelos: polo (1.0 TSI, SW 10SW025758) e toro (SW 10SW074202).

Uso:
  python3 gerador.py build-profile --modelo polo --ori ORI.bin --ref MULTIMAPA.bin --csv LISTA.csv --out polo/
      (uma vez só) extrai da referência APENAS a infraestrutura do multimapa
      e preenche as demais posições com cópias do mapa de fábrica.
  python3 gerador.py gerar --modelo polo --ori ORI.bin --perfil polo/ --out saida/
      aplica o perfil num ORI do mesmo software e gera .bin + .csv do WinOLS.
Somente a biblioteca padrão do Python é usada.
"""
import argparse, csv, hashlib, json, os, shutil, sys

# Por modelo: identificação do software, tamanho, regiões de infraestrutura e nomes das posições.
# Tudo fora das regiões de infra (ex.: edições de tune da referência) NÃO é copiado.
MODELOS = {
  "polo": {"sw": b"10SW02575800000000", "len": 0x280000, "fab": "POSICAO 4", "filtro": "POSICAO",
           "pos": lambda f: f.split("\\")[1][:9], "nome": "POLO",
           "infra": [(0x017F01, 0x018000),   # bloco de assinatura que o código confere
                     (0x018000, 0x1E4000),   # ganchos (J) no código original
                     (0x1E4000, 0x1EB000),   # trampolins e rotina de troca
                     (0x23E480, 0x240726),   # slots das posições 1-3 dos mapas de ignição
                     (0x275000, 0x280000)]}, # config, tabelas e slots
  "toro": {"sw": b"10SW0742021618G07C", "len": 0x400000, "fab": "Mapa 1 (ATUAL)", "filtro": "\\Mapa ",
           "pos": lambda f: f.split("\\")[1], "nome": "TORO",
           "infra": [(0x000000, 0x1EB000)]},  # ganchos, código, tabelas de ponteiros e slots
}
def sha(b): return hashlib.sha1(b).hexdigest()
def esz(org): return 1 if org == "eByte" else 2

def load_maps(csv_path, M):
    rows = list(csv.DictReader(open(csv_path, encoding="latin-1"), delimiter=";"))
    maps = []
    for r in rows:
        if M["filtro"] not in r["FolderName"]:
            continue
        cols, rws = int(r["Columns"]), int(r["Rows"])
        m = {"pos": M["pos"](r["FolderName"]), "name": r["Name"],
             "data": (int(r["Fieldvalues.StartAddr"]), cols * rws * esz(r["DataOrg"]))}
        for ax, n in (("X", cols), ("Y", rws)):
            if r[f"Axis{ax}.DataSrc"] == "eRom" and int(r[f"Axis{ax}.DataAddr"]) > 0:
                m[ax] = (int(r[f"Axis{ax}.DataAddr"]), n * esz(r[f"Axis{ax}.DataOrg"]))
        maps.append(m)
    return maps

def runs(a, b, lo, hi):
    """Trechos contíguos onde a e b diferem, dentro de [lo, hi)."""
    out, i = [], lo
    while i < hi:
        if a[i] != b[i]:
            j = i
            while j < hi and a[j] != b[j]: j += 1
            out.append((i, j)); i = j
        else: i += 1
    return out

def build_profile(M, ori, ref, csv_path, outdir):
    o, r = open(ori, "rb").read(), bytearray(open(ref, "rb").read())
    assert len(o) == len(r) == M["len"], "tamanho inesperado"
    assert M["sw"] in o, "o ORI não é o software deste modelo"
    maps = load_maps(csv_path, M)
    bypos = {}
    for m in maps: bypos.setdefault(m["pos"], []).append(m)
    assert len(bypos) == 4 and {len(v) for v in bypos.values()} == {59} and M["fab"] in bypos, "CSV inesperado"
    fab = M["fab"]; outras = [p for p in bypos if p != fab]
    # Checagem: a posição de fábrica do CSV tem que ser idêntica ao ORI
    for m in bypos[fab]:
        for k in ("data", "X", "Y"):
            if k in m:
                a, n = m[k]; assert r[a:a+n] == o[a:a+n], f"P4 difere do ORI: {m['name']}"
    # Demais posições := cópia do mapa de fábrica (dados e eixos)
    for p in outras:
        for m4, mp in zip(bypos[fab], bypos[p]):
            for k in ("data", "X", "Y"):
                if k in m4 and k in mp:
                    assert m4[k][1] == mp[k][1], f"geometria difere: {mp['name']}"
                    a4, n = m4[k]; ap, _ = mp[k]
                    r[ap:ap+n] = o[a4:a4+n]
    patches = []
    for lo, hi in M["infra"]:
        for s, e in runs(o, r, lo, hi):
            patches.append({"off": s, "ori": o[s:e].hex(), "new": bytes(r[s:e]).hex()})
    os.makedirs(outdir, exist_ok=True)
    json.dump({"sw": M["sw"].decode(), "ori_sha1": sha(o), "len": len(o), "patches": patches},
              open(os.path.join(outdir, "perfil.json"), "w"))
    shutil.copy(csv_path, os.path.join(outdir, "lista_winols.csv"))
    print(f"perfil: {len(patches)} trechos, {sum(len(p['new'])//2 for p in patches)} bytes -> {outdir}")

def gerar(M, ori, perfil, outdir):
    o = bytearray(open(ori, "rb").read())
    P = json.load(open(os.path.join(perfil, "perfil.json")))
    if len(o) != P["len"] or M["sw"] not in o or P["sw"].encode() != M["sw"]:
        sys.exit(f"ERRO: este ORI não é o software do perfil ({M['sw'].decode()}). Nada foi gerado.")
    if sha(bytes(o)) != P["ori_sha1"]:
        print("AVISO: o ORI tem outro hash que o do perfil; vou conferir cada trecho antes de aplicar.")
    for p in P["patches"]:                      # confere TODOS antes de gravar qualquer um
        a = p["off"]; n = len(p["ori"]) // 2
        if o[a:a+n].hex() != p["ori"]:
            sys.exit(f"ERRO: bytes originais diferentes em 0x{a:X}. ORI incompatível. Nada foi gerado.")
    for p in P["patches"]:
        a = p["off"]; b = bytes.fromhex(p["new"]); o[a:a+len(b)] = b
    os.makedirs(outdir, exist_ok=True)
    nb, nc = (os.path.join(outdir, f"{M['nome']}_MULTIMAPA.bin"), os.path.join(outdir, f"{M['nome']}_MULTIMAPA_WinOLS.csv"))
    open(nb, "wb").write(o); shutil.copy(os.path.join(perfil, "lista_winols.csv"), nc)
    print("gerado:", nb, sha(bytes(o))[:12]); print("gerado:", nc)
    print("LEMBRETE: corrija o checksum no WinOLS antes de gravar na ECU.")

if __name__ == "__main__":
    ap = argparse.ArgumentParser(); sp = ap.add_subparsers(dest="c", required=True)
    b = sp.add_parser("build-profile"); b.add_argument("--modelo", required=True, choices=MODELOS)
    b.add_argument("--ori"); b.add_argument("--ref"); b.add_argument("--csv"); b.add_argument("--out")
    g = sp.add_parser("gerar"); g.add_argument("--modelo", required=True, choices=MODELOS)
    g.add_argument("--ori"); g.add_argument("--perfil"); g.add_argument("--out")
    a = ap.parse_args(); M = MODELOS[a.modelo]
    build_profile(M, a.ori, a.ref, a.csv, a.out) if a.c == "build-profile" else gerar(M, a.ori, a.perfil, a.out)
