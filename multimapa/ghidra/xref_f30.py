import re,csv,collections,bisect
L=[l.rstrip("\n").split(" ",1) for l in open("f30_code.txt")]
pc=[int(a,16) for a,_ in L]; tx=[t for _,t in L]
re_movh=re.compile(r"^movh\.a (a\d+),#(0x[0-9a-f]+)$")
re_mem=re.compile(r"^(lea|ld\.\w+|st\.\w+) (?:\w+,)?\[(a\d+)\](-?0x[0-9a-f]+)")
re_lea=re.compile(r"^lea (a\d+),\[(a\d+)\](-?0x[0-9a-f]+)$")
refs=[]  # (pc_of_use, target, kind)
for i,t in enumerate(tx):
    m=re_movh.match(t)
    if not m: continue
    reg=m.group(1); hi=(int(m.group(2),16)&0xffff)<<16
    for j in range(i+1,min(i+8,len(tx))):
        u=tx[j]
        m2=re_lea.match(u)
        if m2 and m2.group(2)==reg:
            refs.append((pc[j],(hi+int(m2.group(3),16))&0xffffffff,"lea"))
            if m2.group(1)==reg: break
            continue
        m3=re_mem.match(u)
        if m3 and m3.group(2)==reg and not u.startswith("lea"):
            refs.append((pc[j],(hi+int(m3.group(3),16))&0xffffffff,"mem"))
        # registrador sobrescrito? (heurística simples)
        if re.match(r"^(mov\.a|movh\.a|ld\.a|lea) %s,"%reg,u): break
print("referencias absolutas montadas (movh.a+lea/ld/st):",len(refs))
flash=[r for r in refs if 0x80000000<=r[1]<0x80400000]
print("  apontando para flash:",len(flash))
rows=list(csv.DictReader(open("docs2/BMW_320_F30_2015_POPS_SPORT_WINOLS.csv",encoding="latin-1"),delimiter=";"))
esz=lambda o:1 if o=="eByte" else 2
tg=sorted(set(r[1]&0x3fffff for r in flash)); tgs=collections.defaultdict(list)
for p,t,k in flash: tgs[t&0x3fffff].append((p,k))
hit=0; off=collections.Counter(); per=[]
for r in rows:
    c,rw=int(r["Columns"]),int(r["Rows"]); d=int(r["Fieldvalues.StartAddr"])
    cand=[d]
    for k in "XY":
        a=int(r[f"Axis{k}.DataAddr"])
        if r[f"Axis{k}.DataSrc"]=="eRom" and a>0: cand.append(a)
    lo=min(cand)-0x80; hi=d+1
    i=bisect.bisect_left(tg,lo); fnd=[]
    while i<len(tg) and tg[i]<hi: fnd.append(tg[i]); i+=1
    if fnd:
        hit+=1
        best=max(fnd)  # o mais proximo do dado
        off[d-best]+=1; per.append((r["Name"][:45],hex(d),[hex(x) for x in fnd[:3]],len(tgs[best])))
print("mapas do CSV com pelo menos 1 referencia no codigo (na estrutura do mapa):",hit,"/",len(rows))
print("distancia (inicio do dado - alvo referenciado) mais comum:",[(hex(k),v) for k,v in off.most_common(8)])
nref=collections.Counter(min(n,5) for _,_,_,n in per); print("nº de pontos de uso por mapa (1,2,3,4,5+):",sorted(nref.items()))
for x in per[:8]: print("  ",x)

print("\n=== teste exato ===")
tset=set(tg); cat=collections.Counter(); uses=[]; ex=[]
for r in rows:
    c,rw=int(r["Columns"]),int(r["Rows"]); d=int(r["Fieldvalues.StartAddr"]); folder=r["FolderName"].split("\\")[-1]
    ax=[int(r[f"Axis{k}.DataAddr"]) for k in "XY" if r[f"Axis{k}.DataSrc"]=="eRom" and int(r[f"Axis{k}.DataAddr"])>0]
    if ax:
        s=min(ax)-4  # [nx][ny] antes dos eixos
        if s in tset: cat["estrutura (cabecalho) referenciada"]+=1; uses.append(len(tgs[s])); continue
        # outros candidatos exatos: eixo ou dado
        if any(a in tset for a in ax) or d in tset: cat["eixo/dado referenciado direto"]+=1; continue
        # inicio-2 (so 1 eixo, ex.: curva)
        if (min(ax)-2) in tset: cat["estrutura (cab. 2 bytes)"]+=1; uses.append(len(tgs[min(ax)-2])); continue
        cat["sem referencia exata"]+=1; ex.append((r["Name"][:40],hex(d),hex(min(ax))))
    else:
        if d in tset: cat["escalar referenciado direto"]+=1; uses.append(len(tgs[d]))
        else: cat["escalar sem referencia direta (acesso por base+offset?)"]+=1
for k,v in cat.most_common(): print("  %4d  %s"%(v,k))
print("pontos de uso por mapa referenciado (1,2,3,4+):",sorted(collections.Counter(min(u,4) for u in uses).items()))
print("exemplos sem referencia:",ex[:5])
# CSV dos mapas com eixo: quantos tem cabecalho? confira dist data - s
dd=collections.Counter()
for r in rows:
    ax=[int(r[f"Axis{k}.DataAddr"]) for k in "XY" if r[f"Axis{k}.DataSrc"]=="eRom" and int(r[f"Axis{k}.DataAddr"])>0]
    if ax:
        s=min(ax)-4
        if s in tset: dd[int(r["Fieldvalues.StartAddr"])-s]+=1
print("data - inicio_estrutura:",[(hex(k),v) for k,v in dd.most_common(6)])
