#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.13"
# dependencies = ["shapely==2.2.0"]
# ///
"""nav_ids.py A.json.gz B.json.gz - compare navigable link IDs (per parcel) in two L0 road outputs."""
import os, sys, pathlib  # noqa: E401  kiwi-tools path bootstrap: makes every src/<area>/ importable, sets KIWI_WORK
_REPO = next(p for p in pathlib.Path(__file__).resolve().parents if (p / "pyproject.toml").is_file())
sys.path[:0] = [str(d) for d in sorted((_REPO / "src").iterdir()) if d.is_dir() and str(d) not in sys.path]
os.environ.setdefault("KIWI_WORK", str(_REPO.parent))  # work folder: inputs and outputs live outside the repo
import sys, json, gzip, base64
from verify_l0_roads import decode
def ids(path):
    out = set()
    for k, v in json.load(gzip.open(path, 'rt')).items():
        if not v['road']: continue
        _, mls = decode(base64.b64decode(v['road']))
        for L in mls.values():
            for ml in L:
                if not ml['attr'] & 0x80: continue
                cur = ml['A']
                for n in ml['nodes'][:-1]:
                    if n['diff'] is not None: cur = ml['A'] + n['diff']
                    out.add((k, cur))
    return out
a, b = ids(sys.argv[1]), ids(sys.argv[2])
print('nav (parcel, link) A %d B %d, only A %d, only B %d' % (len(a), len(b), len(a - b), len(b - a)))
print('distinct links A %d B %d lost %d' % (len({x[1] for x in a}), len({x[1] for x in b}), len({x[1] for x in a} - {x[1] for x in b})))
