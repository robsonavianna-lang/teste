import re,csv,collections,json
L=[l.rstrip("\n").split(" ",1) for l in open("f30_code.txt")]
pc=[int(a,16) for a,_ in L]; tx=[t for _,t in L]
idx={p:i for i,p in enumerate(pc)}
# alvos de desvio (qualquer instrucao de salto/chamada com destino absoluto 0x80xxxxxx)
tgt=set()
for t in tx:
    m=re.search(r"(0x80[0-9a-f]{6})$",t)
    if m and re.match(r"^(j|jl|jne|jeq|jge|jlt|jz|jnz|jnz\.a|jz\.a|jz\.t|jnz\.t|loop|call|jne\.a|jeq\.a|jned|jnei|jgez|jltz|jlez|jgtz|jge\.u|jlt\.u|calla|ja)\b",t): tgt.add(int(m.group(1),16)&0xffffffff)
rows=list(csv.DictReader(open("docs2/BMW_320_F30_2015_POPS_SPORT_WINOLS.csv",encoding="latin-1"),delimiter=";"))
esz=lambda o:1 if o=="eByte" else 2
re_m=re.compile(r"^movh\.a (a\d+),#(0x[0-9a-f]+)$"); re_l=re.compile(r"^lea (a\d+),\[(a\d+)\](-?0x[0-9a-f]+)$")
starts={}
for k,r in enumerate(rows):
    c,rw=int(r["Columns"]),int(r["Rows"]); d=int(r["Fieldvalues.StartAddr"])
    ax=[(kk,int(r[f"Axis{kk}.DataAddr"])) for kk in "XY" if r[f"Axis{kk}.DataSrc"]=="eRom" and int(r[f"Axis{kk}.DataAddr"])>0]
    if not ax: continue
    lo=min(a for _,a in ax); end=d+c*rw*esz(r["DataOrg"])
    for h in (4,2):
        starts.setdefault(0x80000000+lo-h,[]).append((k,lo-h,end))
sites=collections.defaultdict(list); bad=collections.Counter()
for i,t in enumerate(tx):
    m=re_m.match(t)
    if not m: continue
    reg=m.group(1); hi=(int(m.group(2),16)&0xffff)<<16
    for j in range(i+1,min(i+8,len(tx))):
        m2=re_l.match(tx[j])
        if m2 and m2.group(2)==reg:
            a=(hi+int(m2.group(3),16))&0xffffffff
            if a in starts:
                ok=True
                if pc[j] in tgt: ok=False; bad["desvio cai no lea"]+=1
                elif j+1<len(pc) and pc[j+1]-pc[j]!=4: ok=False; bad["lea nao tem 4 bytes"]+=1
                for k,s0,e in starts[a]:
                    sites[k].append((pc[j],m2.group(1),m2.group(2),int(m2.group(3),16),a,ok))
            break
mapas_ok={k for k,v in sites.items() if all(x[5] for x in v)}
parc={k for k,v in sites.items() if not all(x[5] for x in v) and any(x[5] for x in v)}
print("mapas com ponto de uso:",len(sites),"| todos os pontos seguros:",len(mapas_ok),"| parcial:",len(parc))
print("motivos de pontos nao seguros:",dict(bad))
print("pontos (seguros/total):",sum(1 for v in sites.values() for x in v if x[5]),"/",sum(len(v) for v in sites.values()))
nsites=collections.Counter(len(sites[k]) for k in mapas_ok); print("pontos por mapa seguro:",sorted(nsites.items()))
json.dump({str(k):v for k,v in sites.items() if k in mapas_ok},open("hooks_f30.json","w"))
