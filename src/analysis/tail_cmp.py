#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.13"
# dependencies = []
# ///
import os, sys, pathlib  # noqa: E401  kiwi-tools path bootstrap: makes every src/<area>/ importable, sets KIWI_WORK
_REPO = next(p for p in pathlib.Path(__file__).resolve().parents if (p / "pyproject.toml").is_file())
sys.path[:0] = [str(d) for d in sorted((_REPO / "src").iterdir()) if d.is_dir() and str(d) not in sys.path]
os.environ.setdefault("KIWI_WORK", str(_REPO.parent))  # work folder: inputs and outputs live outside the repo
import json,sys,struct,hashlib
def openf(prof,img,path):
    d=json.load(open(prof))
    for e in d['udf_tree']:
        if e['path']==path: fe=e['fe'];break
    return open(img,'rb'),(257+fe['ads'][0]['pos'])*2048,fe['info_len']
P=sys.argv[1]   # work folder holding the factory ISOs, with trailing /
discs={'old':('464210-2410_Aus_21_NZ_10.json','464210-2410 Aus 21 NZ 10.iso'),'new':('464210-2900_Aus_24_NZ_13.json','464210-2900 Aus 24 NZ 13.iso'),'v25':('V25_Modified.json','V25 Modified.iso')}
for k,(j,i) in discs.items():
    f,base,size=openf(j,P+i,'/ALLDATA.KWI')
    f.seek(base+2048);t=f.read(18*40)
    recs=[]
    for n in range(40):
        r=t[n*18:n*18+18]
        if r[:4]==b'\xff'*4: continue
        dsa,bs=struct.unpack('>IH',r[:6])
        if dsa: recs.append((n+1,dsa,bs))
    recs.sort(key=lambda x:x[1])
    out=[]
    for idx,(n,dsa,bs) in enumerate(recs):
        sec=dsa>>8; lo=dsa&0xff
        start=sec*2048
        end=(recs[idx+1][1]>>8)*2048 if idx+1<len(recs) else size
        if n==1: end=min(end,start+bs*2048)  # mgmt only
        f.seek(base+start); h=hashlib.sha1()
        rem=end-start
        while rem>0:
            b=f.read(min(rem,8<<20)); h.update(b); rem-=len(b)
        out.append(f'rec{n} sec={sec} lo={lo:#x} bs={bs} span={end-start} sha={h.hexdigest()[:12]}')
    print(k,size); print('  '+'\n  '.join(out))
