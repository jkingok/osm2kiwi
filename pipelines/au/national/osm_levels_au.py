#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.13"
# dependencies = ["shapely==2.2.0"]
# ///
"""osm_levels.py - OSM (+coastline) -> per-parcel display content for KIWI levels 1-6.

Runs anywhere with pyosmium+shapely (open data only, no disc bytes). Input: features.pkl
(extract.py), wa_land.pkl (coast.py) and a parcel box list (level, key, anchor, unit, box)
exported by kiwi_levels.parcel_geometry on the Mac. Output: levels_content.json.gz with,
per parcel, roads [[code,[x,y,...]],...] and background [[slot,type,shape,[[x,y,...],...]]]
in parcel grid units (0..4096 per regular slot, anchored at the parcel's LL reference).

Level budget (read from the R24 disc, WA parcels): road display-class codes per level
  L1 {3,5,6,7}  L2 {3,5,6}  L3 {3,5}  L4 {3}  L5/L6 no road frame (major roads as 0x0210
  background lines). Background: 0x7300 park slot0, water slot2 (0x0121 sea/estuary,
  0x0122 lake, 0x0123 river), 0x0132 state land slot16 (+0x0132 border lines slot6 at L5/6).
"""
import os, sys, pathlib  # noqa: E401  kiwi-tools path bootstrap: makes every src/<area>/ importable, sets KIWI_WORK
_REPO = next(p for p in pathlib.Path(__file__).resolve().parents if (p / "pyproject.toml").is_file())
sys.path[:0] = [str(d) for d in sorted((_REPO / "src").iterdir()) if d.is_dir() and str(d) not in sys.path]
os.environ.setdefault("KIWI_WORK", str(_REPO.parent))  # work folder: inputs and outputs live outside the repo
import json, gzip, pickle, sys, math
from shapely.geometry import box as sbox, LineString, Polygon, MultiPolygon, GeometryCollection
from shapely.strtree import STRtree
from shapely.ops import unary_union
from shapely import affinity

ROADS = {0: {3, 5, 6, 7, 8, 11, 13}, 1: {3, 5, 6, 7}, 2: {3, 5, 6}, 3: {3, 5}, 4: {3}, 5: set(), 6: set()}
BGLINE_ROADS = {5: {3}, 6: {3}}           # roads drawn as background lines 0x0210
EPS = 6.0                                 # DP tolerance, grid units (~ TomTom density)
MIN_AREA = {0: 60, 1: 900, 2: 900, 3: 1600, 4: 2500, 5: 3600, 6: 3600}   # grid units^2
MIN_LEN = 2                               # grid units
WATER_TYPE = {'water': 0x0122, 'lake': 0x0122, 'river': 0x0123, 'sea': 0x0121}

def parts(g):
    if g.is_empty: return []
    if hasattr(g, 'geoms'): return [x for q in g.geoms for x in parts(q)]
    return [g]

def split_holes(p, depth=0):
    """KIWI graphics records are single rings: cut polygons with holes into hole-free pieces."""
    if not p.interiors or depth > 40: return [p]
    hx = Polygon(p.interiors[0]).centroid.x
    x0, y0, x1, y1 = p.bounds
    out = []
    for half in (sbox(x0 - 1, y0 - 1, hx, y1 + 1), sbox(hx, y0 - 1, x1 + 1, y1 + 1)):
        for q in parts(p.intersection(half)):
            if q.geom_type == 'Polygon' and q.area > 0: out += split_holes(q, depth + 1)
    return out

def chop(g, tile):
    """Cut a large geometry into <= tile-sized pieces by recursive halving, so per-parcel
    clipping stays cheap (the WA mainland is one polygon with millions of vertices)."""
    x0, y0, x1, y1 = g.bounds
    if (x1 - x0 <= tile and y1 - y0 <= tile) or g.is_empty: return [g] if not g.is_empty else []
    if x1 - x0 >= y1 - y0:
        m = (x0 + x1) / 2; halves = (sbox(x0 - 1, y0 - 1, m, y1 + 1), sbox(m, y0 - 1, x1 + 1, y1 + 1))
    else:
        m = (y0 + y1) / 2; halves = (sbox(x0 - 1, y0 - 1, x1 + 1, m), sbox(x0 - 1, m, x1 + 1, y1 + 1))
    out = []
    for h in halves:
        out += chop(g.intersection(h), tile)
    return out

def to_grid(g, P):
    (ax, ay), (ux, uy) = P['anchor'], P['unit']
    return affinity.affine_transform(g, [1 / ux, 0, 0, 1 / uy, -ax / ux, -ay / uy])

