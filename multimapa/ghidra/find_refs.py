import re,sys,bisect
L=[l.rstrip("\n").split(" ",1) for l in open("f30_code.txt")]
pc=[int(a,16) for a,_ in L]; tx=[t for _,t in L]
re_movh=re.compile(r"^movh\.a (a\d+),#(0x[0-9a-f]+)$")
re_use=re.compile(r"^(lea|ld\.\w+|st\.\w+) (?:\w+,)?\[(a\d+)\](-?0x[0-9a-f]+)")
def refs_to(lo,hi):
    out=[]
    for i,t in enumerate(tx):
        m=re_movh.match(t)
        if not m: continue
        reg=m.group(1); h=(int(m.group(2),16)&0xffff)<<16
        for j in range(i+1,min(i+8,len(tx))):
            m3=re_use.match(tx[j])
            if m3 and m3.group(2)==reg:
                a=((h+int(m3.group(3),16))&0xffffffff)
                if lo<=a<hi: out.append((j,a))
            if re.match(r"^(mov\.a|movh\.a|ld\.a|lea) %s,"%reg,tx[j]) and not re_use.match(tx[j]): break
    return out
if __name__=="__main__":
    lo=int(sys.argv[1],16)|0x80000000; hi=int(sys.argv[2],16)|0x80000000
    for j,a in refs_to(lo,hi): print("pc=%08x  alvo=%08x  %s"%(pc[j],a,tx[j]))
