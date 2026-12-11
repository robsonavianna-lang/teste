import os
import pickle,sys,re,collections
pc,tx,acc=pickle.load(open(os.environ.get("F30_PKL","ramidx.pkl"),"rb"))
def bit_readers(addr,bit):
    out=[]
    for i,k,s in acc.get(addr,[]):
        if k!='R' or s!=1: continue
        m=re.match(r"^ld\.\w+ (d\d+),",tx[i])
        if not m: continue
        d=m.group(1)
        for j in range(i+1,min(i+6,len(tx))):
            t=tx[j]
            if re.match(r"^(jz|jnz)\.t %s,#0x%x,"%(d,bit),t) or re.match(r"^extr(\.u)? \w+,%s,#0x%x,#0x1"%(d,bit),t) or (re.match(r"^and \w+,%s,#0x%x$"%(d,1<<bit),t) or re.match(r"^and %s,#0x%x$"%(d,1<<bit),t)):
                out.append((i,j,t)); break
            if re.match(r"^(ld|mov|extr)\S* %s,"%d,t) : break
    return out
if __name__=="__main__":
    a=int(sys.argv[1],16); b=int(sys.argv[2])
    for i,j,t in bit_readers(a,b): print("%08x  %s   -> %08x %s"%(pc[i],tx[i],pc[j],t))
