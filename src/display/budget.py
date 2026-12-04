#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.13"
# dependencies = ["shapely==2.2.0"]
# ///
"""budget.py IN.json.gz OUT.json.gz - cap per-parcel display content at the factory disc's
per-level maxima (Disc 1 crashed the head unit when zooming out past level 2).

Factory maxima per parcel (ALLDATA R24, WA, measured 2026-11-28) vs Disc 1:
  L2 MLs 1515 (Disc1 1885), L3 740 (2419), L4 516 (1506); road points L3 1988 (5109),
  L4 1514 (3125); points in one graphics record L2 1347, L3 1025, L4 926 (Disc1 1461/1993/1822);
  graphics records L5 76 (510), L6 34 (132).
Steps per parcel: (1) roads: linemerge per (code, basic cell), simplify harder, drop shortest
pieces until under the road budget; (2) graphics: no ring over RING_MAX points (simplify,
then decimate); line elements merged per (slot, type, cell); drop smallest optional areas
(parks, lakes, rivers), then smallest land, until under the record/point budgets."""
import os, sys, pathlib  # noqa: E401  kiwi-tools path bootstrap: makes every src/<area>/ importable, sets KIWI_WORK
_REPO = next(p for p in pathlib.Path(__file__).resolve().parents if (p / "pyproject.toml").is_file())
sys.path[:0] = [str(d) for d in sorted((_REPO / "src").iterdir()) if d.is_dir() and str(d) not in sys.path]
os.environ.setdefault("KIWI_WORK", str(_REPO.parent))  # work folder: inputs and outputs live outside the repo
import sys, json, gzip, math
from shapely.geometry import LineString, Polygon
from shapely.ops import linemerge
ROAD_MAX = {1: 800, 2: 1390, 3: 700, 4: 480}   # L2 under 90% of factory 1548 MLs (preburn check 13)
ROADPT_MAX = {1: 2700, 2: 4400, 3: 1900, 4: 1450}
REC_MAX = {1: 3100, 2: 1900, 3: 1600, 4: 1400, 5: 70, 6: 32}
BGPT_MAX = {1: 52000, 2: 31000, 3: 39000, 4: 43000, 5: 15000, 6: 3500}
RING_MAX = {1: 900, 2: 900, 3: 900, 4: 850, 5: 500, 6: 340}
KEEP = {0x0132, 0x0121}
EST_MAX = {2: 100000, 3: 85000, 4: 90000}   # factory largest parcel L2 118 KB, L3 97 KB, L4 104 KB, minus names/headers margin
cell = lambda p: (p[0] >> 13, p[1] >> 13)

def merge_lines(lines):
    """lines: [[x,y],...] in one cell -> merged lists."""
    m = linemerge([LineString(l) for l in lines if len(l) > 1])
    gs = list(m.geoms) if hasattr(m, 'geoms') else [m]
    return [[[int(round(x)), int(round(y))] for x, y in g.coords] for g in gs if not g.is_empty]

def simp(pts, tol, closed):
    g = (Polygon(pts) if closed and len(pts) >= 4 else LineString(pts)).simplify(tol, preserve_topology=True)
    c = list(g.exterior.coords if closed and g.geom_type == 'Polygon' else g.coords) if not g.is_empty else []
    return [[int(round(x)), int(round(y))] for x, y in c] if len(c) >= (4 if closed else 2) else pts

def cap_ring(pts, n, closed):
    tol = 2.0
    while len(pts) > n and tol < 400: pts = simp(pts, tol, closed); tol *= 1.6
    while len(pts) > n: pts = pts[::2] + ([pts[0]] if closed and pts[::2][-1] != pts[0] else [])
    return pts

def area(p):
    return abs(sum(p[i][0] * p[i + 1][1] - p[i + 1][0] * p[i][1] for i in range(len(p) - 1))) / 2

