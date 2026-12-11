#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.13"
# dependencies = ["numpy==2.5.3", "osmium==4.3.2", "shapely==2.2.0"]
# ///
"""osm_l0_roads.py - level-0 (street level) KIWI road data frames as a ROUTABLE network.

Open data only (OSM). Roads are cut into links with the shared link-ID table
(osm_link_ids.assign: same pbf -> same IDs as build/link_ids.tsv, REGION and /IDX), and
written the way the factory disc writes level 0 (decoded 2026-11-27, spec 7.2):

  MultiLink header 22 B: [mgmt][nodes][shape][addl][alt 0][preg 0][attr][A u4][B-A u2]
    attr = road class<<12 | link-ID flag (11) | navigable (7) | route-planning
    correspondence (4, roads that exist in REGION level 2). Link-ID differential is NOT
    omitted (bit6 = 0): mid nodes where a new link starts set change flag bit15 and carry
    the diff (link - A) in their additional record.
  Link shape data, one per node: [one-way code<<13 | n intermediate][x][y] + int8 offsets.
    one-way 1 = traffic in link (shape) direction, 2 = against (factory Kwinana Fwy check).
  Node record: [type 2b][on-boundary][parcel position 3b][xDC 4b][xML 12b][xNode 9b]
    [change flags: link type code 2-0, navigable node 5, link-ID change 15][addl offset D].
    Identical nodes inside a parcel form a ring (each points at the next). A node where a
    link leaves the parcel is on-boundary and points at the matching node of the
    neighbouring parcel. xDC is the display-class SLOT (15 - code), as on the disc.
  Additional node record: [link shape data offset D] (+ [diff] if bit15).
  Road header: Level of Route Planning Data = 2 (factory L0); 3 empty additional records.
  Integrated parcels: a node pair at every basic-parcel crossing (coords are per cell).
Non-routable roads (tracks, private, driveways, parking aisles) and ferries get IDs from
2,000,001 up (not in REGION / link_ids.tsv).

Street names / suburbs (tap-to-identify, address search; factory format decoded 2026-11-28):
  MultiLink header 24 B (mgmt bit15 = Street Address Information present, +22 = its size SWS).
  Each node that starts a link sets change flag bit11 and its additional record ends with a D
  offset (from the road frame top) to a Street Address Information record in the same
  MultiLink: [size 4|3][flags][admin name D][street name D], flags 0xe000 (same suburb and
  street both sides, street stored; 0x8000 when the road has no name), address type 0 (no
  house numbers). Name D offsets point into the parcel's name frame, which this script now
  writes too: code-14 slot = "A=SUBURB, STATE NAME" records, code-2 slot = the drawn
  road labels followed by "1=ROAD NAME" records; both hidden records have head
  [size][0x0420][0x0201][0x0201][x ffff][y 0][len] like the factory. Suburb = OSM locality
  (boundary=administrative, admin_level 9) containing the link midpoint (nearest if none).
  The factory has no place labels at level 0, so ours are left out of the L0 name frame.

usage: osm_l0_roads.py PBF BOXES_L0.json REGION_LOOKUP.tsv OUT.json.gz [LINK_IDS.tsv|-] [bbox]
       env NAMES=names_L0.json.gz LOCALITIES=localities.pkl (defaults)
       env LEVEL=1..4: the same routable MultiLinks for an upper display level (factory L1-L4
       carry link-ID ranges, navigable/correspondence flags and node refs too; hsz 22, no
       street address info, no name frame). Roads = that level's display classes (osm_levels
       ROADS, + ferries at L1-3); route-planning level 2/4/6/8; DP tolerance 6 (osm_levels EPS).
       BOXES may be a comma-separated list (e.g. wa_boxes_L1-6.json,perth_l2_div4.json).
"""
import os, sys, pathlib  # noqa: E401  kiwi-tools path bootstrap: makes every src/<area>/ importable, sets KIWI_WORK
_REPO = next(p for p in pathlib.Path(__file__).resolve().parents if (p / "pyproject.toml").is_file())
sys.path[:0] = [str(d) for d in sorted((_REPO / "src").iterdir()) if d.is_dir() and str(d) not in sys.path]
os.environ.setdefault("KIWI_WORK", str(_REPO.parent))  # work folder: inputs and outputs live outside the repo
import sys, json, gzip, pickle, struct, math, collections, base64, time, os
from shapely.geometry import box as sbox
from shapely.strtree import STRtree
import os
import osm_levels as OL
from osm_names import text as name_text
from osm_link_ids import assign

P2 = lambda v: struct.pack('>H', v & 0xffff)
P4 = lambda v: struct.pack('>I', v & 0xffffffff)
CODE = {'motorway': 3, 'trunk': 3, 'primary': 5, 'secondary': 6, 'tertiary': 7,
        'unclassified': 8, 'residential': 8, 'living_street': 8, 'road': 8, 'service': 11, 'track': 13}
ROAD_CLASS = {'motorway': 0, 'motorway_link': 0, 'trunk': 3, 'trunk_link': 3, 'primary': 3, 'primary_link': 3,
              'secondary': 6, 'secondary_link': 6, 'tertiary': 6, 'tertiary_link': 6,
              'unclassified': 4, 'road': 4, 'residential': 6, 'living_street': 6, 'service': 6}
# service roads were class 7 (= 'private road', spec 32.2) on Disc 1 and the unit warned
# 'this route uses private roads'; routable service roads are class 6 like residential.
# Non-routable driveways/private ways (extra_links) keep 7.
LEVEL2 = {'motorway', 'motorway_link', 'trunk', 'trunk_link', 'primary', 'primary_link',
          'secondary', 'secondary_link', 'tertiary', 'tertiary_link'}
