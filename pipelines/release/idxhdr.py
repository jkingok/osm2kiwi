import os, sys, pathlib  # noqa: E401  kiwi-tools path bootstrap: makes every src/<area>/ importable, sets KIWI_WORK
_REPO = next(p for p in pathlib.Path(__file__).resolve().parents if (p / "pyproject.toml").is_file())
sys.path[:0] = [str(d) for d in sorted((_REPO / "src").iterdir()) if d.is_dir() and str(d) not in sys.path]
os.environ.setdefault("KIWI_WORK", str(_REPO.parent))  # work folder: inputs and outputs live outside the repo
import os; W=os.environ['KIWI_WORK']  # work folder (factory ISO, build/, release/)
import json
FAC=W+"/464210-2900 Aus 24 NZ 13.iso"; OUR=W+"/build/au/AU_R26_V04_disc5b.iso"
r=json.load(open('hash.json')); ff,fo=open(FAC,'rb'),open(OUR,'rb')
def rd(f,l,n): f.seek(l*2048); return f.read(n)
W=16; out={}
for p,v in r.items():
    if not (p.startswith('/IDX/') or p=='/REGION.KWI') or v['fac_sha']==v['our_sha']: continue
    a=rd(ff,v['fac_lba'],min(v['fac_size'],1<<20)); b=rd(fo,v['our_lba'],min(v['our_size'],1<<20))
    S=set()
    for i in range(0,len(a)-W+1):
        w=a[i:i+W]
        if len(set(w))>=6: S.add(w)
    hits=[i for i in range(0,len(b)-W+1) if b[i:i+W] in S]
    # merge
    rg=[]
    for i in hits:
        if rg and i<=rg[-1][1]: rg[-1][1]=i+W
        else: rg.append([i,i+W])
    pre=0
    for x,y in zip(a,b):
        if x!=y: break
        pre+=1
    out[p]=dict(common_prefix=pre,shared16_ranges=len(rg),shared_bytes=sum(e-s for s,e in rg),first=rg[:5])
    print(p,pre,len(rg),sum(e-s for s,e in rg),rg[:5])
json.dump(out,open('idxhdr.json','w'),indent=1)
