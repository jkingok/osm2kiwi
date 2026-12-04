#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.13"
# dependencies = ["shapely==2.2.0"]
# ///
"""osm_names.py - OSM place + road names -> per-parcel KIWI name-frame content (open data only).

Out: {key: [[code, attr1, x, y, text, angle], ...]} (angle None for places).
Disc conventions (R24 survey, WA, levels 1-6):
  code 14 (slot 1) = place, barycentric: attr1 0xc120/0x8120, attr2 0x0134
  code 2 (slot 13) = road name, linear type C: attr1 0x8520/0x4520, attr2 0x0213,
    angle word 0x1600 | bearing (deg clockwise from north, text reading direction)
  Road names appear only at L1 (and L0); L2-L6 carry place names only.
  attr1 bits 15-14 look like per-display-scale flags: 0xc = both scales, 0x8 = detail only.
"""
import os, sys, pathlib  # noqa: E401  kiwi-tools path bootstrap: makes every src/<area>/ importable, sets KIWI_WORK
_REPO = next(p for p in pathlib.Path(__file__).resolve().parents if (p / "pyproject.toml").is_file())
sys.path[:0] = [str(d) for d in sorted((_REPO / "src").iterdir()) if d.is_dir() and str(d) not in sys.path]
os.environ.setdefault("KIWI_WORK", str(_REPO.parent))  # work folder: inputs and outputs live outside the repo
import json, gzip, pickle, sys, math, unicodedata
from collections import defaultdict
from shapely.geometry import box as sbox, LineString, Point
from shapely.strtree import STRtree
from shapely.ops import linemerge, unary_union
import osm_levels as OL

# which places are named at each level, and with which scale flags (0xc both / 0x8 detail)
def place_sel(lv, p):
    r, pop = p['rank'], p['pop']
    if p['place'] == 'lga': return 0x8 if lv == 3 else None          # council areas: L3 only
    if lv == 0: return 0xc if r <= 2 else 0x8
    if lv == 1: return (0xc if r <= 1 else 0x8) if r <= 3 else None
    if lv == 2: return (0xc if r <= 1 else 0x8) if r <= 2 and p['place'] != 'neighbourhood' else None
    if lv == 3: return (0xc if r <= 1 else 0x8) if r <= 1 or p['place'] == 'village' else None
    if lv == 4: return (0xc if r == 0 or pop >= 10000 else 0x8) if r <= 1 else None
    if lv == 5: return 0xc if pop >= 25000 else None
    if lv == 6: return 0xc if pop >= 1000000 else None
ROAD_NAMES = {0: {3, 5, 6, 7, 8, 11}, 1: {3, 5, 6, 7}}
SPACING = {0: 1400, 1: 1800}     # grid units between repeated labels on one road
MIN_LABEL = {0: 250, 1: 400}     # shortest piece worth labelling

# Label rules v2 (env HIER=mrwa_hier.pkl): which roads get a name label at L1, from the
# Main Roads road hierarchy (mrwa:road_hierarchy in wa_mrwa.osm.pbf). Factory L1 labels in
# Perth are 81% Primary/Regional/Distributor A/B, ours were 60% (Local Distributors, access
# roads, ramps 'X TO Y', bare refs '7'). Coarse-scale records (attr1 0x4520) for the top two
# hierarchy classes at double spacing, as the factory does.
import os
HIER = pickle.load(open(os.environ['HIER'], 'rb')) if os.environ.get('HIER') else None
L1_HIER = {'Primary Distributor', 'Regional Distributor', 'Distributor A', 'Distributor B'}
COARSE_HIER = {'Primary Distributor', 'Regional Distributor'}

