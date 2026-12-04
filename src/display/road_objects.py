#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.13"
# dependencies = []
# ///
"""road_objects.py ALLDATA - per-parcel road MultiLinks/nodes/shape points vs 90% of factory max
(same count as kiwi-tools/src/disc/preburn_check.py check 13)."""
import os, sys, pathlib  # noqa: E401  kiwi-tools path bootstrap: makes every src/<area>/ importable, sets KIWI_WORK
_REPO = next(p for p in pathlib.Path(__file__).resolve().parents if (p / "pyproject.toml").is_file())
sys.path[:0] = [str(d) for d in sorted((_REPO / "src").iterdir()) if d.is_dir() and str(d) not in sys.path]
os.environ.setdefault("KIWI_WORK", str(_REPO.parent))  # work folder: inputs and outputs live outside the repo
import sys, struct
from kiwi_levels import Alldata, U2, U4
OMAX = {0: (919, 3430, 6070), 1: (1593, 4807, 5392), 2: (1548, 5336, 5935), 3: (1729, 4229, 6573), 4: (1190, 2783, 3895)}
A = Alldata(sys.argv[1]); seen = set(); over = []; worst = {}
for p in A.parcels(set(OMAX)):
    if p["off"] in seen: continue
    seen.add(p["off"]); d = A.read(p["off"], p["size"]); nreg = U2(d, 34); fmo = 36 + 4 * nreg
    ro, rs = U4(d, fmo), U2(d, fmo + 4) * 2
    if ro == 0xFFFFFFFF or not rs: continue
    f = d[ro * 2: ro * 2 + rs]; mls = nodes = pts = 0
    for i in range(16):
        off, cnt = U2(f, 8 + 4 * i), U2(f, 10 + 4 * i) & 0xFFF
        if off == 0xFFFF: continue
        q = off * 2 + 2
        for _ in range(cnt):
            mg = U4(f, q); size = ((mg >> 16) & 0xFFF) * 2; hsz = (mg & 0xFF) * 2
            nn = U2(f, q + 4) & 0x7FF; shw = U2(f, q + 6); mls += 1; nodes += nn
            s_, e_ = q + hsz, q + hsz + shw * 2
            while s_ < e_: n_ = U2(f, s_) & 0x3FF; pts += 1 + n_; s_ += 6 + 2 * n_
            if not size: break
            q += size
    L = p["level"]; w = worst.setdefault(L, [0, 0, 0])
    for k, v in enumerate((mls, nodes, pts)):
        w[k] = max(w[k], v)
        if v > 0.9 * OMAX[L][k]: over.append((L, k, v, A.slot_box(p)[:2]))
print('largest', {L: w for L, w in sorted(worst.items())})
import collections
print('over 90%:', dict(collections.Counter((L, ('ml', 'nodes', 'pts')[k]) for L, k, v, b in over)))
for o in sorted(over, key=lambda o: -o[2])[:12]: print(o)
for o in over:
    if o[0] > 0: print("upper", o)
