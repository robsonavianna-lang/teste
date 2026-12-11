import os
import sys,bisect
L=[l.rstrip("\n").split(" ",1) for l in open(os.environ.get("F30_CODE","f30_code.txt"))]
pc=[int(a,16) for a,_ in L]
lo=int(sys.argv[1],16); hi=int(sys.argv[2],16)
i=bisect.bisect_left(pc,lo)
while i<len(pc) and pc[i]<hi:
    print("%08x  %s"%(pc[i],L[i][1])); i+=1
