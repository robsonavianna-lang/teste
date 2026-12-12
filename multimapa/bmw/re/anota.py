import sys,re,bisect
A0=0xD0009800
L=[l.rstrip("\n").split(" ",1) for l in open("f30_code.txt")]
pc=[int(a,16) for a,_ in L]; tx=[t for _,t in L]
lo=int(sys.argv[1],16); hi=int(sys.argv[2],16)
i=bisect.bisect_left(pc,lo); regs={}
while i<len(pc) and pc[i]<hi:
    t=tx[i]; note=""
    m=re.match(r"^movh\.a (a\d+),#(0x[0-9a-f]+)$",t)
    if m: regs[m.group(1)]=int(m.group(2),16)<<16
    else:
        m=re.match(r"^lea (a\d+),\[(a\d+)\](-?0x[0-9a-f]+)$",t)
        if m:
            b=A0 if m.group(2)=="a0" else regs.get(m.group(2))
            if b is not None: regs[m.group(1)]=(b+int(m.group(3),16))&0xffffffff; note="-> %08x"%regs[m.group(1)]
            else: regs.pop(m.group(1),None)
        else:
            m=re.search(r"\[(a\d+)\]#?(-?0x[0-9a-f]+)?",t)
            if m:
                b=A0 if m.group(1)=="a0" else regs.get(m.group(1))
                if b is not None: note="@ %08x"%((b+int(m.group(2) or "0",16))&0xffffffff)
            m2=re.match(r"^\S+ (a\d+)",t)
            if m2 and not t.startswith(("st.","lea")): regs.pop(m2.group(1),None)
    if re.match(r"^(ret|j |ji)",t): regs.clear()
    print("%08x  %-40s %s"%(pc[i],t,note)); i+=1