EXTRA_ID0 = int(os.environ.get('EXTRA_ID0', '3000001'))   # first non-routable link ID; national routable IDs reach ~2.7M
LEVEL = int(os.environ.get('LEVEL', '0'))
RP_LEVEL = {0: 2, 1: 2, 2: 4, 3: 6, 4: 8}[LEVEL]
SHOW = None if LEVEL == 0 else OL.ROADS[LEVEL] | ({15} if LEVEL <= 3 else set())
SCALE_FLAG = 0xe000
TOL = 2.5 if LEVEL == 0 else OL.EPS    # DP tolerance between nodes, grid units (~2 m at L0)
MAX_NODES = 480; MAX_ML_BYTES = 7600; MAX_FRAME = 131000
ROAD_BUDGET = int(os.environ.get('ROAD_BUDGET', '70000'))
# Disc 2 panning crash (2026-11-29): factory L0 parcels never exceed 6,070 shape points (node +
# intermediate points, preburn_check 13). Cap at 90%: re-simplify, then drop, NON-navigable
# MultiLinks only (tracks, paths); navigable links and link IDs are frozen.
POINT_BUDGET = int(os.environ.get('POINT_BUDGET', '5460'))
ML_BUDGET, NODE_BUDGET = 827, 3087            # 90% of factory L0 MultiLinks / nodes
def ml_points(nodes): return sum(1 + len(n['inter']) for n in nodes)
def resimplify(nodes, tol):
    for a, b in zip(nodes, nodes[1:]):
        if not a['inter']: continue
        cur = a['xy']; seq = [cur]
        for dx, dy in a['inter']: cur = (cur[0] + dx, cur[1] + dy); seq.append(cur)
        seq.append(b['xy'])
        new = densify(dp(seq, tol)); inter = []; cur = new[0]
        for q in new[1:-1]: inter.append((q[0] - cur[0], q[1] - cur[1])); cur = q
        a['inter'] = inter
DROP_ORDER = {0: [13, 12, 11, 8], 1: [15, 7, 6], 2: [15, 6, 5], 3: [15, 5], 4: []}.get(LEVEL, [])   # display classes dropped (in order) if a frame overflows
# upper levels: 90% of the factory per-parcel road frame / MultiLinks / nodes / shape points (preburn_check FMAX, OMAX);
# a parcel that cannot fit even after DROP_ORDER keeps its plain (link-ID-less) frame
UP_BUDGET = {1: (109978, 1433, 4326, 4852), 2: (116220, 1393, 4802, 5341), 3: (107132, 1556, 3806, 5915), 4: (70740, 1071, 2504, 3505)}
INV = (15, 4095, 511)
DEBUG = collections.Counter() if os.environ.get('DEBUG') else None

def code_of(hw):
    return CODE.get(hw[:-5] if hw.endswith('_link') else hw)

# ------------------------------------------------------------------ links
ROUTE_LEVELS = os.environ.get('KIWI_ROUTE_LEVELS', os.path.join(os.environ['KIWI_WORK'], 'build/routing/link_route_levels.tsv'))

def region_links(path=ROUTE_LEVELS):
    """Link IDs that are in REGION at route level 2 or above (routing's exact membership:
    link_id_from, link_id_to, top_level_code); level 0 parcels are route level 2."""
    ids = set()
    for r in open(path):
        f = r.split('\t')
        if f[0] == 'link_id_from' or int(f[2]) < RP_LEVEL: continue
        ids.update(range(int(f[0]), int(f[1]) + 1))
    return ids

def build_links(pbf, tsv=None):
    ways, ll, use, segs = assign(pbf)
    in_region = region_links()
    if tsv:
        rows = [l.rstrip('\n').split('\t') for l in open(tsv)][1:]
        assert len(rows) == len(segs), ('link table size differs', len(rows), len(segs))
        for r, s in zip(rows, segs):
            assert int(r[0]) == s['link_id'] and int(r[1]) == ways[s['wi']][0] and int(r[2]) == s['seg'] \
                and int(r[3]) == s['rev'], ('link table mismatch at', r)
        print('link IDs identical to', tsv, len(rows), file=sys.stderr)
    links = []
    for s in segs:
        wid, refs, hw, ow, tags, cuts = ways[s['wi']]
        nodes = refs[s['a']:s['b'] + 1]
        if s['rev']: nodes = nodes[::-1]; ow = -ow
        rb = tags.get('junction') in ('roundabout', 'circular')
        lt = 0 if rb else 5 if hw.endswith('_link') else 2 if ow and hw in ('motorway', 'trunk') else 1
        nm = name_text(tags.get('name') or (tags.get('ref') or '' if code_of(hw) == 3 else ''))
        links.append(dict(id=s['link_id'], dc=code_of(hw), rc=ROAD_CLASS[hw], lt=lt, ow=ow, nav=1, name=nm,
                          corr=int(s['link_id'] in in_region), nodes=nodes, pts=[(ll[n][1], ll[n][0]) for n in nodes]))
    return links, {w[0] for w in ways}

def extra_links(F, routable_ways, start):
    disp = [r for r in F['roads'] if r['id'] not in routable_ways and len(r['c']) > 1]
    use = collections.Counter()
    for r in F['roads']: use.update(r['nodes'])
    out = []; lid = start
    for r in sorted(disp, key=lambda r: r['id']):
        cuts = [0] + [i for i in range(1, len(r['nodes']) - 1) if use[r['nodes'][i]] > 1] + [len(r['nodes']) - 1]
        dc = 13 if r['code'] == 13 else 11
        for a, b in zip(cuts, cuts[1:]):
            out.append(dict(id=lid, dc=dc, rc=9 if dc == 13 else 7, lt=1, ow=0, nav=0, corr=0, name=name_text(r.get('name') or ''),
                            nodes=r['nodes'][a:b + 1], pts=[tuple(p) for p in r['c'][a:b + 1]])); lid += 1
    for f in sorted(F['ferries'], key=lambda f: f['id']):
        if len(f['c']) < 2: continue
        out.append(dict(id=lid, dc=15, rc=10, lt=1, ow=0, nav=0, corr=0, name='', nodes=[None] * len(f['c']),
                        pts=[tuple(p) for p in f['c']])); lid += 1
    return out

# ------------------------------------------------------------------ cells
class Cells:
    """Every basic-parcel cell of every L0 parcel: (parcel idx, ix, iy, lon/lat box, grid origin, integrated)."""
    def __init__(self, boxes):
        self.cells = []
        for pi, P in enumerate(boxes):
            subs = OL.subslots(P)
            (ax, ay), (ux, uy) = P['anchor'], P['unit']
            for i, j, sb in subs:
                if sb is None:
                    self.cells.append((pi, 0, 0, tuple(P['box']), (0.0, 0.0), False))
                else:
                    x0, y0, x1, y1 = sb.bounds
                    self.cells.append((pi, i, j, (ax + x0 * ux, ay + y0 * uy, ax + x1 * ux, ay + y1 * uy), (x0, y0), True))
        self.tree = STRtree([sbox(*c[3]) for c in self.cells])

