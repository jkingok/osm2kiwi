"""Disc 5b vs 5d: REGION link-ID sets per level, and every ALLDATA parcel's frames byte-identical."""
import os, sys, pathlib  # noqa: E401  kiwi-tools path bootstrap: makes every src/<area>/ importable, sets KIWI_WORK
_REPO = next(p for p in pathlib.Path(__file__).resolve().parents if (p / "pyproject.toml").is_file())
sys.path[:0] = [str(d) for d in sorted((_REPO / "src").iterdir()) if d.is_dir() and str(d) not in sys.path]
os.environ.setdefault("KIWI_WORK", str(_REPO.parent))  # work folder: inputs and outputs live outside the repo
import sys, collections
sys.path.insert(0, 'kiwi-tools'); sys.path.insert(0, 'kiwi-tools')
from kiwi_route import Region, linkcosts
from kiwi_levels import Alldata
from region_refs import split
def sets(p):
    R = Region(p); out = {}
    for li, L in enumerate(R.levels):
        if L['level'] < 0: continue
        s = set()
        for r in R.by_level(li):
            F = R.frame(r)
            if F is None: continue
            for x in linkcosts(F)['recs']: s.update(range(x['link_id'], x['link_id_end'] + 1))
        out[L['level']] = s
    return out
o, n = sets('build/au/REGION_AU_OSM.KWI'), sets('build/au/disc5d/REGION_AU_TILES.KWI')
for lv in sorted(o): print('REGION level %d link IDs: 5b %d, 5d %d, %s' % (lv, len(o[lv]), len(n[lv]), 'IDENTICAL' if o[lv] == n[lv] else 'DIFFER'))
a, b = Alldata('build/au/disc5b/ALLDATA.KWI'), Alldata('build/au/disc5d/ALLDATA.KWI')
c = collections.Counter(); seen = set()
for p, q in zip(a.parcels(), b.parcels()):
    assert (p['level'], p['row'], p['col'], p['block'], p['bs']) == (q['level'], q['row'], q['col'], q['block'], q['bs'])
    if p['off'] in seen: continue
    seen.add(p['off'])
    r1, f1 = split(a.read(p['off'], p['size'])); r2, f2 = split(b.read(q['off'], q['size']))
    c['parcels'] += 1; c['frames identical' if f1 == f2 else 'FRAMES DIFFER'] += 1
    if r1 != r2: c['region refs changed'] += 1
print(dict(c))
