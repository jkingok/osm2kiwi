#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.13"
# dependencies = ["pillow>=11.0"]
# ///
"""screen_count.py ALLDATA [SCALEBAR_PX] - labels per car screen (800x480 px) at each zoom step, for Perth,
Melbourne and Sydney: centre screen (places+roads) and the max over a 5x5 grid of half-screen shifts.
Assumes the scale bar distance spans SCALEBAR_PX px (default 80). Data stays local."""
import os, sys, pathlib  # noqa: E401  kiwi-tools path bootstrap: makes every src/<area>/ importable, sets KIWI_WORK
_REPO = next(p for p in pathlib.Path(__file__).resolve().parents if (p / "pyproject.toml").is_file())
sys.path[:0] = [str(d) for d in sorted((_REPO / "src").iterdir()) if d.is_dir() and str(d) not in sys.path]
os.environ.setdefault("KIWI_WORK", str(_REPO.parent))  # work folder: inputs and outputs live outside the repo
import sys, collections
from kiwi_levels import Alldata, parcel_geometry
from kiwi_preview import frames, names
A = Alldata(sys.argv[1]); SB = float(sys.argv[2]) if len(sys.argv) > 2 else 80
STEPS = [(1, 0x8000, .4), (1, 0x4000, .8), (2, 0x8000, 1.6), (2, 0x4000, 3.2), (3, 0x8000, 6.4), (3, 0x4000, 13), (4, 0x8000, 26), (4, 0x4000, 51)]
CITY = {'Perth': (115.86, -31.95), 'Melbourne': (144.96, -37.81), 'Sydney': (151.0, -33.85)}
pts = collections.defaultdict(list)
for L in (1, 2, 3, 4):
    for c, (lo, la) in CITY.items():
        bb = (lo - 3, la - 2, lo + 3, la + 2)
        for P in parcel_geometry(A, [L], bb):
            d = A.read(P['off'], P['size']); fr = frames(d)
            if not fr[2]: continue
            (ax, ay), (ux, uy) = P['anchor'], P['unit']
            for code, a1, x, y, t, ang in names(d, fr[2]):
                if (a1 >> 8) == 0x04: continue
                pts[L].append((ax + x * ux, ay + y * uy, a1, code))
for L in pts: pts[L] = list(set(pts[L]))
for L, bit, km in STEPS:
    w, h = km * (800 / SB) / 94, km * (480 / SB) / 111
    row = []
    for c, (lon, lat) in CITY.items():
        best = 0
        for dx in (-1, -.5, 0, .5, 1):
            for dy in (-1, -.5, 0, .5, 1):
                x0, y0 = lon + dx * w - w / 2, lat + dy * h - h / 2
                n = collections.Counter('place' if code == 14 else 'other' for x, y, a1, code in pts[L]
                                        if a1 & bit and x0 <= x < x0 + w and y0 <= y < y0 + h)
                best = max(best, n['place'] + n['other'])
                if dx == dy == 0: ctr = n
        row.append('%s %d+%d (max %d)' % (c, ctr['place'], ctr['other'], best))
    print('%5s km L%d: ' % (km, L) + ', '.join(row))