def clip_t(p0, p1, b):
    t0, t1 = 0.0, 1.0
    dx, dy = p1[0] - p0[0], p1[1] - p0[1]
    for p, q in ((-dx, p0[0] - b[0]), (dx, b[2] - p0[0]), (-dy, p0[1] - b[1]), (dy, b[3] - p0[1])):
        if p == 0:
            if q < 0: return None
        else:
            r = q / p
            if p < 0:
                if r > t1: return None
                t0 = max(t0, r)
            else:
                if r < t0: return None
                t1 = min(t1, r)
    return (t0, t1) if t1 - t0 > 1e-12 else None

def pieces(l, C):
    """Ordered pieces of a link: [cell, [(lon, lat, osm_node|None, param)]] along the link."""
    pts = l['pts']; xs = [p[0] for p in pts]; ys = [p[1] for p in pts]
    cand = C.tree.query(sbox(min(xs), min(ys), max(xs), max(ys)))
    cb = [(int(c), C.cells[c][3]) for c in cand]
    out = []
    for k in range(len(pts) - 1):
        p0, p1 = pts[k], pts[k + 1]; hits = []
        for c, b in cb:
            if max(p0[0], p1[0]) < b[0] or min(p0[0], p1[0]) > b[2] or max(p0[1], p1[1]) < b[1] or min(p0[1], p1[1]) > b[3]:
                continue
            t = clip_t(p0, p1, b)
            if t: hits.append((t[0], t[1], c))
        hits.sort()
        for t0, t1, c in hits:
            a = (p0[0] + (p1[0] - p0[0]) * t0, p0[1] + (p1[1] - p0[1]) * t0, l['nodes'][k] if t0 == 0 else None, k + t0)
            e = (p0[0] + (p1[0] - p0[0]) * t1, p0[1] + (p1[1] - p0[1]) * t1, l['nodes'][k + 1] if t1 == 1 else None, k + t1)
            if out and out[-1][0] == c and abs(out[-1][1][-1][3] - a[3]) < 1e-9:
                out[-1][1].append(e)
            else:
                out.append([c, [a, e]])
    return out

def dp(pts, tol):
    if len(pts) < 3: return pts
    (x0, y0), (x1, y1) = pts[0], pts[-1]
    dx, dy = x1 - x0, y1 - y0; L = math.hypot(dx, dy)
    best, bi = -1, 0
    for i in range(1, len(pts) - 1):
        x, y = pts[i]
        d = abs(dy * (x - x0) - dx * (y - y0)) / L if L else math.hypot(x - x0, y - y0)
        if d > best: best, bi = d, i
    if best <= tol: return [pts[0], pts[-1]]
    return dp(pts[:bi + 1], tol)[:-1] + dp(pts[bi:], tol)

def densify(pts):
    out = [pts[0]]
    for q in pts[1:]:
        p = out[-1]; n = max(1, math.ceil(max(abs(q[0] - p[0]), abs(q[1] - p[1])) / 127))
        for k in range(1, n):
            out.append((p[0] + round((q[0] - p[0]) * k / n), p[1] + round((q[1] - p[1]) * k / n)))
        out.append(q)
    return out

# ------------------------------------------------------------------ MultiLink layout
def chain_vertices(items, C, P, nuse):
    """items: [(cell, link, piece_pts, cut_in, cut_out)] -> vertex list.
    vertex = dict(g=(gx,gy) grid float, cell=c, key=osm node|None, cut=cut id|None, link=id of the
    link that FOLLOWS this vertex, node=bool)"""
    (ax, ay), (ux, uy) = P['anchor'], P['unit']
    V = []
    for ii, (c, l, seg, cut_in, cut_out) in enumerate(items):
        for k, (lon, lat, n, _) in enumerate(seg):
            v = dict(g=((lon - ax) / ux, (lat - ay) / uy), cell=c, key=n, cut=None, link=l['id'], lt=l['lt'], ow=l['ow'],
                     corr=l['corr'], node=False)
            if k == 0:
                v['node'] = True; v['cut'] = cut_in
                if V and V[-1]['cell'] == c and n is not None and V[-1]['key'] == n:
                    if LEVEL and nuse[n] <= 2 and V[-1]['cut'] is None and (V[-1]['lt'], V[-1]['ow']) == (l['lt'], l['ow']):
                        V[-1]['node'] = False; continue     # upper levels: link-ID range runs on (factory L1-L4)
                    V[-1].update(link=l['id'], lt=l['lt'], ow=l['ow'], newlink=True); continue   # link boundary
                if V: v['newlink'] = V[-1]['link'] != l['id']
            if k == len(seg) - 1:
                v['node'] = True; v['cut'] = cut_out
            if n is not None and nuse[n] > (2 if LEVEL else 1): v['node'] = True
            V.append(v)
    return V

def cell_xy(g, cell, C):
    _, i, j, _, (ox, oy), integ = C.cells[cell]
    if not integ:
        return (min(max(round(g[0]), 0), 4096), min(max(round(g[1]), 0), 4096))
    return ((i << 13) | min(max(round(g[0] - ox), 0), 4096), (j << 13) | min(max(round(g[1] - oy), 0), 4096))

def ml_nodes(V, C):
    """Vertex list -> [node dict(xy, inter=[(dx,dy)], ...)] with simplified, densified shapes."""
    idx = [k for k, v in enumerate(V) if v['node']]
    if idx[0] != 0: idx = [0] + idx
    if idx[-1] != len(V) - 1: idx.append(len(V) - 1)
    out = []
    for a, b in zip(idx, idx[1:] + [None]):
        v = V[a]; xy = cell_xy(v['g'], v['cell'], C)
        nd = dict(v); nd['xy'] = xy; nd['inter'] = []
        nd['span'] = max(V[k]['link'] for k in range(a, b)) if b is not None else v['link']   # last link ID before next node
        if b is not None and V[b]['cell'] == v['cell']:
            seq = [cell_xy(V[k]['g'], v['cell'], C) for k in range(a, b + 1)]
            seq = densify(dp(seq, TOL))
            inter = []; cur = seq[0]
            for q in seq[1:-1]:
                inter.append((q[0] - cur[0], q[1] - cur[1])); cur = q
            # last step to the next node must fit too: densify guaranteed it
            nd['inter'] = inter[:1023]
        out.append(nd)
    return out