def budget(r, st):
    lv = r['level']
    if lv in ROAD_MAX and r['roads']:
        by = {}
        for code, wid, pts in r['roads']: by.setdefault((code, cell(pts[0])), []).append(pts)
        roads = []
        for (code, _), ls in sorted(by.items()):
            for pts in merge_lines(ls): roads.append([code, 0, pts])
        tol = 4.0
        while sum(len(p) for _, _, p in roads) > ROADPT_MAX[lv] and tol < 64:
            roads = [[c, w, simp(p, tol, False)] for c, w, p in roads]; tol *= 1.5
        length = lambda p: sum(math.hypot(p[i + 1][0] - p[i][0], p[i + 1][1] - p[i][1]) for i in range(len(p) - 1))
        roads.sort(key=lambda r_: -length(r_[2]))
        while len(roads) > ROAD_MAX[lv] or sum(len(p) for _, _, p in roads) > ROADPT_MAX[lv]:
            roads.pop(); st['road dropped'] += 1
        st['roads %d->%d' % (len(r['roads']) // 500 * 500, 0)] += 0
        r['roads'] = roads
    if lv in RING_MAX:
        bg = []
        for slot, typ, shape, polys in r['bg']:
            closed = shape == 8
            if not closed:
                by = {}
                for p in polys: by.setdefault(cell(p[0]), []).append(p)
                polys = [q for ls in by.values() for q in merge_lines(ls)]
            polys = [cap_ring(p, RING_MAX[lv], closed) for p in polys]
            bg.append([slot, typ, shape, polys])
        # merge elements of the same (slot, type, shape)
        m = {}
        for slot, typ, shape, polys in bg: m.setdefault((slot, typ, shape), []).extend(polys)
        bg = [[s, t, sh, ps] for (s, t, sh), ps in m.items()]
        def counts(): return sum(len(ps) for *_, ps in bg), sum(len(p) for *_, ps in bg for p in ps)
        cand = sorted(((0 if t not in KEEP else 1, area(p) if sh == 8 else len(p), i, j)
                       for i, (s, t, sh, ps) in enumerate(bg) for j, p in enumerate(ps)))
        n, npts = counts(); drop = set(); k = 0
        while (n > REC_MAX[lv] or npts > BGPT_MAX[lv]) and k < len(cand):
            _, _, i, j = cand[k]; k += 1
            if bg[i][1] == 0x0121 and len(bg[i][3]) == 1: continue      # never drop the only sea record
            drop.add((i, j)); n -= 1; npts -= len(bg[i][3][j]); st['bg dropped'] += 1
        # whole-parcel size: stay under the factory's largest parcel at this level (estimate)
        est = lambda: (20 * len(r['roads']) + 6 * sum(len(p) for *_, p in r['roads'])
                       + sum(14 + 2 * len(bg[i][3][j]) for i in range(len(bg)) for j in range(len(bg[i][3])) if (i, j) not in drop))
        while est() > EST_MAX.get(lv, 10 ** 9) and k < len(cand):
            _, _, i, j = cand[k]; k += 1
            if bg[i][1] in KEEP: continue
            drop.add((i, j)); st['bg dropped (size)'] += 1
        r['bg'] = [[s, t, sh, [p for j, p in enumerate(ps) if (i, j) not in drop]] for i, (s, t, sh, ps) in enumerate(bg)]
        r['bg'] = [e for e in r['bg'] if e[3]]
    return r

if __name__ == '__main__':
    import collections
    st = collections.Counter()
    C = json.load(gzip.open(sys.argv[1], 'rt'))
    out = [budget(r, st) for r in C]
    for lv in sorted({r['level'] for r in out}):
        R = [r for r in out if r['level'] == lv]
        print('L%d n=%d roads max %d roadpts max %d bg recs max %d bg pts max %d ring max %d' % (lv, len(R),
              max(len(r['roads']) for r in R), max(sum(len(p) for *_, p in r['roads']) for r in R),
              max(sum(len(e[3]) for e in r['bg']) for r in R), max(sum(len(p) for e in r['bg'] for p in e[3]) for r in R),
              max([len(p) for r in R for e in r['bg'] for p in e[3]] or [0])))
    print({k: v for k, v in st.items() if v})
    json.dump(out, gzip.open(sys.argv[2], 'wt'), separators=(',', ':'))
