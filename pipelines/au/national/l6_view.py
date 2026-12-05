#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.13"
# dependencies = ["shapely==2.2.0"]
# ///
"""l6_view.py BOXES_L1-6.json SAFE_LV3456.json.gz OUT_L6.json.gz OUT_NAMES_L6.json.gz - the whole-country view (L6).

Disc 4 lesson: budgeting L6 like the other levels left a few disconnected road pieces and no capitals. The factory
L6 parcel shows a connected highway network between the capitals and major towns (about 250 points, 0x0210 lines in
slot 15) and labels the 8 capital cities with the capital emphasis attribute.

Here: a road graph of OSM motorway/trunk/primary (display codes 3 and 5) from features.pkl; the capitals plus every
city/town with at least MIN_POP people (ABS 2021, place_rank_au.pkl) are joined by a minimum spanning tree over
shortest road paths; the union of those paths is line-merged, simplified to the point budget and written as the L6
parcel's 0x0210 lines. Land, sea and state borders are kept from SAFE (already budgeted). Run in the extract folder
(features.pkl, places.pkl, place_rank_au.pkl). Open data only."""
import os, sys, pathlib  # noqa: E401  kiwi-tools path bootstrap: makes every src/<area>/ importable, sets KIWI_WORK
_REPO = next(p for p in pathlib.Path(__file__).resolve().parents if (p / "pyproject.toml").is_file())
sys.path[:0] = [str(d) for d in sorted((_REPO / "src").iterdir()) if d.is_dir() and str(d) not in sys.path]
os.environ.setdefault("KIWI_WORK", str(_REPO.parent))  # work folder: inputs and outputs live outside the repo
import json, gzip, pickle, math, heapq, collections
from shapely.geometry import LineString, Point, box as sbox
from shapely.ops import linemerge
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import osm_levels_au as OL

CAPITALS = ['SYDNEY', 'MELBOURNE', 'BRISBANE', 'PERTH', 'ADELAIDE', 'DARWIN', 'HOBART', 'CANBERRA']
CAPITAL_ATTR = 49440          # name attribute word of the factory's L6 capital labels
NAME_CODE = 14
MIN_POP = int(os.environ.get('L6_MIN_POP', '20000'))
K_NEAR = int(os.environ.get('L6_NEAR', '2'))          # every target joins its K nearest targets by road
BG_CAP = int(7584 * 0.9)                               # L6 background frame: 90% of the factory maximum
POINT_BUDGET = int(os.environ.get('L6_POINTS', '380'))   # factory L6 highways: about 380 points in 44 lines
CODES = {3, 5}

def km(a, b):
    dx = (a[0] - b[0]) * 111.32 * math.cos(math.radians((a[1] + b[1]) / 2)); dy = (a[1] - b[1]) * 110.54
    return math.hypot(dx, dy)

