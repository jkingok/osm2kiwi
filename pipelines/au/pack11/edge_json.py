#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.13"
# dependencies = []
# ///
"""edge_json.py (a partner is any road vertex across the edge, not only a line end) ROADS.json.gz BOXES LEVEL - unmatched road ends at parcel edges, on build JSON (cloud-side edge_match)."""
import os, sys, pathlib  # noqa: E401  kiwi-tools path bootstrap: makes every src/<area>/ importable, sets KIWI_WORK
_REPO = next(p for p in pathlib.Path(__file__).resolve().parents if (p / "pyproject.toml").is_file())
sys.path[:0] = [str(d) for d in sorted((_REPO / "src").iterdir()) if d.is_dir() and str(d) not in sys.path]
os.environ.setdefault("KIWI_WORK", str(_REPO.parent))  # work folder: inputs and outputs live outside the repo
import sys, json, gzip, collections
L = int(sys.argv[3]); B = {(b['level'], b['key']): b for b in json.load(open(sys.argv[2]))}
ends = []; verts = []
for r in json.load(gzip.open(sys.argv[1], 'rt')):
    if r['level'] != L: continue
    b = B[(L, r['key'])]; (ax, ay), (ux, uy) = b['anchor'], b['unit']; x0, y0, x1, y1 = b['box']
    for code, w, pts in r['roads']:
        for vi, (x, y) in enumerate(pts):
            x, y = (x >> 13) * 4096 + (x & 0x1fff), (y >> 13) * 4096 + (y & 0x1fff)   # integrated parcels
            lo, la = ax + x * ux, ay + y * uy
            if vi not in (0, len(pts) - 1): verts.append((r['key'], code, lo, la)); continue
            if min(abs(lo - x0), abs(lo - x1)) < 3 * ux or min(abs(la - y0), abs(la - y1)) < 3 * uy:
                if not (112 < lo < 154 and -44 < la < -10): continue
                ends.append((r['key'], code, lo, la))
g = collections.defaultdict(list)
for e in ends + verts: g[(round(e[2] / (4 * ux)), round(e[3] / (4 * uy)))].append(e)
un = 0
own = collections.Counter((k, round(lo / ux), round(la / uy)) for k, c, lo, la in ends + verts)
for k, c, lo, la in ends:
    if own[(k, round(lo / ux), round(la / uy))] > 1: continue   # a junction inside its own parcel, not a dead end
    gx, gy = round(lo / (4 * ux)), round(la / (4 * uy))
    if not any(k2 != k and abs(lo2 - lo) < 2.5 * ux and abs(la2 - la) < 2.5 * uy
               for dx in (-1, 0, 1) for dy in (-1, 0, 1) for k2, c2, lo2, la2 in g[(gx + dx, gy + dy)]):
        un += 1
        if un <= 8: print("  e.g.", k, c, round(lo, 4), round(la, 4))
print('L%d ends %d unmatched %d (%.1f%%)' % (L, len(ends), un, 100 * un / max(1, len(ends))))
