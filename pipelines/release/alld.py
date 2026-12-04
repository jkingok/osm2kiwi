import os, sys, pathlib  # noqa: E401  kiwi-tools path bootstrap: makes every src/<area>/ importable, sets KIWI_WORK
_REPO = next(p for p in pathlib.Path(__file__).resolve().parents if (p / "pyproject.toml").is_file())
sys.path[:0] = [str(d) for d in sorted((_REPO / "src").iterdir()) if d.is_dir() and str(d) not in sys.path]
os.environ.setdefault("KIWI_WORK", str(_REPO.parent))  # work folder: inputs and outputs live outside the repo
import os; W=os.environ['KIWI_WORK']  # work folder (factory ISO, build/, release/)
import sys,hashlib,struct,json
sys.path.insert(0,W+'/kiwi-tools')
from kiwi_levels import Alldata,U2,U4,dsa
FAC=W+"/464210-2900 Aus 24 NZ 13.iso"; OUR=W+"/build/au/AU_R26_V04_disc5b.iso"
class A(Alldata):
    def __init__(s,iso,lba,size): s.off=lba*2048; s.size=size; Alldata.__init__(s,iso)
    def read(s,o,n): s.f.seek(s.off+o); return s.f.read(n)
F=A(FAC,166843,1122191168); O=A(OUR,166843,1141051392)
def recs(X):
    h=X.read(0,4096); r={}
    for i in range(40):
        o=2048+18*i; v=U4(h,o)
        if v not in (0,0xffffffff): r[i+1]=(dsa(v),U2(h,o+4)*32, h[o:o+18].hex())
    return r
rf,ro=recs(F),recs(O)
for k in sorted(set(rf)|set(ro)): print('rec',k,rf.get(k),ro.get(k))
def ranges(a,b,base=0):
    out=[];cur=None
    for i,(x,y) in enumerate(zip(a,b)):
        if x!=y:
            if cur and i==cur[1]: cur[1]=i+1
            else:
                cur=[i,i+1]; out.append(cur)
    return [(base+s,base+e) for s,e in out]
hf,ho=F.read(0,4096),O.read(0,4096)
print('head ranges',ranges(hf,ho))
print('base',F.base,O.base)
pf,po=F.read(4096,F.base-4096),O.read(4096,O.base-4096)
print('pre equal',pf==po,len(pf),len(po), ranges(pf,po,4096)[:20])
fs=rf[1][1]; ff,fo=F.read(F.base,fs),O.read(O.base,ro[1][1])
rr=ranges(ff,fo,F.base); print('frame size',fs,ro[1][1],'diff ranges',len(rr),'diff bytes',sum(e-s for s,e in rr))
# tail
tl_f=rf[4][0]; tl_o=ro[4][0]
def h(X,a,b):
    H=hashlib.sha256();p=a
    while p<b:
        n=min(1<<26,b-p); H.update(X.read(p,n)); p+=n
    return H.hexdigest()
print('tail fac',tl_f,F.size,F.size-tl_f, h(F,tl_f,F.size))
print('tail our',tl_o,O.size,O.size-tl_o, h(O,tl_o,O.size))
print('shift',tl_o-tl_f)
json.dump(dict(rf={k:v[:2] for k,v in rf.items()},ro={k:v[:2] for k,v in ro.items()},head=ranges(hf,ho),framebytes=sum(e-s for s,e in rr),fs=fs,base=F.base),open('alld.json','w'))
