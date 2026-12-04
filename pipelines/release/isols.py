#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.13"
# dependencies = []
# ///
import os, sys, pathlib  # noqa: E401  kiwi-tools path bootstrap: makes every src/<area>/ importable, sets KIWI_WORK
_REPO = next(p for p in pathlib.Path(__file__).resolve().parents if (p / "pyproject.toml").is_file())
sys.path[:0] = [str(d) for d in sorted((_REPO / "src").iterdir()) if d.is_dir() and str(d) not in sys.path]
os.environ.setdefault("KIWI_WORK", str(_REPO.parent))  # work folder: inputs and outputs live outside the repo
import sys,struct,json
def ls(p):
    f=open(p,'rb')
    def rd(l,n=1): f.seek(l*2048); return f.read(n*2048)
    pvd=rd(16); root=pvd[156:156+34]
    out=[]
    def walk(rec,path):
        lba=struct.unpack('<I',rec[2:6])[0]; size=struct.unpack('<I',rec[10:14])[0]
        d=rd(lba,(size+2047)//2048); i=0
        while i<size:
            l=d[i]
            if l==0: i=(i//2048+1)*2048; continue
            r=d[i:i+l]; nl=r[32]; name=r[33:33+nl]
            if name not in (b'\x00',b'\x01'):
                n=name.decode().split(';')[0]
                if r[25]&2: walk(r,path+'/'+n)
                else: out.append((path+'/'+n,struct.unpack('<I',r[2:6])[0],struct.unpack('<I',r[10:14])[0]))
            i+=l
    walk(root,'')
    return out
if __name__=='__main__':
    for x in ls(sys.argv[1]): print('\t'.join(map(str,x)))
