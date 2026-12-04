#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.13"
# dependencies = ["shapely==2.2.0"]
# ///
"""l0_split.py BOXES_L0.json OUTDIR STEP_DEG - split the L0 job into geographic regions so each
osm_levels run only loads its own features (national L0 needs >13 GB in one process).
Writes OUTDIR/rNNN/{boxes.json,features.pkl,l0extra.pkl} + symlinks to land/border."""
import os, sys, pathlib  # noqa: E401  kiwi-tools path bootstrap: makes every src/<area>/ importable, sets KIWI_WORK
_REPO = next(p for p in pathlib.Path(__file__).resolve().parents if (p / "pyproject.toml").is_file())
sys.path[:0] = [str(d) for d in sorted((_REPO / "src").iterdir()) if d.is_dir() and str(d) not in sys.path]
os.environ.setdefault("KIWI_WORK", str(_REPO.parent))  # work folder: inputs and outputs live outside the repo
import json, pickle, sys, os, math, collections, gc
from shapely.geometry import box as sbox
boxes = json.load(open(sys.argv[1])); out = sys.argv[2]; step = float(sys.argv[3])
groups = collections.defaultdict(list)
for b in boxes:
    x0, y0, x1, y1 = b['box']; groups[(math.floor((x0 + x1) / 2 / step), math.floor((y0 + y1) / 2 / step))].append(b)
regs = {}
for i, (k, bs) in enumerate(sorted(groups.items())):
    d = os.path.join(out, 'r%03d' % i); os.makedirs(d, exist_ok=True)
    bb = (min(b['box'][0] for b in bs) - .01, min(b['box'][1] for b in bs) - .01,
          max(b['box'][2] for b in bs) + .01, max(b['box'][3] for b in bs) + .01)
    regs[d] = bb; json.dump(bs, open(os.path.join(d, 'boxes.json'), 'w'))
    for f in ('wa_land.pkl', 'au_border.pkl'):
        if not os.path.exists(os.path.join(d, f)): os.symlink(os.path.abspath(f), os.path.join(d, f))
print(len(regs), 'regions', sorted(len(v) for v in groups.values()))
def inside(c, bb):
    return any(bb[0] <= x <= bb[2] and bb[1] <= y <= bb[3] for x, y in (c[0], c[-1], c[len(c) // 2]))
from shapely.geometry import LineString
from shapely.strtree import STRtree
F = pickle.load(open('features.pkl', 'rb'))
RL = [LineString(r['c']) if len(r['c']) > 1 else None for r in F['roads']]
ri = [i for i, g in enumerate(RL) if g is not None]; RT = STRtree([RL[i] for i in ri])
AT = STRtree([a['geom'] for a in F['areas']])
FL = [(r, LineString(r['c'])) for r in F['ferries'] if len(r['c']) > 1]
for d, bb in regs.items():
    B = sbox(*bb)
    sub = dict(state=F['state'],
               roads=[F['roads'][ri[j]] for j in sorted(RT.query(B, predicate='intersects'))],
               ferries=[r for r, g in FL if g.intersects(B)],
               areas=[F['areas'][j] for j in sorted(AT.query(B, predicate='intersects'))])
    pickle.dump(sub, open(os.path.join(d, 'features.pkl'), 'wb')); print(d, 'roads', len(sub['roads']), 'areas', len(sub['areas']), flush=True)
del RL, RT, AT
del F; gc.collect()
X = pickle.load(open('l0extra.pkl', 'rb'))
BT = STRtree(X['buildings']); RT2 = STRtree(X['rail']); WT = STRtree([g for _, g in X['waterways']])
for d, bb in regs.items():
    B = sbox(*bb)
    sub = dict(buildings=[X['buildings'][j] for j in sorted(BT.query(B, predicate='intersects'))],
               rail=[X['rail'][j] for j in sorted(RT2.query(B, predicate='intersects'))],
               waterways=[X['waterways'][j] for j in sorted(WT.query(B, predicate='intersects'))])
    pickle.dump(sub, open(os.path.join(d, 'l0extra.pkl'), 'wb')); print(d, 'buildings', len(sub['buildings']), flush=True)
