#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.13"
# dependencies = []
# ///
"""label_density.py ALLDATA [lon0,lat0,lon1,lat1] - name labels per 1000 km2 by level, code and
scale-flag nibble (a1>>12), for parcels whose box centre is inside the bbox."""
import os, sys, pathlib  # noqa: E401  kiwi-tools path bootstrap: makes every src/<area>/ importable, sets KIWI_WORK
_REPO = next(p for p in pathlib.Path(__file__).resolve().parents if (p / "pyproject.toml").is_file())
sys.path[:0] = [str(d) for d in sorted((_REPO / "src").iterdir()) if d.is_dir() and str(d) not in sys.path]
os.environ.setdefault("KIWI_WORK", str(_REPO.parent))  # work folder: inputs and outputs live outside the repo
import sys, math, collections
from kiwi_levels import Alldata, U2
from kiwi_read import parse
A = Alldata(sys.argv[1])
bb = list(map(float, (sys.argv[2] if len(sys.argv) > 2 else '115.6,-32.4,116.2,-31.6').split(',')))
cnt = collections.Counter(); area = collections.Counter(); seen = set(); npar = collections.Counter()
for p in A.parcels():
    if p['off'] in seen: continue
    b = A.slot_box(p); cx, cy = (b[0] + b[2]) / 2, (b[1] + b[3]) / 2
    if not (b[0] < bb[2] and b[2] > bb[0] and b[1] < bb[3] and b[3] > bb[1]) or (b[2]-b[0] < 1 and not (bb[0] < cx < bb[2] and bb[1] < cy < bb[3])): continue
    seen.add(p['off']); lv = p['level']; npar[lv] += 1
    area[lv] += (b[2] - b[0]) * 111.32 * math.cos(math.radians(cy)) * (b[3] - b[1]) * 110.57
    d = A.read(p['off'], p['size']); P = parse(d)
    nf = next((f.off for f in P.frames if f.kind == 'name'), None)
    if nf is None: continue
    for code in range(16):
        o, k = U2(d, nf + 2 + 4 * code), U2(d, nf + 4 + 4 * code)
        if o == 0xffff: continue
        o = nf + o * 2
        for _ in range(k):
            sz, a1 = U2(d, o), U2(d, o + 2)
            if sz == 0: break
            if (a1 >> 8) != 0x04: cnt[(lv, code, a1 >> 12)] += 1      # skip hidden 1=/A=
            o += sz * 2
print('level parcels km2', {lv: (npar[lv], round(area[lv])) for lv in sorted(npar)})
for k in sorted(cnt):
    lv = k[0]; print('L%d code %2d flag %x : %5d labels  %7.1f /1000km2  %5.1f /parcel' % (k + (cnt[k], cnt[k] * 1000 / area[lv], cnt[k] / npar[lv])))