# v2 place thinning (same switch): factory Perth L1 has ~1 suburb label per 2 km (attr1
# 0x8120) plus a sparser coarse-scale set (0x4120); L2 ~14 per parcel; L0 none. Greedy by
# (rank, -pop, name) with a minimum spacing in grid units per level: (detail, coarse|None).
PLACE_SPACING = {1: (800, 1400), 2: (750, None), 3: (700, None), 4: (600, None)}   # (superseded)
# Visual cells in degrees (lon, lat) per level: (detail cell, coarse cell | None).
PLACE_CELL = {1: ((1 / 32, 1 / 48), (1 / 16, 1 / 24)), 2: ((1 / 16, 1 / 24), None),
              3: ((1 / 8, 1 / 12), None), 4: ((1, 2 / 3), None)}
# Council-area labels (env LGA_PLACES=lga_places.pkl, Apple-style): at L3 urban councils
# (< LGA_MAX_KM2) compete with towns in the grid, ranked by ABS density like suburbs.
LGA_MAX_KM2 = 1000

# Prominence for thinning (env PLACE_RANK = pickle {locality name: score or (score, ...)}):
# ABS Census SAL population when available, else locality_rank.py's residential-street proxy.
PRANK = pickle.load(open(os.environ['PLACE_RANK'], 'rb')) if os.environ.get('PLACE_RANK') else None
def place_key_of(places):
    def key(j):
        p = places[j]
        if PRANK is None: return (p['rank'], -p['pop'], p['name'])
        v = PRANK.get(p['name'], 0); v = v[0] if isinstance(v, tuple) else v
        tier = 3 if p['place'] == 'lga' else min(p['rank'], 2)   # cities, towns, suburbs; councils fill gaps
        return (tier, -max(v, p['pop'] / 400.0), p['name'])   # then prominence
    return key

def label_ok(lv, r):
    """v2 rules (HIER set): L1 labels only Main Roads distributors; unmatched roads only if
    motorway/trunk/primary. No ramps at L0/L1."""
    if HIER is None: return True
    if r.get('link'): return False
    if lv != 1: return True
    h = HIER.get(r['id'])
    return h in L1_HIER if h else r['code'] in (3, 5)

def text(s):
    s = unicodedata.normalize('NFKD', s).upper()
    return ''.join(c for c in s if ord(c) < 256 and not unicodedata.combining(c)).strip()

def enc_pt(x, y, P):
    """Point in grid units -> encoded (x, y), choosing the basic parcel for integrated ones."""
    ix = iy = 0
    if P['_sub'][0][2] is not None:
        for i, j, sb in P['_sub']:
            if sb.covers(Point(x, y)): ix, iy = i, j; break
    return OL.ring_pts([(x, y)], ix, iy)[0]

def bearing(dx, dy, P, lat):
    gx = dx * P['unit'][0] * math.cos(math.radians(lat)); gy = dy * P['unit'][1]
    b = math.degrees(math.atan2(gx, gy)) % 180          # clockwise from north, eastward-reading
    if b > 170: b -= 180
    return int(round(b)) % 360

