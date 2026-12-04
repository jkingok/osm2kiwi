import os, sys, pathlib  # noqa: E401  kiwi-tools path bootstrap: makes every src/<area>/ importable, sets KIWI_WORK
_REPO = next(p for p in pathlib.Path(__file__).resolve().parents if (p / "pyproject.toml").is_file())
sys.path[:0] = [str(d) for d in sorted((_REPO / "src").iterdir()) if d.is_dir() and str(d) not in sys.path]
os.environ.setdefault("KIWI_WORK", str(_REPO.parent))  # work folder: inputs and outputs live outside the repo
exec(open('alld.py').read().split("rf,ro=recs")[0])
import hashlib,json
def h(X,a,b):
    H=hashlib.sha256();p=a
    while p<b:
        n=min(1<<26,b-p); H.update(X.read(p,n)); p+=n
    return H.hexdigest()
fs=24736; base=6144
ff,fo=F.read(base,fs),O.read(base,fs)
lv_end=30+O.n_levels*O.lvl_size; bs_end=lv_end+O.n_bs*O.bs_size
print('levels',O.n_levels,O.lvl_size,'bs',O.n_bs,O.bs_size,'lv_end',lv_end,'bs_end',bs_end,'hdr',O.hdr_size)
rg=[]
for i,(x,y) in enumerate(zip(ff,fo)):
    if x!=y:
        if rg and rg[-1][1]==i: rg[-1][1]=i+1
        else: rg.append([i,i+1])
cat={'frame_header':0,'level_records':0,'block_set_records':0,'block_tables':0}
rows=[]
for s,e in rg:
    k='frame_header' if s<30 else 'level_records' if s<lv_end else 'block_set_records' if s<bs_end else 'block_tables'
    cat[k]+=e-s; rows.append((base+s,base+e,e-s,k))
print(cat)
segs={}
segs['head_0_4096']=(h(F,0,4096),h(O,0,4096))
segs['rec30_4096_6144']=(h(F,4096,6144),h(O,4096,6144))
segs['frame_6144_30880']=(h(F,6144,30880),h(O,6144,30880))
print(segs)
# our PMI region and parcel region hashes
segs['our_pmis_30880_20834144']=(None,h(O,30880,20834144))
segs['our_parcels_20834144_591078048']=(None,h(O,20834144,591078048))
segs['fac_parcels_and_pmis_30880_572218016']=(h(F,30880,572218016),None)
segs['our_pad_1141051200_1141051392']=(None,h(O,1141051200,1141051392))
json.dump(dict(segs=segs,frame_rows=rows,cat=cat),open('seg.json','w'))
