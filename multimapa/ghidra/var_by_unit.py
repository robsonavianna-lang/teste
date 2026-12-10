import re,csv,collections,bisect
L=[l.rstrip("\n").split(" ",1) for l in open("f30_code.txt")]
pc=[int(a,16) for a,_ in L]; tx=[t for _,t in L]
A0=0xD00079D8
re_abs=re.compile(r"^ld\.(\w+) \w+,(0xd0[0-9a-f]{6})$")
re_movh=re.compile(r"^movh\.a (a\d+),#(0xd0[0-9a-f]{2})$")
re_use=re.compile(r"^ld\.(\w+) \w+,\[(a\d+)\](#?-?0x[0-9a-f]+)")
re_lea=re.compile(r"^lea (a\d+),\[(a\d+)\](-?0x[0-9a-f]+)$")
re_a0=re.compile(r"^ld\.(\w+) \w+,\[a0\](#?-?0x[0-9a-f]+)")
re_a0lea=re.compile(r"^lea a\d+,\[a0\](-?0x[0-9a-f]+)$")
# variaveis RAM lidas em cada instrucao
def ram_at(i):
    t=tx[i]; m=re_abs.match(t)
    if m: return int(m.group(2),16)
    m=re_a0.match(t)
    if m: return A0+int(m.group(2).replace("#",""),16)&0xffffffff
    m=re_a0lea.match(t)
    if m: return (A0+int(m.group(1),16))&0xffffffff
    # movh.a+lea (+ld) com 0xd0xx
    m=re_movh.match(t)
    if m:
        reg=m.group(1); h=(int(m.group(2),16)&0xffff)<<16
        for j in range(i+1,min(i+5,len(tx))):
            m2=re_lea.match(tx[j])
            if m2 and m2.group(2)==reg: return (h+int(m2.group(3),16))&0xffffffff
    return None
ram=[ram_at(i) for i in range(len(tx))]
rows=list(csv.DictReader(open("docs2/BMW_320_F30_2015_POPS_SPORT_WINOLS.csv",encoding="latin-1"),delimiter=";"))
re_movh_f=re.compile(r"^movh\.a (a\d+),#(0x[0-9a-f]+)$")
re_lea_f=re.compile(r"^lea (a\d+),\[(a\d+)\](-?0x[0-9a-f]+)$")
# sitios de referencia (inicio da estrutura) -> indice de instrucao
site={}
for i,t in enumerate(tx):
    m=re_movh_f.match(t)
    if not m: continue
    reg=m.group(1); h=(int(m.group(2),16)&0xffff)<<16
    for j in range(i+1,min(i+8,len(tx))):
        m2=re_lea_f.match(tx[j])
        if m2 and m2.group(2)==reg: site.setdefault((h+int(m2.group(3),16))&0x3fffff,[]).append(j)
byunit=collections.defaultdict(lambda: collections.Counter()); nmaps=collections.Counter()
for r in rows:
    ax=[int(r[f"Axis{k}.DataAddr"]) for k in "XY" if r[f"Axis{k}.DataSrc"]=="eRom" and int(r[f"Axis{k}.DataAddr"])>0]
    if not ax: continue
    s=[x for x in (min(ax)-4,min(ax)-2) if x in site]
    if not s: continue
    units=set([r["AxisX.Unit"],r["AxisY.Unit"]])-{"-",""}
    vs=set()
    for j in site[s[0]]:
        for k in range(max(0,j-45),j+3):
            v=ram[k]
            if v and 0xD0000000<=v<0xD0020000: vs.add(v)
    for u in units:
        nmaps[u]+=1
        for v in vs: byunit[u][v]+=1
for u in ("RPM","%","km/h","deg C","hPa","kg/h","Nm"):
    print("unidade %-5s (mapas com ancora: %d) variaveis RAM mais frequentes antes da leitura:"%(u,nmaps[u]))
    for v,c in byunit[u].most_common(4): print("     0x%08x  %3d mapas (%d%%)"%(v,c,100*c//max(1,nmaps[u])))

print("\n=== por pasta ===")
for folder in ("Engine torque request","Throttle control","Launch control","Maximum air charge","Wastegate control"):
    cnt=collections.Counter(); n=0
    for r in rows:
        if r["FolderName"].split("\\")[-1]!=folder: continue
        ax=[int(r[f"Axis{k}.DataAddr"]) for k in "XY" if r[f"Axis{k}.DataSrc"]=="eRom" and int(r[f"Axis{k}.DataAddr"])>0]
        if not ax: continue
        s=[x for x in (min(ax)-4,min(ax)-2) if x in site]
        if not s: continue
        n+=1; vs=set()
        for j in site[s[0]]:
            for k in range(max(0,j-45),j+3):
                v=ram[k]
                if v and 0xD0000000<=v<0xD0020000: vs.add(v)
        for v in vs: cnt[v]+=1
    print("%-22s (%d mapas): %s"%(folder,n,", ".join("0x%08x x%d"%(v,c) for v,c in cnt.most_common(5))))
# e o candidato a pedal (0xD0009CF0) e a velocidade (0xD0005144): em quantos mapas aparecem, e com que eixos
for v,nome in ((0xD0009CF0,"pedal?"),(0xD0005144,"velocidade?"),(0xD00000B2,"rpm"),(0xD0000118,"temp?")):
    ms=[]
    for r in rows:
        ax=[int(r[f"Axis{k}.DataAddr"]) for k in "XY" if r[f"Axis{k}.DataSrc"]=="eRom" and int(r[f"Axis{k}.DataAddr"])>0]
        if not ax: continue
        s=[x for x in (min(ax)-4,min(ax)-2) if x in site]
        if not s: continue
        if any(ram[k]==v for j in site[s[0]] for k in range(max(0,j-45),j+3)): ms.append((r["AxisX.Unit"],r["AxisY.Unit"],r["Name"][:34]))
    print("\n0x%08x (%s) em %d mapas; eixos mais comuns: %s"%(v,nome,len(ms),collections.Counter((a,b) for a,b,_ in ms).most_common(3)))
    print("   exemplos:",[m[2] for m in ms[:3]])
