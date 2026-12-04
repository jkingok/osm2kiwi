#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.13"
# dependencies = []
# ///
"""name_density.py NAMES.json.gz BOXES.json - labels/1000 km2 per level, kind, flag (cf. label_density.py)."""
import os, sys, pathlib  # noqa: E401  kiwi-tools path bootstrap: makes every src/<area>/ importable, sets KIWI_WORK
_REPO = next(p for p in pathlib.Path(__file__).resolve().parents if (p / "pyproject.toml").is_file())
sys.path[:0] = [str(d) for d in sorted((_REPO / "src").iterdir()) if d.is_dir() and str(d) not in sys.path]
os.environ.setdefault("KIWI_WORK", str(_REPO.parent))  # work folder: inputs and outputs live outside the repo
import sys, json, gzip, math, collections
bb = (115.6, -32.4, 116.2, -31.6)
B = {}
for b in json.load(open(sys.argv[2])):
    x0, y0, x1, y1 = b['box']; cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    if not (x0 < bb[2] and x1 > bb[0] and y0 < bb[3] and y1 > bb[1]): continue
    if x1 - x0 < 1 and not (bb[0] < cx < bb[2] and bb[1] < cy < bb[3]): continue
    B[str(b['key'])] = (b['level'], (x1 - x0) * 111.32 * math.cos(math.radians(cy)) * (y1 - y0) * 110.57)
area = collections.Counter()
for lv, a in B.values(): area[lv] += a
N = json.load(gzip.open(sys.argv[1], 'rt')); cnt = collections.Counter()
for k, v in N.items():
    if k not in B: continue
    for r in v:
        a1 = r[1]; kind = 'place' if a1 & 0x0f00 == 0x100 else 'road' if a1 & 0x0f00 == 0x500 else hex(a1)
        cnt[(B[k][0], kind, a1 >> 12)] += 1
for k in sorted(cnt): print('L%d %-5s flag %x: %5d  %7.2f /1000km2' % (k + (cnt[k], cnt[k] * 1000 / area[k[0]])))
