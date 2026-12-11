import os
import pickle,sys,collections
pc,tx,acc=pickle.load(open(os.environ.get("F30_PKL","ramidx.pkl"),"rb"))
def show(addr,ctx=0):
    L=acc.get(addr,[])
    print("== 0x%08x : %d acessos (R=%d W=%d)"%(addr,len(L),sum(1 for x in L if x[1]=='R'),sum(1 for x in L if x[1]=='W')))
    byf=collections.OrderedDict()
    for i,k,s in L:
        print("  %08x %s%d  %s"%(pc[i],k,s,tx[i]))
if __name__=="__main__":
    for a in sys.argv[1:]: show(int(a,16))