def ring_pts(coords, ix=0, iy=0):
    """Round to grid; for integrated parcels encode (spec 7.2.2.1.1.2 (2)/(3)):
    bits 15-13 = basic-parcel index within the integrated parcel, bits 12-0 = 0..4096."""
    pts = []
    for x, y in coords:
        lx = min(max(int(round(x - ix * 4096)), 0), 4096)
        ly = min(max(int(round(y - iy * 4096)), 0), 4096)
        q = ((ix << 13) | lx, (iy << 13) | ly)
        if not pts or q != pts[-1]: pts.append(q)
    return pts

def subslots(P):
    """Basic-parcel sub-boxes (grid units) of an integrated parcel; one (0,0) box otherwise."""
    (ax, ay), (ux, uy) = P['anchor'], P['unit']
    x0, y0, x1, y1 = P['box']
    nx = max(1, round((x1 - x0) / (ux * 4096))); ny = max(1, round((y1 - y0) / (uy * 4096)))
    lx0 = round((x0 - ax) / ux); ly0 = round((y0 - ay) / uy)
    if nx == 1 and ny == 1: return [(0, 0, None)]
    return [(i, j, sbox(lx0 + i * 4096, ly0 + j * 4096, lx0 + (i + 1) * 4096, ly0 + (j + 1) * 4096))
            for j in range(ny) for i in range(nx)]

def grid_parts(g, P, kind):
    """Yield encoded point lists for geometry g (already in grid units), split per basic parcel."""
    for ix, iy, sb in P['_sub']:
        gg = g if sb is None else g.intersection(sb)
        for q in parts(gg):
            if kind == 'line':
                if q.geom_type == 'LineString' and q.length >= MIN_LEN:
                    pts = ring_pts(q.coords, ix, iy)
                    if len(pts) >= 2: yield pts
            else:
                if q.geom_type != 'Polygon' or q.area < MIN_AREA[P['level']]: continue
                for h in split_holes(q):
                    pts = ring_pts(h.exterior.coords, ix, iy)
                    if len(pts) >= 4: yield pts