def main(boxes_path, safe_path, out_path, names_path):
    P = next(b for b in json.load(open(boxes_path)) if b['level'] == 6)
    P['_sub'] = OL.subslots(P)
    safe = {r['key']: r for r in json.load(gzip.open(safe_path, 'rt')) if r['level'] == 6}
    rec = dict(safe.get(P['key']) or dict(level=6, key=P['key'], roads=[], bg=[]))
    F = pickle.load(open('features.pkl', 'rb'))
    # --- road graph (vertices keyed by rounded coordinates) ---
    adj = collections.defaultdict(list); R = lambda c: (round(c[0], 5), round(c[1], 5))
    for r in F['roads']:
        if r['code'] not in CODES or len(r['c']) < 2: continue
        cs = [R(c) for c in r['c']]
        for a, b in zip(cs, cs[1:]):
            if a != b: w = km(a, b); adj[a].append((b, w)); adj[b].append((a, w))
    del F
    nodes = list(adj)
    grid = collections.defaultdict(list)
    for n in nodes: grid[(int(n[0] * 4), int(n[1] * 4))].append(n)
    def snap(lon, lat):
        best = None
        for d in range(0, 6):
            for gx in range(int(lon * 4) - d, int(lon * 4) + d + 1):
                for gy in range(int(lat * 4) - d, int(lat * 4) + d + 1):
                    for n in grid.get((gx, gy), ()):
                        k = km(n, (lon, lat))
                        if best is None or k < best[0]: best = (k, n)
            if best: return best[1]
        return None
    # --- targets: capitals + large towns ---
    rank = pickle.load(open('place_rank_au.pkl', 'rb'))
    places = pickle.load(open('places.pkl', 'rb'))
    caps = {}
    for p in places:
        nm = p['name'].upper()
        if nm in CAPITALS and p.get('place') == 'city':
            pop = rank[p['id']][1] if p['id'] in rank else (p.get('pop') or 0)
            if nm not in caps or pop > caps[nm][2]: caps[nm] = (p['lon'], p['lat'], pop)
    targets = {nm: (lo, la) for nm, (lo, la, _) in caps.items()}
    for p in places:
        pop = rank[p['id']][1] if p['id'] in rank else (p.get('pop') or 0)
        if p.get('place') in ('city', 'town') and pop >= MIN_POP: targets.setdefault(p['name'].upper(), (p['lon'], p['lat']))
    tn = {nm: snap(*ll) for nm, ll in targets.items()}
    tn = {nm: n for nm, n in tn.items() if n is not None}
    print('targets', len(tn), 'capitals found', sorted(caps), file=sys.stderr)
    # --- shortest paths from every target, then an MST over targets ---
    tset = {n: nm for nm, n in tn.items()}; dist = {}; prev_by = {}
    for nm, src in sorted(tn.items()):
        d = {src: 0.0}; prev = {}; h = [(0.0, src)]
        while h:
            dd, u = heapq.heappop(h)
            if dd > d[u]: continue
            for v, w in adj[u]:
                nd = dd + w
                if nd < d.get(v, 1e18): d[v] = nd; prev[v] = u; heapq.heappush(h, (nd, v))
        for m, t in tn.items():
            if m != nm and t in d: dist[(nm, m)] = d[t]
        prev_by[nm] = prev
    pairs = set()
    for nm in tn:                                         # K nearest targets by road, plus every capital pair
        near = sorted((w, m) for (a, m), w in dist.items() if a == nm)[:K_NEAR]
        pairs.update(tuple(sorted((nm, m))) for _, m in near)
    caps_in = [c for c in CAPITALS if c in tn]
    pairs.update(tuple(sorted((a, b))) for i, a in enumerate(caps_in) for b in caps_in[i + 1:] if (a, b) in dist or (b, a) in dist)
    paths = []
    for a, b in sorted(pairs):
        if (a, b) not in dist: a, b = b, a
        if (a, b) not in dist: continue
        u = tn[b]; seq = [u]; prev = prev_by[a]
        while u != tn[a]: u = prev[u]; seq.append(u)
        paths.append(seq)
    segs = {tuple(sorted((a, b))) for seq in paths for a, b in zip(seq, seq[1:])}
    merged = linemerge([LineString(s) for s in segs])
    lines = list(merged.geoms) if hasattr(merged, 'geoms') else [merged]
    print('network: %d paths, %d merged lines, %.0f km' % (len(paths), len(lines), sum(km(*s) for s in segs)), file=sys.stderr)
    # --- to the L6 grid within the point budget ---
    B = sbox(*P['box'])
    tol = float(os.environ.get('L6_TOL', '24'))          # grid units (~ the factory's L6 generalization)
    cand = []
    for g in sorted(lines, key=lambda g: -g.length):     # longest national lines first
        for part in OL.parts(g.intersection(B)):
            if part.geom_type == 'LineString':
                cand += list(OL.grid_parts(OL.to_grid(part, P).simplify(tol), P, 'line'))
    out = []; npts = 0
    for pts in cand:                                       # keep lines in length order within the point budget
        if len(pts) < 2 or npts + len(pts) > POINT_BUDGET: continue
        out.append(pts); npts += len(pts)
    # land and sea redrawn whole (the per-level budget drops the smallest chopped land pieces, which leaves notches)
    import kiwi_build_levels as K
    from shapely.ops import unary_union
    # land = the union of the state polygons: at this scale they are the coastline, and unlike the coastline-built
    # land they have no gaps where the OSM coastline is open
    land = unary_union([g for n, g in pickle.load(open('states.pkl', 'rb'))]).buffer(0.02).buffer(-0.02).intersection(B)
    land = sorted([g for g in OL.parts(land) if g.geom_type == 'Polygon'], key=lambda g: -g.area)
    borders = [b for b in rec['bg'] if b[0] == 6]                    # state border lines, kept
    ltol = float(os.environ.get('L6_LAND_TOL', '0.12'))               # degrees
    while True:
        polys = [g.simplify(ltol, preserve_topology=False) for g in land[:8]]
        polys = [g.buffer(0) for g in polys if not g.is_empty and g.area > 0.02]
        L_ = unary_union(polys)
        lp = list(OL.grid_parts(OL.to_grid(L_, P), P, 'poly'))
        seag = OL.to_grid(B.difference(L_), P).buffer(0); sp = []
        for q in OL.parts(seag):                      # hole-free pieces, each grown 2 units over its cut lines (never
            for h in OL.split_holes(q):               # onto land) so the pieces overlap instead of leaving seams
                h2 = h.buffer(2, join_style=2).intersection(seag)
                for h3 in OL.parts(h2):
                    if h3.geom_type == 'Polygon' and not h3.interiors and h3.area >= OL.MIN_AREA[6]:
                        pts = OL.ring_pts(h3.exterior.coords)
                        if len(pts) >= 4: sp.append(pts)
        bg = [[16, 0x0132, 8, lp], [2, 0x0121, 8, sp]] + borders + ([[15, 0x0210, 4, out]] if out else [])
        if len(K.bg_frame(bg)) <= BG_CAP or ltol > 3: break
        ltol *= 1.5
    rec['bg'] = bg
    print('L6 highways: %d of %d lines, %d points (tol %.0f grid units)' % (len(out), len(cand), npts, tol), file=sys.stderr)
    print('L6 land %d polygons, %d points; background frame %d B' % (len(lp), sum(len(x) for x in lp), len(K.bg_frame(bg))), file=sys.stderr)
    json.dump([rec], gzip.open(out_path, 'wt'), separators=(',', ':'))
    # --- capital labels ---
    names = []
    for nm in CAPITALS:
        if nm not in caps: continue
        g = OL.to_grid(Point(caps[nm][0], caps[nm][1]), P); pts = OL.ring_pts([(g.x, g.y)])
        names.append([NAME_CODE, CAPITAL_ATTR, pts[0][0], pts[0][1], nm, None])
    json.dump({str(P['key']): names}, gzip.open(names_path, 'wt'), separators=(',', ':'))
    print('L6 names', [n[4] for n in names], file=sys.stderr)

if __name__ == '__main__':
    main(*sys.argv[1:5])