def ml_size(nodes):
    # header 24, per node: shape + node record + addl (shape off, [diff], street address off),
    # plus at most one 8-byte street address record per distinct link (upper bound)
    if LEVEL: return 22 + sum(6 + 2 * len(n['inter']) + 8 + 2 + (2 if n.get('newlink') else 0) for n in nodes)
    return 24 + sum(6 + 2 * len(n['inter']) + 8 + 2 + (2 if n.get('newlink') else 0) + 2 for n in nodes) \
        + sum(addr_rec_size(k) for k in {ADDR_KEY(n['link']) for n in nodes[:-1]})
ADDR_KEY = lambda lid: lid       # set in main: link -> (suburb, street, house numbers | None)
HN_ON = True                     # per parcel: False drops house numbers (never geometry) to fit caps
def addr_rec_size(k):
    hn = k[2] if isinstance(k, tuple) and len(k) > 2 else None
    return 8 + (4 * ((hn[0] > 0) + (hn[1] > 0)) if hn else 0)

# House numbers (spec 7.2.2.1.1.8.3.3 Type C, as factory L0: one record per link, per side
# [start, end] with parity 1 odd / 2 even / 3 mixed). G-NAF points snapped to link IDs
# (src/index/link_snap.py, name-matched only) -> env HOUSE_NUMBERS=gnaf_hn.tsv.gz.
HN = {}
def load_house_numbers(path, LINK):
    import numpy as np, shapely
    rows = collections.defaultdict(list)
    with gzip.open(path, 'rt') as f:
        next(f)
        for line in f:
            lid, num, lat, lon = line.split('\t'); lid = int(lid); num = int(num)
            if lid in LINK and 0 < num <= 32767 and LINK[lid]['name']: rows[lid].append((num, float(lon), float(lat)))
    ids = list(rows)
    from shapely.geometry import LineString
    lines = np.array([LineString([p[:2] for p in LINK[i]['pts']] * (1 if len(LINK[i]['pts']) > 1 else 2)) for i in ids], dtype=object)
    li = np.repeat(np.arange(len(ids)), [len(rows[i]) for i in ids])
    pts = shapely.points([(lo, la) for i in ids for _, lo, la in rows[i]])
    t = shapely.line_locate_point(lines[li], pts)
    L = shapely.length(lines)[li]
    a = shapely.line_interpolate_point(lines[li], np.maximum(t - 1e-6, 0))
    b = shapely.line_interpolate_point(lines[li], np.minimum(t + 1e-6, L))
    ax, ay = shapely.get_x(a), shapely.get_y(a); bx, by = shapely.get_x(b), shapely.get_y(b)
    px, py = shapely.get_x(pts), shapely.get_y(pts)
    cross = (bx - ax) * (py - ay) - (by - ay) * (px - ax)        # > 0: left of the link direction
    k = 0
    for j, i in enumerate(ids):
        side = {0: [], 1: []}
        for num, _, _ in rows[i]:
            side[0 if cross[k] > 0 else 1].append((t[k], num)); k += 1
        out = []
        for sd in (0, 1):
            v = sorted(side[sd])
            if not v: out += [0, 0, 0]; continue
            par = {n & 1 for _, n in v}; par = 3 if len(par) == 2 else 1 if 1 in par else 2
            out += [par, v[0][1], v[-1][1]]
        HN[i] = (out[0], out[3], out[1], out[2], out[4], out[5])     # (lpar, rpar, ls, le, rs, re)

def split_ml(nodes):
    """Split a node list at shared nodes to respect MultiLink limits."""
    out = []; cur = []
    for n in nodes:
        cur.append(n)
        if (len(cur) >= MAX_NODES or ml_size(cur) > MAX_ML_BYTES) and len(cur) >= 2:
            out.append(cur); nxt = dict(n); nxt['newlink'] = False; cur = [nxt]
    if len(cur) >= 2: out.append(cur)
    return out

# ------------------------------------------------------------------ encoding
ADMIN_FMT = 'A=%s'   # sub = 'SUBURB, STATE NAME' (factory: A=SUBURB[, CITY], STATE NAME)
HIDDEN = 0x0420, 0x0201, 0x0201