def main(boxes_path, out_path, levels):
    F = pickle.load(open('features.pkl', 'rb'))
    land = pickle.load(open('wa_land.pkl', 'rb'))
    AB = pickle.load(open('au_border.pkl','rb')); state = AB['state']
    boxes = [b for b in json.load(open(boxes_path)) if b['level'] in levels]
    if SHARD: k, n = SHARD; boxes = boxes[k::n]
    roads = [(r['code'], LineString(r['c']), r['id']) for r in F['roads'] if len(r['c']) > 1]
    roads += [(15, LineString(f['c']), f['id']) for f in F['ferries'] if len(f['c']) > 1]
    areas = [a for a in F['areas'] if a['kind'] in ('park', 'water', 'lake', 'river')]
    # land borders of WA (with NT/SA) run along 129 E: take the state outline east of 128.9
    border = AB['border']
    out = []
    cache = {}
    def level_geoms(lv, unit):
        # pre-generalize in degrees at half the grid tolerance: keeps memory/time bounded
        if lv in cache: return cache[lv]
        tol = 0.5 * EPS * min(unit)
        tile = 8 * 4096 * unit[0]                      # ~8 regular parcels wide
        lp = [q for q in (p.simplify(tol) for p in parts(land)) if not q.is_empty and q.area > MIN_AREA[lv] * unit[0] * unit[1] * 0.25]
        lp = [c for q in lp for c in chop(q, tile)]
        ar = []
        for a in areas:
            if lv >= 5 and a['kind'] == 'park': continue
            g = a['geom']
            if g.area < MIN_AREA[lv] * unit[0] * unit[1]: continue
            ar += [(a, c) for c in chop(g.simplify(tol), tile)]
        # merge OSM ways of the same display class into long strokes (OSM splits roads at
        # every tag change; unmerged, short pieces vanish under generalization)
        from shapely.ops import linemerge
        rl = []
        lines = []
        if lv == 0:
            # street level: keep OSM ways unmerged (way ids line up with the routing link table)
            rl = [(c, g.simplify(tol), wid) for c, g, wid in roads if c in ROADS[0] | {15}]
            X = pickle.load(open('l0extra.pkl', 'rb'))
            for b in X['buildings']:
                if b.area >= MIN_AREA[0] * unit[0] * unit[1]:
                    ar.append(({'kind': 'building'}, b.simplify(tol)))
            lines = [(8, 0x0245, g.simplify(tol)) for g in X['rail']]
            lines += [(4, 0x0123 if k == 'river' else 0x0124, g.simplify(tol)) for k, g in X['waterways']]
        for code in ([] if lv == 0 else sorted(ROADS[lv] | BGLINE_ROADS.get(lv, set()) | ({15} if lv in (1, 2, 3) else set()))):
            ml = linemerge([g for c, g, _ in roads if c == code])
            rl += [(code, q.simplify(tol), 0) for q in parts(ml)]
        cache.clear()
        cache[lv] = (lp, STRtree(lp), ar, STRtree([g for _, g in ar]), rl, STRtree([g for _, g, _ in rl]),
                     lines, STRtree([g for _, _, g in lines]) if lines else None)
        return cache[lv]
    boxes.sort(key=lambda b: b['level'])
    for i, P in enumerate(boxes):
        lv = P['level']; B = sbox(*P['box'])
        land_parts, ltree, areas_l, atree, roads_l, rtree_l, lines_l, ltree2 = level_geoms(lv, P['unit'])
        rec = dict(level=lv, key=P['key'], roads=[], bg=[])
        P['_sub'] = subslots(P)
        if P['_sub'][0][2] is not None: rec['integrated'] = len(P['_sub'])
        # --- roads ---
        want = ROADS[lv] | ({15} if lv in (0, 1, 2, 3) else set())
        bgl = BGLINE_ROADS.get(lv, set())
        for j in rtree_l.query(B):
            code, g, wid = roads_l[j]
            if code not in want and code not in bgl: continue
            for part in parts(g.intersection(B)):
                if part.geom_type != 'LineString': continue
                gg = to_grid(part, P).simplify(EPS)
                for pts in grid_parts(gg, P, 'line'):
                    if code in want: rec['roads'].append([code, wid, pts])
                    else: rec['bg'].append([15, 0x0210, 4, [pts]])
        # --- land (state polygon, slot 16) and sea (0x0121) ---
        lp = unary_union([land_parts[j] for j in ltree.query(B)]) if len(ltree.query(B)) else Polygon()
        landB = lp.intersection(B)
        # sea everywhere that is not land, open ocean included: the factory paints every parcel of the disc,
        # and parcels left without sea draw white (Disc 4: 64,000 open-ocean tiles)
        sea = B.difference(lp) if not landB.is_empty else B
        for kind, geom, slot, typ in (('land', landB, 16, 0x0132), ('sea', sea, 2, 0x0121)):
            g = to_grid(geom, P).simplify(EPS) if not geom.is_empty else geom
            polys = list(grid_parts(g, P, 'poly')) if not g.is_empty else []
            if polys: rec['bg'].append([slot, typ, 8, polys])
        # --- parks / inland water ---
        groups = {}
        for j in atree.query(B):
            a, ag = areas_l[j]
            g = ag.intersection(B)
            if a['kind'] == 'park' and not g.is_empty:
                try: g = g.intersection(landB)      # marine parks would paint the sea green
                except Exception:
                    try: g = g.buffer(0).intersection(landB.buffer(0))
                    except Exception: g = g if g.representative_point().within(landB) else Polygon()
            if g.is_empty: continue
            g = to_grid(g, P).simplify(EPS)
            if a['kind'] == 'building': typ, slot = 0x7018, 13
            elif a['kind'] == 'park': typ, slot = 0x7300, 0
            else: typ, slot = WATER_TYPE[a['kind']], 2
            for pts in grid_parts(g, P, 'poly'):
                groups.setdefault((slot, typ), []).append(pts)
        for (slot, typ), polys in sorted(groups.items()):
            rec['bg'].append([slot, typ, 8, polys])
        # --- rail / waterway lines (level 0) ---
        if ltree2 is not None:
            lg = {}
            for j in ltree2.query(B):
                slot, typ, g = lines_l[j]
                for part in parts(g.intersection(B)):
                    if part.geom_type == 'LineString':
                        lg.setdefault((slot, typ), []).extend(grid_parts(to_grid(part, P).simplify(EPS), P, 'line'))
            for (slot, typ), ls in sorted(lg.items()):
                if ls: rec['bg'].append([slot, typ, 4, ls])
        # --- state border lines at L5/6 ---
        if lv >= 5:
            lines = []
            for part in parts(border.intersection(B)):
                if part.geom_type != 'LineString': continue
                lines += list(grid_parts(to_grid(part, P).simplify(EPS), P, 'line'))
            if lines: rec['bg'].append([6, 0x0132, 4, lines])
        out.append(rec)
        if i % 200 == 0: print(i, len(boxes), file=sys.stderr)
    json.dump(out, gzip.open(out_path, 'wt'), separators=(',', ':'))
    from collections import Counter
    for lv in sorted(set(levels)):
        rs = [r for r in out if r['level'] == lv]
        print('L%d parcels %d roads %d bg recs %d' % (lv, len(rs), sum(len(r['roads']) for r in rs),
              sum(len(b[3]) for r in rs for b in r['bg'])))

SHARD = None
if __name__ == '__main__':
    if len(sys.argv) > 4: SHARD = tuple(int(x) for x in sys.argv[4].split('/'))
    lv = [int(x) for x in sys.argv[3].split(',')] if len(sys.argv) > 3 else [1, 2, 3, 4, 5, 6]
    main(sys.argv[1], sys.argv[2], lv)
