import os, sys, pathlib  # noqa: E401  kiwi-tools path bootstrap: makes every src/<area>/ importable, sets KIWI_WORK
_REPO = next(p for p in pathlib.Path(__file__).resolve().parents if (p / "pyproject.toml").is_file())
sys.path[:0] = [str(d) for d in sorted((_REPO / "src").iterdir()) if d.is_dir() and str(d) not in sys.path]
os.environ.setdefault("KIWI_WORK", str(_REPO.parent))  # work folder: inputs and outputs live outside the repo
exec(open('alld.py').read().split("rf,ro=recs")[0])
import collections
ffz=[0]
o0=30+O.n_levels*O.lvl_size
tot=eq=nonaddr_tot=nonaddr_eq=0; n=0; minoff=1<<62; maxend=0; same_type=0; nf=0
parcel_min=1<<62; parcel_max=0
for j in range(O.n_bs):
    bo=o0+j*O.bs_size
    to,tso=U4(O.frame,bo+2),U4(O.frame,bo+6)
    tf,tsf=U4(F.frame,bo+2),U4(F.frame,bo+6)
    if to==0xffffffff or tso==0: continue
    for b in range(tso*2//6):
        be=to*2+b*6; pa,psz=U4(O.frame,be),U2(O.frame,be+4)
        if pa==0xffffffff or psz==0: continue
        po=O.read(dsa(pa),psz*32); n+=1; minoff=min(minoff,dsa(pa)); maxend=max(maxend,dsa(pa)+psz*32)
        bef=tf*2+b*6; fa,fsz=U4(F.frame,bef),U2(F.frame,bef+4)
        if fa==0xffffffff: nf+=1; continue
        pf=F.read(dsa(fa),fsz*32)
        tot+=len(po); e=[x for x,y in zip(po,pf) if x==y]; eq+=len(e); ffz[0]+=sum(1 for x in e if x in (0,255))
        if po[:2]==pf[:2]: same_type+=1
print('PMIs',n,'span',minoff,maxend,'bytes total',tot,'equal to factory PMI',eq,'type word same',same_type,'no factory pmi',nf)
print('equal bytes that are 00/ff', ffz[0])