def name_rec(txt, head):
    t = txt.encode('latin-1', 'replace')[:120]; t += b'\0' * (len(t) % 2)
    rec = head + P2(len(t) // 2) + t
    return P2((len(rec) + 2) // 2) + rec

NAME_CAP = int(os.environ.get('NAME_CAP_L0', '14196'))   # 90% of the factory L0 name frame maximum (15,774 B)

def name_frame(labels, admins, streets):
    """L0 name frame within NAME_CAP: drawn road labels are dropped first as repeats (same text: the first kept), then
    from the end of the list; the hidden admin (A=) and street (1=) records that addresses point at always stay."""
    fr = name_frame_all(labels, admins, streets)
    if len(fr[0]) <= NAME_CAP: return fr
    seen = set(); keep = []
    for lb in labels:
        if lb[0] == 2 and lb[4] in seen: continue
        seen.add(lb[4]); keep.append(lb)
    fr = name_frame_all(keep, admins, streets)
    while len(fr[0]) > NAME_CAP and any(lb[0] == 2 for lb in keep):
        drop = max(i for i, lb in enumerate(keep) if lb[0] == 2)
        n = max(1, (len(fr[0]) - NAME_CAP) // 40)             # about one label per 40 bytes over
        for _ in range(n):
            idx = [i for i, lb in enumerate(keep) if lb[0] == 2]
            if not idx: break
            keep.pop(idx[-1])
        fr = name_frame_all(keep, admins, streets)
    return fr

def name_frame_all(labels, admins, streets):
    """L0 name frame: drawn road labels (code 2) + hidden admin (code 14) and street (code 2)
    records. Returns (frame bytes, {admin: D}, {street: D})."""
    hid = P2(HIDDEN[0]) + P2(HIDDEN[1]) + P2(HIDDEN[2]) + P2(0xffff) + P2(0)
    by = collections.defaultdict(list); tag = {}
    for code, a1, x, y, txt, ang in labels:
        if code != 2 or not txt: continue                   # no place labels at L0 (factory)
        by[2].append((None, name_rec(txt, P2(a1) + P2(0x0213) + P2(0) + P2(x) + P2(y) + P2(0x1600 | (ang % 360)))))
    for a in admins: by[14].append((('a', a), name_rec(ADMIN_FMT % a, hid)))
    for st in streets: by[2].append((('s', st), name_rec('1=' + st, hid)))
    out = bytearray(P2(33)); body = bytearray(); D = {}
    for i in range(16):
        rs = by.get(15 - i)
        if not rs: out += P2(0xffff) + P2(0); continue
        out += P2((66 + len(body)) // 2) + P2(len(rs))
        for k, r in rs:
            if k: D[k] = (66 + len(body)) // 2
            body += r
    fr = bytes(out + body); fr += b'\0' * (-len(fr) % 32)
    assert len(fr) < 131072, len(fr)
    return fr, {k[1]: v for k, v in D.items() if k[0] == 'a'}, {k[1]: v for k, v in D.items() if k[0] == 's'}

def encode_frame(slots, refs, nav_ok, addr=None):
    """slots: {slot: [ml]}; ml = dict(attr, A, diffmax, nodes); refs[(slot, mi, ni)] = (bnd, pos, xdc, xml, xn).
    addr(link_id) -> (admin D, street D|None) or None: street address info for that link."""
    hdr = bytearray(P2(42) + P2(0xffff) + bytes([16, 3]) + P2(RP_LEVEL << 10))
    recs = [(0xffff, 0)] * 16; data = bytearray()
    for slot in sorted(slots):
        mls = slots[slot]
        recs[slot] = ((84 + len(data)) // 2, len(mls))
        data += P2(SCALE_FLAG)
        for mi, ml in enumerate(mls):
            base = 84 + len(data); nodes = ml['nodes']; nn = len(nodes); hsz = 24 if addr else 22
            shape = bytearray(); shp_off = []
            for n in nodes:
                shp_off.append(base + hsz + len(shape))
                oc = 1 if n['ow'] > 0 else 2 if n['ow'] < 0 else 0
                shape += P2((oc << 13) | len(n['inter'])) + P2(n['xy'][0]) + P2(n['xy'][1])
                shape += b''.join(struct.pack('>bb', dx, dy) for dx, dy in n['inter'])
            addl_start = base + hsz + len(shape) + 8 * nn
            # street address records, one per distinct (admin, street) among the links here
            akey = [addr(n['link']) if addr and ni < nn - 1 else None for ni, n in enumerate(nodes)]
            addl_len = sum(2 + (2 if (ni and ni < nn - 1 and n.get('newlink')) else 0) + (2 if akey[ni] else 0)
                           for ni, n in enumerate(nodes))
            sai = bytearray(); sai_at = {}
            for k in akey:
                if k and k not in sai_at:
                    sai_at[k] = (addl_start + addl_len + len(sai)) // 2
                    adm, st, hn = k
                    if st is None: sai += P2(3) + P2(0x8000) + P2(adm)
                    elif not hn: sai += P2(4) + P2(0xe000) + P2(adm) + P2(st)
                    else:
                        lp, rp, ls, le, rs, re = hn
                        nums = ([ls, le] if lp else []) + ([rs, re] if rp else [])
                        sai += P2(4 + len(nums)) + P2(0xe000 | lp << 10 | rp << 8 | 3 << 5) + P2(adm) + P2(st) + b''.join(P2(x) for x in nums)
            nrec = bytearray(); addl = bytearray()
            for ni, n in enumerate(nodes):
                t = 1 if ni == 0 else 2 if ni == nn - 1 else 0
                bnd, pos, xdc, xml, xn = refs.get((slot, mi, ni), (0, 0) + INV)
                na = (t << 30) | (bnd << 29) | (pos << 25) | (xdc << 21) | (xml << 9) | xn
                cf = n['lt'] & 7
                if n['corr'] and n['key'] is not None and nav_ok(n['key']): cf |= 0x20
                rec = P2((shp_off[ni]) // 2)
                if t == 0 and n.get('newlink'):
                    cf |= 0x8000; rec += P2(n['link'] - ml['A'])
                if akey[ni]:
                    cf |= 0x800; rec += P2(sai_at[akey[ni]])
                nrec += P4(na) + P2(cf) + P2((addl_start + len(addl)) // 2)
                addl += rec
            assert len(addl) == addl_len
            body = bytes(shape + nrec + addl + sai)
            size = hsz + len(body)
            assert size <= 8190 and nn <= 511, size
            h = P4(((size // 2) << 16) | (0x8000 if addr else 0) | (hsz // 2)) + P2(nn) + P2(len(shape) // 2) + P2(len(addl) // 2) + P2(0) + P2(0)
            h += P2(ml['attr']) + P4(ml['A']) + P2(ml['B'] - ml['A']) + (P2(len(sai) // 2) if addr else b'')
            data += h + body
    for o, c in recs: hdr += P2(o) + P2(c)
    for _ in range(3): hdr += P2(0xffff) + P2(0)
    return bytes(hdr + data)

# ------------------------------------------------------------------ main
def main(pbf, boxes_path, lookup_path, out_path, tsv=None, bbox=None):
    t0 = time.time()
    if os.environ.get('EXTRA_PKL'):       # AU: precomputed by au_extra_links.py (saves ~6 GB)
        if os.environ.get('LINKS_PKL'):    # AU shards: routable links of the whole extract, made once (--dump-links)
            links = pickle.load(open(os.environ['LINKS_PKL'], 'rb'))
        else:
            links, rways = build_links(pbf, None if tsv in (None, '-') else tsv); del rways
        nr = len(links)
        links += pickle.load(open(os.environ['EXTRA_PKL'], 'rb'))
    else:
        F = pickle.load(open('features.pkl', 'rb'))
        links, rways = build_links(pbf, None if tsv in (None, '-') else tsv)
        nr = len(links)
        links += extra_links(F, rways, EXTRA_ID0)
    if bbox:                               # AU: keep only links touching this chunk (IDs are national)
        bb0 = [float(v) for v in bbox.split(',')]; m = 0.05
        def touch(l):
            xs = [p[0] for p in l['pts']]; ys = [p[1] for p in l['pts']]
            return max(xs) >= bb0[0] - m and min(xs) <= bb0[2] + m and max(ys) >= bb0[1] - m and min(ys) <= bb0[3] + m
        links = [l for l in links if touch(l)]; nr = sum(1 for l in links if l['nav'])
        import gc; gc.collect()
    links.sort(key=lambda l: l['id'])
    if SHOW is not None:
        links = [l for l in links if l['dc'] in SHOW]
        print('level %d: %d links of classes %s' % (LEVEL, len(links), sorted(SHOW)), file=sys.stderr)
    import numpy as np, shapely
    from shapely.geometry import Point
    locs = pickle.load(open(os.environ.get('LOCALITIES', 'localities.pkl'), 'rb'))
    locs = [(name_text(n), g) for lv, n, g in locs if lv in ('9', '10')]
    ltree = STRtree([g for n, g in locs])
    mids = []
    for l in links:
        p = l['pts']; mids.append(Point(p[len(p) // 2]) if len(p) > 2 else Point((p[0][0] + p[-1][0]) / 2, (p[0][1] + p[-1][1]) / 2))
    mids = np.array(mids, dtype=object)             # object array even when the shard has no links (open sea)
    li, gi = ltree.query(mids, predicate='within')
    sub = {}
    for a, b in zip(li, gi): sub.setdefault(int(a), int(b))
    miss = [k for k in range(len(links)) if k not in sub]
    if miss:
        _, near = ltree.query_nearest([mids[k] for k in miss], return_distance=False)
        for a, b in zip(miss, near): sub.setdefault(a, int(b))      # nearest locality (coast, islands)
    # state of each link (midpoint in a state polygon, else the nearest), for 'A=SUBURB, STATE NAME'
    states = pickle.load(open(os.environ.get('STATES', 'states.pkl'), 'rb'))     # [(NAME, polygon)]
    stree = STRtree([g for n, g in states])
    si, sg = stree.query(mids, predicate='within'); lst = {}
    for a, b in zip(si, sg): lst.setdefault(int(a), int(b))
    smiss = [k for k in range(len(links)) if k not in lst]
    if smiss:
        _, near = stree.query_nearest([mids[k] for k in smiss], return_distance=False)
        for a, b in zip(smiss, near): lst.setdefault(a, int(b))
    for k, l in enumerate(links):
        st = states[lst[k]][0] if k in lst else 'AUSTRALIA'
        l['sub'] = '%s, %s' % (locs[sub[k]][0], st) if k in sub else st
    LINK = {l['id']: l for l in links}
    global ADDR_KEY
    ADDR_KEY = lambda lid: (LINK[lid]['sub'], LINK[lid]['name'], HN.get(lid) if HN_ON else None)
    if LEVEL == 0 and os.environ.get('HOUSE_NUMBERS'):
        load_house_numbers(os.environ['HOUSE_NUMBERS'], LINK)
        both = [h for h in HN.values() if h[0] and h[1]]
        print('house numbers: %d links, %d with both sides, of which odd/even split by side %d, mixed side %d (%.0fs)'
              % (len(HN), len(both), sum(1 for h in both if {h[0], h[1]} == {1, 2}), sum(1 for h in both if 3 in h[:2]), time.time() - t0), file=sys.stderr)
    print('suburbs: %d links, %d outside any locality (nearest used) (%.0fs)' % (len(links), len(miss), time.time() - t0), file=sys.stderr)
    labels = json.load(gzip.open(os.environ.get('NAMES', 'names_L0.json.gz'), 'rt')) if LEVEL == 0 else {}
    print('links: routable %d, extra %d (%.0fs)' % (nr, len(links) - nr, time.time() - t0), file=sys.stderr)
    nuse = collections.Counter(); corr_ends = set()
    for l in links:
        for n in set(l['nodes']):
            if n is not None: nuse[n] += 1
        if l['corr']: corr_ends.update((l['nodes'][0], l['nodes'][-1]))
    boxes = [b for bp in boxes_path.split(',') for b in json.load(open(bp)) if b['level'] == LEVEL]
    if bbox:
        bb = [float(v) for v in bbox.split(',')]
        boxes = [b for b in boxes if b['box'][2] > bb[0] and b['box'][0] < bb[2] and b['box'][3] > bb[1] and b['box'][1] < bb[3]]
    C = Cells(boxes)
    print('parcels %d cells %d (%.0fs)' % (len(boxes), len(C.cells), time.time() - t0), file=sys.stderr)

    # 1. pieces -> chains (per parcel), continuing along consecutive link IDs of a stroke
    chains = collections.defaultdict(list)
    cut_seq = 0
    prev = None          # (link, last piece cell, chain, last piece end param)
    for l in links:
        ps = pieces(l, C)
        if not ps: prev = None; continue
        # cut ids between consecutive pieces of this link (contiguous only)
        cuts_in = [None] * len(ps); cuts_out = [None] * len(ps)
        for k in range(len(ps) - 1):
            if abs(ps[k][1][-1][3] - ps[k + 1][1][0][3]) < 1e-9 and ps[k][1][-1][2] is None:
                cut_seq += 1; cuts_out[k] = cuts_in[k + 1] = cut_seq
        for k, (c, seg) in enumerate(ps):
            pi = C.cells[c][0]
            item = (c, l, seg, cuts_in[k], cuts_out[k])
            if k == 0 and prev is not None:
                pl, pchain = prev
                if (l['id'] == pl['id'] + 1 and pl['nodes'][-1] is not None and seg[0][2] == pl['nodes'][-1]
                        and pchain['parcel'] == pi and pchain['items'][-1][2][-1][2] == seg[0][2]
                        and (l['dc'], l['rc'], l['nav'], l['corr']) == (pl['dc'], pl['rc'], pl['nav'], pl['corr'])):
                    pchain['items'].append(item); prev = (l, pchain); continue
            if k > 0 and cuts_in[k] is not None and prev[1]['parcel'] == pi:
                prev[1]['items'].append(item); prev = (l, prev[1]); continue      # basic-cell crossing
            if DEBUG is not None and k == 0 and prev is not None:
                pl, pchain = prev
                why = ('id' if l['id'] != pl['id'] + 1 else 'endnode' if pl['nodes'][-1] is None or seg[0][2] != pl['nodes'][-1]
                       else 'parcel' if pchain['parcel'] != pi else 'lastpt' if pchain['items'][-1][2][-1][2] != seg[0][2] else 'attr')
                DEBUG[why] += 1
            elif DEBUG is not None: DEBUG['prev None' if k == 0 else 'k>0'] += 1
            ch = dict(parcel=pi, dc=l['dc'], rc=l['rc'], nav=l['nav'], corr=l['corr'], items=[item])
            chains[pi].append(ch); prev = (l, ch)
        if ps[-1][1][-1][2] is None: prev = None            # link ends outside / on a cut
    if DEBUG is not None: print('chain starts', DEBUG, file=sys.stderr)
    print('chains: %d parcels (%.0fs)' % (len(chains), time.time() - t0), file=sys.stderr)

    # 2. chains -> MultiLinks per parcel, frame-size budget
    lookup = [r.rstrip('\n').split('\t') for r in open(lookup_path)][1:]
    regs = [(int(r[1]), float(r[2]), float(r[3]), float(r[4]), float(r[5])) for r in lookup if r[0] == str(RP_LEVEL)]
    layout = {}
    dropped = collections.Counter()
    for pi, chs in chains.items():
        P = boxes[pi]; by = collections.defaultdict(list)
        for ch in chs:
            V = chain_vertices(ch['items'], C, P, nuse)
            for nodes in split_ml(ml_nodes(V, C)):
                lids = [n['span'] for n in nodes[:-1]] + [n['link'] for n in nodes[:-1]] or [nodes[0]['link']]
                A, B = min(lids), max(lids)
                if B - A > 65535: continue
                nodes[0]['newlink'] = False
                attr = (ch['rc'] << 12) | 0x800 | (0x80 if ch['nav'] else 0) | (0x10 if ch['corr'] else 0)
                by[ch['dc']].append(dict(attr=attr, A=A, B=B, nodes=nodes))
        for dc in by: by[dc].sort(key=lambda m: m['A'])
        def fsize(): return 84 + sum(2 + sum(ml_size(m['nodes']) for m in mls) for mls in by.values())
        if fsize() > MAX_FRAME:
            print('  frame %s over budget: %s' % (P['key'], {dc: (len(m), sum(ml_size(x['nodes']) for x in m), sum(len(x['nodes']) for x in m), sum(len(n['inter']) for x in m for n in x['nodes']), sum(bool(n.get('cut')) for x in m for n in x['nodes'])) for dc, m in by.items()}), file=sys.stderr)
        # Parcel budget (Disc 1 crash: factory parcels never exceed ~128 KiB; the road frame here
        # gets ROAD_BUDGET so background + names fit beside it). Thin MultiLinks of the minor
        # classes, non-navigable and smallest first, before dropping any class wholesale.
        global HN_ON
        HN_ON = True
        if LEVEL == 0 and HN and fsize() > ROAD_BUDGET:
            HN_ON = False; dropped['house numbers off'] += 1       # numbers go before any geometry
        if LEVEL == 0 and fsize() > ROAD_BUDGET:
            cand = sorted(((DROP_ORDER.index(dc), bool(m['attr'] & 0x80), ml_size(m['nodes']), dc, m['A'], m['B'], id(m))   # link IDs break ties (id() alone made the build non-deterministic)
                           for dc in DROP_ORDER if dc in by for m in by[dc] if not m['attr'] & 0x80))
            # never a navigable MultiLink (routing freeze, the owner 2026-11-28): the background
            # frame shrinks instead (kiwi_build_levels PARCEL_CAP)
            gone = set(); total = fsize()
            for _, _, sz, dc, _, _, mid in cand:
                if total <= ROAD_BUDGET: break
                gone.add(mid); total -= sz; dropped['ml %d' % dc] += 1
            for dc in list(by):
                by[dc] = [m for m in by[dc] if id(m) not in gone]
                if not by[dc]: del by[dc]
        if LEVEL == 0:
            allm = [m for mls in by.values() for m in mls]
            tot = lambda: (len(allm), sum(len(m['nodes']) for m in allm), sum(ml_points(m['nodes']) for m in allm))
            if tot()[2] > POINT_BUDGET:
                for tol in (6, 12, 25, 50, 100, 200):
                    for m in allm:
                        if not m['attr'] & 0x80: resimplify(m['nodes'], tol)
                    dropped['simplified tol %d' % tol] += 1
                    if tot()[2] <= POINT_BUDGET: break
            if any(v > c for v, c in zip(tot(), (ML_BUDGET, NODE_BUDGET, POINT_BUDGET))):
                for m in sorted((m for m in allm if not m['attr'] & 0x80), key=lambda m: -ml_points(m['nodes'])):
                    if all(v <= c for v, c in zip(tot(), (ML_BUDGET, NODE_BUDGET, POINT_BUDGET))): break
                    allm.remove(m); dropped['ml dropped for points'] += 1
                keep = {id(m) for m in allm}
                for dc in list(by):
                    by[dc] = [m for m in by[dc] if id(m) in keep]
                    if not by[dc]: del by[dc]
            if tot()[2] > POINT_BUDGET:          # last resort: shape points of navigable links too (geometry only:
                for tol in (6, 12, 25, 50):       # nodes, link IDs and attributes are untouched)
                    for m in allm: resimplify(m['nodes'], tol)
                    dropped['navigable simplified tol %d' % tol] += 1
                    if tot()[2] <= POINT_BUDGET: break
            if any(v > c for v, c in zip(tot(), (ML_BUDGET, NODE_BUDGET, POINT_BUDGET))):
                print('  parcel %s still over object budget %s (navigable only)' % (P['key'], tot()), file=sys.stderr)
        if LEVEL in UP_BUDGET:
            fb, mb, nb, pb = UP_BUDGET[LEVEL]
            def over():
                ms = [m for v in by.values() for m in v]
                return fsize() > fb or len(ms) > mb or sum(len(m['nodes']) for m in ms) > nb or \
                       sum(ml_points(m['nodes']) for m in ms) > pb
            for dc in DROP_ORDER:
                if not over(): break
                if dc in by: dropped[dc] += 1; del by[dc]
            if over(): dropped['parcel'] += 1; continue      # keep the plain frame
        for dc in DROP_ORDER:
            if fsize() <= MAX_FRAME: break
            if dc in by: dropped[dc] += 1; del by[dc]
        for dc in list(by):
            if len(by[dc]) > 4095: by[dc] = by[dc][:4095]
        if LEVEL and fsize() > MAX_FRAME:
            dropped['parcel'] += 1; continue      # link IDs must be sequential within a MultiLink, so
                                                  # one per OSM way: too big here; keep the plain frame
        b = P['box']
        layout[pi] = dict(slots={15 - dc: mls for dc, mls in by.items()}, hn=HN_ON,
                          regions=[r[0] for r in regs if not (b[2] < r[3] or b[0] > r[4] or b[3] < r[2] or b[1] > r[1])])
    print('layout done, frames that dropped classes:', dict(dropped), '(%.0fs)' % (time.time() - t0), file=sys.stderr)

    # 3. references: rings of identical nodes per parcel, boundary partners across parcels
    cutpos = {}
    ring = collections.defaultdict(list)
    for pi, L in layout.items():
        for slot, mls in L['slots'].items():
            for mi, ml in enumerate(mls):
                for ni, n in enumerate(ml['nodes']):
                    if n['key'] is not None: ring[(pi, n['key'])].append((slot, mi, ni))
                    if n.get('cut') is not None: cutpos.setdefault(n['cut'], []).append((pi, slot, mi, ni, n))
    refs = collections.defaultdict(dict)
    nring = nbnd = 0
    for (pi, key), mem in ring.items():
        if len(mem) < 2: continue
        for a, b in zip(mem, mem[1:] + mem[:1]):
            refs[pi][a] = (0, 0) + b; nring += 1
    for cid, mem in cutpos.items():
        if len(mem) != 2: continue
        (pa, sa, ma, na_, va), (pb, sb, mb, nb_, vb) = mem
        if pa == pb: continue                                   # basic-cell crossing in one parcel
        for (p, s, m, n, v), (q, s2, m2, n2, _) in (((pa, sa, ma, na_, va), (pb, sb, mb, nb_, vb)),
                                                    ((pb, sb, mb, nb_, vb), (pa, sa, ma, na_, va))):
            bp, bq = boxes[p]['box'], boxes[q]['box']
            cx = 1 if bq[0] >= bp[2] - 1e-12 else -1 if bq[2] <= bp[0] + 1e-12 else 0
            cy = 1 if bq[1] >= bp[3] - 1e-12 else -1 if bq[3] <= bp[1] + 1e-12 else 0
            pos = {(0, 1): 0, (1, 1): 1, (1, 0): 2, (1, -1): 3, (0, -1): 4, (-1, -1): 5, (-1, 0): 6, (-1, 1): 7}.get((cx, cy))
            if pos is None: continue
            refs[p][(s, m, n)] = (1, pos, s2, m2, n2); nbnd += 1
    print('refs: ring %d, boundary %d (%.0fs)' % (nring, nbnd, time.time() - t0), file=sys.stderr)

    # 4. encode
    nav_ok = lambda key: key in corr_ends
    out = {}; tot = 0; nml = 0
    for pi, L in layout.items():
        key = str(boxes[pi]['key'])
        if not L['slots']:
            if LEVEL == 0 and key in labels:
                nf, _, _ = name_frame(labels[key], [], [])
                out[key] = dict(road='', name=base64.b64encode(nf).decode(), regions=L['regions'])
            continue
        used = {LINK[n['link']]['id'] for mls in L['slots'].values() for ml in mls for n in ml['nodes'][:-1]}
        admins = sorted({LINK[i]['sub'] for i in used}); streets = sorted({LINK[i]['name'] for i in used} - {''})
        nf, AD, SD = name_frame(labels.get(key, []), admins, streets) if LEVEL == 0 else (b'', {}, {})
        hn_on = L.get('hn', False)
        addr = lambda lid: (AD[LINK[lid]['sub']], SD.get(LINK[lid]['name']),
                            HN.get(lid) if hn_on and SD.get(LINK[lid]['name']) is not None else None)
        fr = encode_frame(L['slots'], refs[pi], nav_ok, addr if LEVEL == 0 else None)
        assert len(fr) < 131072, len(fr)
        out[key] = dict(road=base64.b64encode(fr).decode(), regions=L['regions'], rp=RP_LEVEL)
        if LEVEL == 0: out[key]['name'] = base64.b64encode(nf).decode()
        tot += len(fr); nml += sum(len(m) for m in L['slots'].values())
    for b in boxes:                                   # parcels with labels but no roads
        key = str(b['key'])
        if LEVEL == 0 and key in labels and key not in out and any(r[0] == 2 for r in labels[key]):
            nf, _, _ = name_frame(labels[key], [], []); bx = b['box']
            out[key] = dict(road='', name=base64.b64encode(nf).decode(),
                            regions=[r[0] for r in regs if not (bx[2] < r[3] or bx[0] > r[4] or bx[3] < r[2] or bx[1] > r[1])])
    if os.environ.get('AU_CORE'):          # AU chunking: margin parcels only resolve boundary refs
        cw, cs, ce, cn = [float(v) for v in os.environ['AU_CORE'].split(',')]
        core = {str(b['key']) for b in boxes if cw <= (b['box'][0] + b['box'][2]) / 2 < ce and cs <= (b['box'][1] + b['box'][3]) / 2 < cn}
        out = {k: v for k, v in out.items() if k in core}
    json.dump(out, gzip.open(out_path, 'wt'), separators=(',', ':'))
    print('%s: %d parcels, %d MultiLinks, %.1f MB road frames (%.0fs)' % (out_path, len(out), nml, tot / 1e6, time.time() - t0), file=sys.stderr)

if __name__ == '__main__':
    if sys.argv[1] == '--dump-links':      # osm_l0_roads.py --dump-links PBF LINK_IDS.tsv OUT.pkl
        links, _ = build_links(sys.argv[2], sys.argv[3])
        pickle.dump(links, open(sys.argv[4], 'wb'), protocol=pickle.HIGHEST_PROTOCOL)
        print('routable links', len(links), '->', sys.argv[4], file=sys.stderr)
    else:
        main(*sys.argv[1:5], *(sys.argv[5:7]))
