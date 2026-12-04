#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.13"
# dependencies = []
# ///
import os, sys, pathlib  # noqa: E401  kiwi-tools path bootstrap: makes every src/<area>/ importable, sets KIWI_WORK
_REPO = next(p for p in pathlib.Path(__file__).resolve().parents if (p / "pyproject.toml").is_file())
sys.path[:0] = [str(d) for d in sorted((_REPO / "src").iterdir()) if d.is_dir() and str(d) not in sys.path]
os.environ.setdefault("KIWI_WORK", str(_REPO.parent))  # work folder: inputs and outputs live outside the repo
import sys,collections; import os; sys.path.insert(0,os.path.join(os.environ['KIWI_WORK'],'kiwi-tools'))  # needs l0.py from the analysis scratch dir on sys.path (not in the repo)
from l0 import *
from kiwi_route import Region, linkcosts
ad,rg=sys.argv[1:3]
R=Region(rg); li=[i for i,L in enumerate(R.levels) if L['level']==2][0]
ids=collections.defaultdict(set); allids=set()
for r in R.by_level(li):
    F=R.frame(r)
    if F is None: continue
    for x in linkcosts(F)['recs']:
        for i in range(x['link_id'],x['link_id_end']+1): ids[r['num']].add(i); allids.add(i)
X=A(ad); c=collections.Counter(); seen=set(); bad=[]
for p in X.parcels({0}):
    o=p['off']
    if o in seen: continue
    seen.add(o); d=X.read(o,p['size']); nreg=U2(d,34); regs=[U2(d,38+4*i) for i in range(nreg)]
    fm=36+4*nreg; ro,rs=U4(d,fm),U2(d,fm+4)*2
    c['L0 parcels nreg=%d'%min(nreg,3)]+=1
    if ro==0xffffffff: continue
    c['road parcels nreg=%d'%min(nreg,3)]+=1
    rp,mls=decode(d[ro*2:ro*2+rs])
    for L in mls.values():
        for m in L:
            if m['attr']&0x90!=0x90: continue
            c['RP MLs']+=1
            if m['A'] not in allids: c['RP ML link not in REGION']+=1
            elif regs and m['A'] in ids[regs[0]]: c['RP ML in the first region']+=1
            else:
                c['RP ML NOT in the first region']+=1
                if len(bad)<6: bad.append((X.slot_box(p),regs,m['A']))
for k in sorted(c): print(' ',k,c[k])
print(bad)
