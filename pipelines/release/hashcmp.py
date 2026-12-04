import os, sys, pathlib  # noqa: E401  kiwi-tools path bootstrap: makes every src/<area>/ importable, sets KIWI_WORK
_REPO = next(p for p in pathlib.Path(__file__).resolve().parents if (p / "pyproject.toml").is_file())
sys.path[:0] = [str(d) for d in sorted((_REPO / "src").iterdir()) if d.is_dir() and str(d) not in sys.path]
os.environ.setdefault("KIWI_WORK", str(_REPO.parent))  # work folder: inputs and outputs live outside the repo
import os; W=os.environ['KIWI_WORK']  # work folder (factory ISO, build/, release/)
import hashlib,json,sys
FAC=W+"/464210-2900 Aus 24 NZ 13.iso"; OUR=W+"/build/au/AU_R26_V04_disc5b.iso"
def load(t): return {l.split('\t')[0]:(int(l.split('\t')[1]),int(l.split('\t')[2])) for l in open(t).read().split('\n') if l}
fa,ou=load('fac.tsv'),load('ours.tsv')
ff,fo=open(FAC,'rb'),open(OUR,'rb')
res={}
for p in ou:
    (la,sa),(lb,sb)=fa[p],ou[p]
    ff.seek(la*2048); fo.seek(lb*2048)
    ha,hb=hashlib.sha256(),hashlib.sha256()
    n=max(sa,sb); off=0; same=0; cmpn=min(sa,sb); ranges=[]; cur=None
    CH=1<<24
    while off<n:
        a=ff.read(min(CH,max(0,sa-off))) if off<sa else b''
        b=fo.read(min(CH,max(0,sb-off))) if off<sb else b''
        ha.update(a); hb.update(b)
        m=min(len(a),len(b))
        if a[:m]==b[:m]: same+=m
        else:
            # count equal bytes in chunk quickly via sub-blocks of 4096
            for i in range(0,m,4096):
                x,y=a[i:i+4096],b[i:i+4096]
                if x==y: same+=len(x)
                else: same+=sum(1 for u,v in zip(x,y) if u==v)
        off+=CH
    res[p]=dict(fac_lba=la,fac_size=sa,our_lba=lb,our_size=sb,fac_sha=ha.hexdigest(),our_sha=hb.hexdigest(),same_bytes_prefixaligned=same)
    print(p,sa,sb,ha.hexdigest()==hb.hexdigest(),same,file=sys.stderr)
json.dump(res,open('hash.json','w'),indent=1)
