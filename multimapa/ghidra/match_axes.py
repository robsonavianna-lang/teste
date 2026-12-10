import csv,sys,collections
F30=open("docs2/BMW_320_F30_2015_POPS_SPORT.bin","rb").read()
I28=open("docs/TC1797_MEVD1729__ d-20261113-170703.bin","rb").read()
rows=list(csv.DictReader(open("docs2/BMW_320_F30_2015_POPS_SPORT_WINOLS.csv",encoding="latin-1"),delimiter=";"))
esz=lambda o:1 if o=="eByte" else 2
def info(r):
    c,rw=int(r["Columns"]),int(r["Rows"]); d=(int(r["Fieldvalues.StartAddr"]),c*rw*esz(r["DataOrg"]))
    ax={}
    for k,n in (("X",c),("Y",rw)):
        if r[f"Axis{k}.DataSrc"]=="eRom" and int(r[f"Axis{k}.DataAddr"])>0 and n>1: ax[k]=(int(r[f"Axis{k}.DataAddr"]),n*esz(r[f"Axis{k}.DataOrg"]))
    return c,rw,d,ax
tot=0;withax=0;found1=0;foundexact=0;ambig=0;none=0;sizes=collections.Counter()
res=[]
for r in rows:
    c,rw,d,ax=info(r); tot+=1
    if not ax: continue
    withax+=1
    # assinatura = bytes do eixo mais longo (precisa ter variação)
    k=max(ax,key=lambda z:ax[z][1]); a,l=ax[k]; sig=F30[a:a+l]
    if len(set(sig))<3 or l<8: continue
    hits=[];p=I28.find(sig)
    while p!=-1 and len(hits)<5: hits.append(p); p=I28.find(sig,p+1)
    # verifica o outro eixo e o dado na mesma geometria relativa
    good=[]
    for h in hits:
        off=h-a; ok=True
        for kk,(aa,ll) in ax.items():
            if I28[aa+off:aa+off+ll]!=F30[aa:aa+ll]: ok=False
        if ok: good.append(h-a)
    res.append((r["Name"][:50],len(hits),len(good),good[:1]))
    if len(good)==1: foundexact+=1
    elif len(good)>1: ambig+=1
    elif not hits: none+=1
    else: found1+=1
print("mapas no CSV:",tot,"| com eixo na ROM:",withax,"| avaliados (eixo com variação):",len(res))
print("achados de forma unica (todos eixos batem, mesmo layout relativo):",foundexact)
print("ambiguos (>1 ocorrencia):",ambig,"| eixo achado mas layout relativo difere:",found1,"| eixo nao achado na 128i:",none)
offs=collections.Counter(g[3][0] for g in res if len(g[3])==1 and g[2]==1)
print("deslocamentos F30->128i mais comuns (nº de mapas):",[(hex(k&0xffffffff),v) for k,v in offs.most_common(8)])
