#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.13"
# dependencies = ["shapely==2.2.0"]
# ///
"""bgcap.py IN.json.gz OUT.json.gz - cap each parcel's background frame at 90% of the factory per-level
maximum (preburn check 14 FMAX): drop the smallest optional records first (buildings, parks, inland water;
never land 0x0132 / sea 0x0121), the same order kiwi_build_levels.bg_frame uses on overflow."""
import os, sys, pathlib  # noqa: E401  kiwi-tools path bootstrap: makes every src/<area>/ importable, sets KIWI_WORK
_REPO = next(p for p in pathlib.Path(__file__).resolve().parents if (p / "pyproject.toml").is_file())
sys.path[:0] = [str(d) for d in sorted((_REPO / "src").iterdir()) if d.is_dir() and str(d) not in sys.path]
os.environ.setdefault("KIWI_WORK", str(_REPO.parent))  # work folder: inputs and outputs live outside the repo
import sys, json, gzip, collections
import kiwi_build_levels as K
FMAX_BG = {0: 20020, 1: 42442, 2: 104564, 3: 92708, 4: 102452, 5: 38862, 6: 7584}
CAP = {lv: int(v * 0.9) for lv, v in FMAX_BG.items()}
st = collections.Counter()
def simp(pts, tol, ring):
    """Douglas-Peucker on one point list (grid units; a ring's points all lie in one basic slot)."""
    from shapely.geometry import LineString
    if len(pts) < 4: return pts
    q = [tuple(p) for p in LineString(pts).simplify(tol, preserve_topology=False).coords]
    q = [[int(round(x)), int(round(y))] for x, y in q]
    if ring and q[0] != q[-1]: q.append(q[0])
    return q

C = json.load(gzip.open(sys.argv[1], 'rt'))
for r in C:
    cap = CAP[r['level']]
    enc = [[K.gfx_record(p, typ, shape == 8) for p in polys] for slot, typ, shape, polys in r['bg']]
    total = 130 + sum(len(x) + 4 for rs in enc for x in rs if x)
    if total <= cap: continue
    st['capped L%d' % r['level']] += 1
    opt = sorted((len(x), i, j) for i, (slot, typ, shape, polys) in enumerate(r['bg']) if typ not in (0x0132, 0x0121)
                 for j, x in enumerate(enc[i]) if x)
    drop = set()
    for ln, i, j in opt:
        if total <= cap: break
        drop.add((i, j)); total -= ln + 4; st['dropped'] += 1
    r['bg'] = [[s, t, sh, [p for j, p in enumerate(ps) if (i, j) not in drop]] for i, (s, t, sh, ps) in enumerate(r['bg'])]
    r['bg'] = [e for e in r['bg'] if e[3]]
    tol = 4.0                                   # still over with land/sea only (complex coastline): simplify their rings
    while total > cap and tol <= 256:
        r['bg'] = [[s, t, sh, [simp(p, tol, sh == 8) for p in ps]] for s, t, sh, ps in r['bg']]
        r['bg'] = [[s, t, sh, [p for p in ps if len(p) >= (4 if sh == 8 else 2)]] for s, t, sh, ps in r['bg']]
        r['bg'] = [e for e in r['bg'] if e[3]]
        total = 130 + sum(len(K.gfx_record(p, t, sh == 8)) + 4 for s, t, sh, ps in r['bg'] for p in ps)
        st['coast simplified tol %d L%d' % (tol, r['level'])] += 1; tol *= 2
    if total > cap: st['still over L%d' % r['level']] += 1
json.dump(C, gzip.open(sys.argv[2], 'wt'), separators=(',', ':'))
print(sys.argv[1], dict(st))
