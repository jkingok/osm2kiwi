import os, sys, pathlib  # noqa: E401  kiwi-tools path bootstrap: makes every src/<area>/ importable, sets KIWI_WORK
_REPO = next(p for p in pathlib.Path(__file__).resolve().parents if (p / "pyproject.toml").is_file())
sys.path[:0] = [str(d) for d in sorted((_REPO / "src").iterdir()) if d.is_dir() and str(d) not in sys.path]
os.environ.setdefault("KIWI_WORK", str(_REPO.parent))  # work folder: inputs and outputs live outside the repo
import os; W=os.environ['KIWI_WORK']  # work folder (factory ISO, build/, release/)
import json
FAC=W+"/464210-2900 Aus 24 NZ 13.iso"; OUR=W+"/build/au/AU_R26_V04_disc5b.iso"
r=json.load(open('hash.json'))
ff,fo=open(FAC,'rb'),open(OUR,'rb')
def rd(f,l,n): f.seek(l*2048); return f.read(n)
def ranges(a,b):
    out=[]
    for i,(x,y) in enumerate(zip(a,b)):
        if x!=y:
            if out and out[-1][1]==i: out[-1][1]=i+1
            else: out.append([i,i+1])
    return out
res={}
for p,v in r.items():
    if p.startswith('/COVERAGE/') or p in ('/INDEXDAT.KWI','/VERSION.TXT'):
        a=rd(ff,v['fac_lba'],v['fac_size']); b=rd(fo,v['our_lba'],v['our_size'])
        rg=ranges(a,b)
        # BMP header: pixel data offset at 10
        info=''
        if p.endswith('.BMP'):
            po=int.from_bytes(a[10:14],'little'); pob=int.from_bytes(b[10:14],'little')
            info=f'pixoff {po} {pob} hdr_equal {a[:po]==b[:pob]} bpp {int.from_bytes(a[28:30],"little")} wh {int.from_bytes(a[18:22],"little")}x{int.from_bytes(a[22:26],"little")}'
            # pixel bytes equal count
            pa,pb=a[po:],b[pob:]; info+=f' pix_same {sum(1 for x,y in zip(pa,pb) if x==y)}/{len(pa)}'
        res[p]=dict(ranges=rg[:12],nranges=len(rg),info=info)
        print(p,len(rg),rg[:6],info)
json.dump(res,open('small.json','w'),indent=1)
