#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.13"
# dependencies = []
# ///
import os, sys, pathlib  # noqa: E401  kiwi-tools path bootstrap: makes every src/<area>/ importable, sets KIWI_WORK
_REPO = next(p for p in pathlib.Path(__file__).resolve().parents if (p / "pyproject.toml").is_file())
sys.path[:0] = [str(d) for d in sorted((_REPO / "src").iterdir()) if d.is_dir() and str(d) not in sys.path]
os.environ.setdefault("KIWI_WORK", str(_REPO.parent))  # work folder: inputs and outputs live outside the repo
import json,sys,hashlib
def openf(prof,img):
    d=json.load(open(prof))
    for e in d['udf_tree']:
        if e['path']=='/ALLDATA.KWI': fe=e['fe'];break
    return open(img,'rb'),(257+fe['ads'][0]['pos'])*2048
P=sys.argv[1]
A=openf('464210-2410_Aus_21_NZ_10.json',P+'464210-2410 Aus 21 NZ 10.iso')
B=openf('464210-2900_Aus_24_NZ_13.json',P+'464210-2900 Aus 24 NZ 13.iso')
C=openf('V25_Modified.json',P+'V25 Modified.iso')
def rd(X,sec,n): X[0].seek(X[1]+sec*2048); return X[0].read(n)
for name,sa,sb,sc,span in [('rec4',255337,279403,262014,10240),('rec6',255343,279408,262019,681984),('rec7',255676,279742,262353,549210112),('rec21',523845,547911,530522,63488),('rec27',523877,547942,530553,4896)]:
    a=rd(A,sa,min(span,1<<16)); b=rd(B,sb,min(span,1<<16)); c=rd(C,sc,min(span,1<<16))
    same_ab=sum(x==y for x,y in zip(a,b))/len(a); same_bc=sum(x==y for x,y in zip(b,c))/len(b)
    print(name,'first64K bytes equal old/new %.3f new/v25 %.3f'%(same_ab,same_bc), a[:32].hex())
    if span<=1<<21:
        print('   full sha old/new/v25', hashlib.sha1(rd(A,sa,span)).hexdigest()[:10],hashlib.sha1(rd(B,sb,span)).hexdigest()[:10],hashlib.sha1(rd(C,sc,span)).hexdigest()[:10])
# rec7 full compare in chunks
eq=0;tot=0;ec=0
for off in range(0,549210112,8<<20):
    n=min(8<<20,549210112-off)
    a=rd(A,255676+off//2048,n); b=rd(B,279742+off//2048,n); c=rd(C,262353+off//2048,n)
    eq+= a==b; ec+= b==c; tot+=1
print('rec7 8MB chunks equal old/new',eq,'/',tot,' new/v25',ec)