def main(boxes_path, out_path, levels):
    F = pickle.load(open('features.pkl', 'rb'))
    places = pickle.load(open('places.pkl', 'rb'))
    if os.environ.get('LGA_PLACES'):
        places += [p for p in pickle.load(open(os.environ['LGA_PLACES'], 'rb')) if p['km2'] < LGA_MAX_KM2]
    boxes = [b for b in json.load(open(boxes_path)) if b['level'] in levels]
    ptree = STRtree([Point(p['lon'], p['lat']) for p in places])
    named = defaultdict(list)
    for r in F['roads']:
        nm = text(r['name'] or (r['ref'] if r['code'] == 3 else ''))
        if HIER is not None and (nm.isdigit() or ' TO ' in nm): continue
        if nm and len(r['c']) > 1:
            if HIER is None: named[(r['code'], nm)].append(LineString(r['c'])); continue
            for lv in ROAD_NAMES:
                if label_ok(lv, r):
                    coarse = lv == 1 and HIER.get(r['id']) in COARSE_HIER
                    named[(lv, r['code'], nm, coarse)].append(LineString(r['c']))
    rkeys, rgeoms = [], []
    for key, ls in named.items():
        for g in OL.parts(linemerge(ls)):
            rkeys.append(key if HIER is not None else (None,) + key + (False,)); rgeoms.append(g)
    rtree = STRtree(rgeoms)
    out = {}; tot = defaultdict(int); place_key = place_key_of(places)
    for P in boxes:
        lv = P['level']; B = sbox(*P['box']); P['_sub'] = OL.subslots(P)
        recs = []; taken = {'d': [], 'c': []}; cells = {'d': set(), 'c': set()}
        for j in sorted(ptree.query(B), key=place_key):
            p = places[j]
            if not B.covers(Point(p['lon'], p['lat'])): continue
            fl = place_sel(lv, p)
            if fl is None: continue
            g = OL.to_grid(Point(p['lon'], p['lat']), P)
            x, y = enc_pt(g.x, g.y, P)
            if HIER is not None:
                if lv == 0: continue                                  # factory: no places at L0
                cs = PLACE_CELL.get(lv)
                if cs:
                    # one label per visual cell (the owner 2026-11-28): best-ranked place in each
                    # cell of a lon/lat grid aligned across parcels, unless it would sit on top
                    # of a neighbour-cell label (closer than 40% of a cell)
                    for sc, (cw, ch), a1 in ((('d', cs[0], 0x8120),) + ((('c', cs[1], 0x4120),) if cs[1] else ())):
                        c = (math.floor(p['lon'] / cw), math.floor(p['lat'] / ch))
                        if c in cells[sc]: continue
                        if any(abs(p['lon'] - a) < 0.4 * cw and abs(p['lat'] - b) < 0.4 * ch for a, b in taken[sc]): continue
                        cells[sc].add(c); taken[sc].append((p['lon'], p['lat']))
                        recs.append([14, a1 if cs[1] else (fl << 12) | 0x0120, x, y, text(p['name']), None])
                    continue
            recs.append([14, (fl << 12) | 0x0120, x, y, text(p['name']), None])
        if lv in ROAD_NAMES:
            lat = (P['box'][1] + P['box'][3]) / 2
            by = defaultdict(list); placed = defaultdict(list); coarse_nm = set()
            for j in rtree.query(B):
                klv, code, nm, coarse = rkeys[j]
                if klv not in (None, lv) or code not in ROAD_NAMES[lv]: continue
                by[nm].append(rgeoms[j])
                if coarse: coarse_nm.add(nm)
            for nm, gs in sorted(by.items()):
                cplaced = []
                g = OL.to_grid(unary_union(gs).intersection(B), P)
                for part in OL.parts(linemerge(g) if g.geom_type == 'MultiLineString' else g):
                    if part.geom_type != 'LineString' or part.length < MIN_LABEL[lv]: continue
                    n = max(1, int(part.length // SPACING[lv]))
                    for k in range(n):
                        d = part.length * (k + 0.5) / n
                        a = part.interpolate(max(0, d - 20)); b = part.interpolate(min(part.length, d + 20))
                        c = part.interpolate(d)
                        # dual carriageways and split ways: one label per stretch of road
                        if any(math.hypot(c.x - px, c.y - py) < SPACING[lv] * 0.6 for px, py in placed[nm]): continue
                        placed[nm].append((c.x, c.y))
                        x, y = enc_pt(c.x, c.y, P)
                        recs.append([2, 0x8520, x, y, nm, bearing(b.x - a.x, b.y - a.y, P, lat)])
                        if nm in coarse_nm and not any(math.hypot(c.x - px, c.y - py) < SPACING[lv] * 1.2 for px, py in cplaced):
                            cplaced.append((c.x, c.y))
                            recs.append([2, 0x4520, x, y, nm, bearing(b.x - a.x, b.y - a.y, P, lat)])
        if recs:
            out[str(P['key'])] = recs; tot[lv] += len(recs)
    json.dump(out, gzip.open(out_path, 'wt'), separators=(',', ':'))
    print(out_path, dict(tot))

if __name__ == '__main__':
    main(sys.argv[1], sys.argv[2], {int(x) for x in sys.argv[3].split(',')})
