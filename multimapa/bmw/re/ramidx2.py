import os
# indice de acessos a RAM a partir da desmontagem linear (f30_code.txt)
import re,collections,pickle,sys
A0=0xD0009800
P=os.environ.get("F30_CODE","f30_code.txt")
L=[l.rstrip("\n").split(" ",1) for l in open(P)]
pc=[int(a,16) for a,_ in L]; tx=[t for _,t in L]
re_movh=re.compile(r"^movh\.a (a\d+),#(0x[0-9a-f]+)$")
re_lea=re.compile(r"^lea (a\d+),\[(a\d+)\](-?0x[0-9a-f]+)$")
re_mem=re.compile(r"^(ld|st)\.(\w+) (.*)$")
re_memop=re.compile(r"\[(a\d+)\]#?(-?0x[0-9a-f]+)?")
re_abs=re.compile(r"(0xd0[0-9a-f]{6})")
SZ={'b':1,'bu':1,'h':2,'hu':2,'w':4,'a':4,'d':8,'q':2}
acc=collections.defaultdict(list)   # addr -> [(idx,'R'/'W',size)]
def wr_areg(t):
    # registrador de endereco escrito por esta instrucao (aproximado)
    m=re.match(r"^(mov\.a|movh\.a|lea|ld\.a|addsc\.a|add\.a|sub\.a|addih\.a) (a\d+)",t)
    if m: return m.group(2)
    m=re.match(r"^(ld\.\w+) (a\d+),",t)
    if m: return m.group(2)
    return None
regs={}
for i,t in enumerate(tx):
    # fim de bloco: limpa
    if re.match(r"^(ret|j|ji|jl|jla|jli|fcall)\b",t):
        regs.clear(); continue
    if re.match(r"^(call|calla|calli)\b",t):          # contexto superior (a10..a15) sobrevive ao call
        regs={k:v for k,v in regs.items() if int(k[1:])>=10}; continue
    m=re_movh.match(t)
    if m:
        regs[m.group(1)]=((int(m.group(2),16)&0xffff)<<16,i); continue
    m=re_lea.match(t)
    if m:
        d,s,o=m.group(1),m.group(2),int(m.group(3),16)
        if s=="a0": regs[d]=((A0+o)&0xffffffff,i)
        elif s in regs: regs[d]=(((regs[s][0]+o)&0xffffffff),i)
        else: regs.pop(d,None)
        continue
    m=re_mem.match(t)
    if m:
        kind='R' if m.group(1)=='ld' else 'W'
        size=SZ.get(m.group(2),4)
        body=m.group(3)
        a=re_abs.search(body)
        if a and '[' not in body.split(',')[0 if kind=='W' else -1]:
            acc[int(a.group(1),16)].append((i,kind,size))
        mo=re_memop.search(body)
        if mo:
            r=mo.group(1); off=int(mo.group(2).replace('#',''),16) if mo.group(2) else 0
            if r=="a0": acc[(A0+off)&0xffffffff].append((i,kind,size))
            elif r in regs:
                ad=(regs[r][0]+off)&0xffffffff
                if 0xD0000000<=ad<0xD0020000: acc[ad].append((i,kind,size))
        w=wr_areg(t)
        if w and w in regs and not t.startswith("lea"): regs.pop(w,None)
        continue
    w=wr_areg(t)
    if w: regs.pop(w,None)
pickle.dump((pc,tx,dict(acc)),open(os.environ.get("F30_OUT","ramidx2.pkl"),"wb"))
print(len(acc),"enderecos RAM com acesso")
