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
    boxes = [b for b in json.load(open(boxes_path)) if b['level'] in levels]
    ptree = STRtree([Point(p['lon'], p['lat']) for p in places])
    named = defaultdict(list)
    for r in F['roads']:
        nm = text(r['name'] or (r['ref'] if r['code'] == 3 else ''))
        if nm and len(r['c']) > 1: named[(r['code'], nm)].append(LineString(r['c']))
    rkeys, rgeoms = [], []
    for (code, nm), ls in named.items():
        for g in OL.parts(linemerge(ls)):
            rkeys.append((code, nm)); rgeoms.append(g)
    rtree = STRtree(rgeoms)
    out = {}; tot = defaultdict(int)
    for P in boxes:
        lv = P['level']; B = sbox(*P['box']); P['_sub'] = OL.subslots(P)
        recs = []
        for j in sorted(ptree.query(B), key=lambda j: (places[j]['rank'], -places[j]['pop'])):
            p = places[j]
            if not B.covers(Point(p['lon'], p['lat'])): continue
            fl = place_sel(lv, p)
            if fl is None: continue
            g = OL.to_grid(Point(p['lon'], p['lat']), P)
            x, y = enc_pt(g.x, g.y, P)
            recs.append([14, (fl << 12) | 0x0120, x, y, text(p['name']), None])
        if lv in ROAD_NAMES:
            lat = (P['box'][1] + P['box'][3]) / 2
            by = defaultdict(list); placed = defaultdict(list)
            for j in rtree.query(B):
                code, nm = rkeys[j]
                if code in ROAD_NAMES[lv]: by[nm].append(rgeoms[j])
            for nm, gs in sorted(by.items()):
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
        if recs:
            out[str(P['key'])] = recs; tot[lv] += len(recs)
    json.dump(out, gzip.open(out_path, 'wt'), separators=(',', ':'))
    print(out_path, dict(tot))

if __name__ == '__main__':
    main(sys.argv[1], sys.argv[2], {int(x) for x in sys.argv[3].split(',')})
