#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.13"
# dependencies = []
# ///
"""List files of a UDF-bridge image from an iso_profile.py JSON and hash their contents.
usage: iso_files.py PROFILE.json IMAGE.iso OUT.tsv [--nohash]"""
import os, sys, pathlib  # noqa: E401  kiwi-tools path bootstrap: makes every src/<area>/ importable, sets KIWI_WORK
_REPO = next(p for p in pathlib.Path(__file__).resolve().parents if (p / "pyproject.toml").is_file())
sys.path[:0] = [str(d) for d in sorted((_REPO / "src").iterdir()) if d.is_dir() and str(d) not in sys.path]
os.environ.setdefault("KIWI_WORK", str(_REPO.parent))  # work folder: inputs and outputs live outside the repo
import json, sys, hashlib
SS=2048
prof, img, out = sys.argv[1:4]; nohash='--nohash' in sys.argv
d=json.load(open(prof))
pstart=None
for v in d['udf_vds']['main']:
    if v.get('kind')=='PD': pstart=v.get('start') or v.get('part_start') or v.get('starting_location')
if pstart is None:
    pstart=d['fsd']['lba']
f=open(img,'rb')
rows=[]
for e in d['udf_tree']:
    fe=e['fe']
    if fe['icb']['ftype']!=5: continue
    h=hashlib.sha1(); first=None; n=fe['info_len']
    for ad in fe['ads']:
        lba=pstart+ad['pos']; first=first if first is not None else lba
        if nohash: continue
        f.seek(lba*SS); rem=min(ad['len'],n)
        while rem>0:
            b=f.read(min(rem,8<<20)); h.update(b); rem-=len(b)
        n-=ad['len']
    m=fe['mtime']
    rows.append((e['path'],fe['info_len'],first,'%04d-%02d-%02d %02d:%02d:%02d'%(m['y'],m['mo'],m['d'],m['h'],m['mi'],m['s']),'' if nohash else h.hexdigest()))
with open(out,'w') as o:
    o.write('path\tsize\tlba\tmtime\tsha1\n')
    for r in rows: o.write('\t'.join(map(str,r))+'\n')
print(len(rows),'files; pstart',pstart)
