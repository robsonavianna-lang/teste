"""Resolve o endereco final de `lea aD,[aS]off` por propagacao de constantes para tras (TriCore, Ghidra linear dump)."""
import re,bisect,struct
re_movh=re.compile(r"^movh\.a (a\d+),#(0x[0-9a-f]+)$")
re_lea=re.compile(r"^lea (a\d+),\[(a\d+)\](-?0x[0-9a-f]+)$")
re_leaabs=re.compile(r"^lea (a\d+),(0x[0-9a-f]+)$")
re_lda9=re.compile(r"^ld\.a (a\d+),\[(a\d+)\](#?-?0x[0-9a-f]+)$")
re_wr=re.compile(r"^(?:mov\.a|movh\.a|lea|ld\.a|addsc\.a|add\.a|sub\.a|addih\.a|mov\.aa) (a\d+),")
re_wr2=re.compile(r"^(?:ld\.\w+|mov\.a|mfcr|ld\.a) (a\d+)")
CALLERSAVED={"a2","a3","a4","a5","a6","a7","a12","a13","a14","a15"}
class Prog:
    def __init__(s,codefile,binpath,base=0x80000000):
        L=[l.rstrip("\n").split(" ",1) for l in open(codefile)]
        s.pc=[int(a,16) for a,_ in L]; s.tx=[t for _,t in L]
        s.idx={p:i for i,p in enumerate(s.pc)}
        s.bin=open(binpath,"rb").read(); s.base=base
    def rd32(s,addr):
        o=addr-s.base
        return struct.unpack_from("<I",s.bin,o)[0] if 0<=o<len(s.bin)-3 else None
    def resolve_sym(s,i,reg,maxback=160):
        """como resolve(), mas devolve ('abs',valor) ou ('a9',off_do_ld.a + acumulado) ou None."""
        off=0
        for j in range(i-1,max(-1,i-maxback),-1):
            t=s.tx[j]
            m=re_movh.match(t)
            if m and m.group(1)==reg: return ("abs",(((int(m.group(2),16)&0xffff)<<16)+off)&0xffffffff)
            m=re_lea.match(t)
            if m and m.group(1)==reg:
                if m.group(2)==reg: off+=int(m.group(3),16); continue
                return None
            m=re_leaabs.match(t)
            if m and m.group(1)==reg: return ("abs",(int(m.group(2),16)+off)&0xffffffff)
            m=re_lda9.match(t)
            if m and m.group(1)==reg:
                return ("a9",int(m.group(3).replace("#",""),16),off) if m.group(2)=="a9" else None
            m=re_wr.match(t) or re_wr2.match(t)
            if m and m.group(1)==reg: return None
        return None
    def resolve(s,i,reg,a9=None,maxback=160):
        """valor constante do registrador de endereco `reg` antes da instrucao i, ou None."""
        off=0
        for j in range(i-1,max(-1,i-maxback),-1):
            t=s.tx[j]
            if t.startswith(("ret","call","calla","fcall")) and False: return None
            m=re_movh.match(t)
            if m and m.group(1)==reg: return ((int(m.group(2),16)&0xffff)<<16)+off & 0xffffffff
            m=re_lea.match(t)
            if m and m.group(1)==reg:
                o=int(m.group(3),16)
                if m.group(2)==reg: off+=o; continue
                return None  # depende de outro registrador (nao seguimos)
            m=re_leaabs.match(t)
            if m and m.group(1)==reg: return (int(m.group(2),16)+off)&0xffffffff
            m=re_lda9.match(t)
            if m and m.group(1)==reg:
                if a9 is not None and m.group(2)=="a9":
                    v=s.rd32(a9+int(m.group(3).replace("#",""),16))
                    return None if v is None else (v+off)&0xffffffff
                return None
            m=re_wr.match(t) or re_wr2.match(t)
            if m and m.group(1)==reg: return None
            if re.match(r"^(ret|jla?|ji|jli)\b",t) and j<i-1 and t.startswith("ret"): return None
        return None
