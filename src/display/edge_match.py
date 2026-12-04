#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.13"
# dependencies = ["pillow>=11.0"]
# ///
"""edge_match.py ALLDATA LEVEL [bbox] - road continuity across parcel edges: every road end that
touches a parcel edge should meet a road end of the same class in the neighbouring parcel.
Prints unmatched ends by road class and region (WA < 129E / east), plus samples."""
import os, sys, pathlib  # noqa: E401  kiwi-tools path bootstrap: makes every src/<area>/ importable, sets KIWI_WORK
_REPO = next(p for p in pathlib.Path(__file__).resolve().parents if (p / "pyproject.toml").is_file())
sys.path[:0] = [str(d) for d in sorted((_REPO / "src").iterdir()) if d.is_dir() and str(d) not in sys.path]
os.environ.setdefault("KIWI_WORK", str(_REPO.parent))  # work folder: inputs and outputs live outside the repo
import sys, collections
from kiwi_levels import Alldata, parcel_geometry
from kiwi_preview import frames, roads
A = Alldata(sys.argv[1]); L = int(sys.argv[2])
bbox = tuple(float(x) for x in sys.argv[3].split(',')) if len(sys.argv) > 3 else (112, -44, 154, -10)
ends = []; boxes = []
for P in parcel_geometry(A, [L], bbox):
    d = A.read(P['off'], P['size']); fr = frames(d)
    if not fr[0]: continue
    (ax, ay), (ux, uy) = P['anchor'], P['unit']; b = P['box']; boxes.append(b)
    ex, ey = ux * 3, uy * 3
    for code, pts in roads(d, fr[0]):
        for x, y in (pts[0], pts[-1]):
            lon, lat = ax + x * ux, ay + y * uy
            on = abs(lon - b[0]) < ex or abs(lon - b[2]) < ex or abs(lat - b[1]) < ey or abs(lat - b[3]) < ey
            if on: ends.append((code, lon, lat, P['off'], ux * 3, uy * 3))
grid = collections.defaultdict(list)
for i, (c, lon, lat, off, tx, ty) in enumerate(ends): grid[(round(lon / tx), round(lat / ty))].append(i)
st = collections.Counter(); tot = collections.Counter(); samp = []
for i, (c, lon, lat, off, tx, ty) in enumerate(ends):
    if not (bbox[0] + .1 < lon < bbox[2] - .1 and bbox[1] + .1 < lat < bbox[3] - .1): continue
    reg = 'WA' if lon < 129 else 'east'; tot[(reg, c)] += 1
    gx, gy = round(lon / tx), round(lat / ty)
    cand = [j for dx in (-1, 0, 1) for dy in (-1, 0, 1) for j in grid[(gx + dx, gy + dy)] if ends[j][3] != off]
    if not cand: st[(reg, c, 'no road')] += 1; samp.append((reg, c, round(lon, 4), round(lat, 4), 'none'))
    elif not any(ends[j][0] == c for j in cand): st[(reg, c, 'class differs')] += 1; samp.append((reg, c, round(lon, 4), round(lat, 4), 'other=%s' % sorted({ends[j][0] for j in cand})))
print('L%d edge ends %d' % (L, sum(tot.values())))
for (reg, c), n in sorted(tot.items()):
    print('  %-4s class %2d ends %6d  no partner %5d  class differs %5d' % (reg, c, n, st[(reg, c, 'no road')], st[(reg, c, 'class differs')]))
for s in samp[:: max(1, len(samp) // 12)][:12]: print('  e.g.', s)
