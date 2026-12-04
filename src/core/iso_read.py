#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.13"
# dependencies = []
# ///
"""Minimal ISO9660 reader (no deps) - list & extract from KIWI DVD bridge images."""
import os, sys, pathlib  # noqa: E401  kiwi-tools path bootstrap: makes every src/<area>/ importable, sets KIWI_WORK
_REPO = next(p for p in pathlib.Path(__file__).resolve().parents if (p / "pyproject.toml").is_file())
sys.path[:0] = [str(d) for d in sorted((_REPO / "src").iterdir()) if d.is_dir() and str(d) not in sys.path]
os.environ.setdefault("KIWI_WORK", str(_REPO.parent))  # work folder: inputs and outputs live outside the repo
import struct, sys
SS=2048
def _u32le(b,o): return struct.unpack_from("<I",b,o)[0]
def _u16le(b,o): return struct.unpack_from("<H",b,o)[0]
class ISO:
    def __init__(s,path):
        s.f=open(path,"rb"); s.f.seek(16*SS); pvd=s.f.read(SS)
        assert pvd[1:6]==b'CD001' and pvd[0]==1, "no ISO9660 PVD"
        s.root=pvd[156:156+34]   # root directory record
    def _recs(s,lba,length):
        s.f.seek(lba*SS); data=s.f.read(((length+SS-1)//SS)*SS)
        o=0; out=[]
        while o<length:
            rl=data[o]
            if rl==0:
                o=((o//SS)+1)*SS; continue
            ext=_u32le(data,o+2); dl=_u32le(data,o+10); fl=data[o+25]; nl=data[o+32]
            name=data[o+33:o+33+nl]
            out.append((name,ext,dl,fl)); o+=rl
        return out
    def walk(s,rec=None,path=""):
        rec=rec or s.root; lba=_u32le(rec,2); dl=_u32le(rec,10)
        for name,ext,length,fl in s._recs(lba,dl):
            if name in (b'\x00',b'\x01'): continue
            nm=name.decode('latin-1').split(';')[0]; cp=path+"/"+nm
            if fl&2:
                yield cp,None,True
                yield from s.walk(struct.pack("<xxI xxxxxx I",ext,length)+b'\x00'*18 if False else _mk(ext,length),cp)
            else:
                yield cp,length,False
    def extract(s,lba,length,out=None):
        s.f.seek(lba*SS); 
        if out:
            with open(out,"wb") as w:
                left=length
                while left>0:
                    c=s.f.read(min(1<<20,((left+SS-1)//SS)*SS)); w.write(c[:left]); left-=len(c[:left])
            return length
        return s.f.read(length)
    def find(s,target):  # returns (lba,length) for a path like /REGION.KWI
        parts=[p for p in target.strip("/").split("/") if p]
        rec=s.root
        for i,part in enumerate(parts):
            lba=_u32le(rec,2); dl=_u32le(rec,10); found=None
            for name,ext,length,fl in s._recs(lba,dl):
                nm=name.decode('latin-1').split(';')[0]
                if nm.upper()==part.upper(): found=(ext,length,fl); break
            if not found: return None
            if i==len(parts)-1: return found[0],found[1]
            rec=_mk(found[0],found[1])
        return None
def _mk(ext,length):  # minimal fake dir record for recursion
    r=bytearray(34); struct.pack_into("<I",r,2,ext); struct.pack_into("<I",r,10,length); return bytes(r)

if __name__=="__main__":
    iso=ISO(sys.argv[1])
    for path,size,isdir in iso.walk():
        print(("[D] "+path) if isdir else f"    {path}  ({size:,} B)")
