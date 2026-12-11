import os
import struct,sys
d=open(os.environ.get("F30_BIN","BMW_320_F30_2015_POPS_SPORT.bin"),'rb').read()
u=lambda o: struct.unpack_from('<I',d,o)[0]
ents=[]
o=0x30000
while o<0x60000:
    if u(o+4)==0x8002e8d6 and u(o+12)==0x0000ffff and 0xd0000000<=u(o+0x10)<0xd0020000:
        ents.append(o); o+=0x28
    else: o+=4
def parse(e):
    bi=u(e+0x14)
    return dict(off=e,dest=u(e+0x10),flags=bi&0xff,start=(bi>>8)&0xff,len=(bi>>16)&0xff,x=(bi>>24)&0xff,
                ptrA=u(e),fv=u(e+8),f18=u(e+0x18),f1c=u(e+0x1c),f20=u(e+0x20))
E=[parse(e) for e in ents]
# grupos: terminam em entrada CRC (flags=08,start=0,len=8)
groups=[];cur=[]
for s in E:
    cur.append(s)
    if s['flags']==0x08 and s['start']==0 and s['len']==8:
        groups.append(cur);cur=[]
if cur: groups.append(cur)
if __name__=="__main__":
    print(len(E),"sinais",len(groups),"grupos")
    for gi,g in enumerate(groups):
        print("--- grupo %d (offset %06x, %d sinais)"%(gi,g[0]['off'],len(g)))
        for s in g:
            print("    bit%3d len%2d  fl=%02x  dest=%08x"%(s['start'],s['len'],s['flags'],s['dest']))
