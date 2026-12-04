#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.13"
# dependencies = []
# ///
"""Statewide conflation: Main Roads WA open data (CC BY 4.0) -> OSM (local use only).

usage: mrwa_conflate.py <wa.osm.pbf> <mrwa_dir> <adm9.geojson|-> <outdir> [workers] [--apply-to BIG.osm.pbf --out NAME.osm.pbf]

National build: run it on a WA clip of the Australia extract and pass --apply-to with the Australia extract; the
osmChange is applied to that file instead (way/node ids are the same), giving an Australia extract with Main Roads
WA values. adm9 = "-" skips the gap-review pack.

- Reads OSM highway/railway/parking objects via `osmium tags-filter` + OPL (needs osmium-tool).
- MRWA wins for speed limits (signed maxspeed, school-zone maxspeed:conditional).
  OSM is kept for names-present, lanes and road class; disagreements are recorded.
- Writes <outdir>/changes.osc, then `osmium apply-changes` -> wa_mrwa.osm.pbf.
- Writes gap-review pack: gaps.geojson, gaps.csv, gaps_by_area/*.geojson, top-30 *.gpx, stats.json.
Nothing here is meant for upload to openstreetmap.org.
"""
import sys, os, re, json, math, gzip, subprocess, csv, time
from array import array
from collections import defaultdict, Counter
import multiprocessing as mp
from xml.sax.saxutils import quoteattr, escape

_args = sys.argv[1:]
APPLY_TO = OUTNAME = None
if '--apply-to' in _args: i = _args.index('--apply-to'); APPLY_TO = _args[i+1]; del _args[i:i+2]
if '--out' in _args: i = _args.index('--out'); OUTNAME = _args[i+1]; del _args[i:i+2]
PBF, MRWA, ADM, OUT = _args[:4]
WORKERS = int(_args[4]) if len(_args) > 4 else max(1, os.cpu_count() - 2)
os.makedirs(OUT, exist_ok=True)
T0 = time.time()
def log(*a): print(f'[{time.time()-T0:7.1f}s]', *a, flush=True)

SRC = 'Main Roads WA open data (CC BY 4.0)'
DRIVE = {'motorway','trunk','primary','secondary','tertiary','unclassified','residential',
         'living_street','service','road','motorway_link','trunk_link','primary_link',
         'secondary_link','tertiary_link','track'}
M_PER_DEG = 111320.0
def xy(lon, lat): return (lon * M_PER_DEG * math.cos(math.radians(lat)), lat * 110540.0)
def ll(x, y):
    lat = y / 110540.0
    return (x / (M_PER_DEG * math.cos(math.radians(lat))), lat)

# ---------------- names ----------------
ABBR = {'rd':'road','st':'street','dr':'drive','av':'avenue','ave':'avenue','bvd':'boulevard','blvd':'boulevard',
 'hwy':'highway','pde':'parade','tce':'terrace','cr':'crescent','cres':'crescent','pl':'place','wy':'way','ct':'court',
 'cl':'close','gr':'grove','gve':'grove','l':'loop','lp':'loop','ln':'lane','pkwy':'parkway','pwy':'parkway',
 'fwy':'freeway','gdns':'gardens','esp':'esplanade','rtt':'retreat','ri':'rise','vw':'view','cct':'circuit',
 'cir':'circle','wk':'walk','mw':'mews','bnd':'bend','hts':'heights','gld':'glade','sq':'square','crst':'crest',
 'vis':'vista','vsta':'vista','grn':'green','qy':'quay','ent':'entrance','rdg':'ridge','rdge':'ridge','trl':'trail',
 'prom':'promenade','cnr':'corner','gte':'gate','app':'approach','mndr':'meander','rmbl':'ramble','ch':'chase',
 'elb':'elbow','gra':'grange','cso':'causeway','cswy':'causeway','con':'concourse','bwk':'boardwalk','pky':'parkway',
 'nth':'north','sth':'south','wy.':'way','tr':'track','brk':'brook','hbr':'harbour','lkt':'lookout','pt':'point',
 'rty':'rotary','br':'brace','dve':'drive','fawy':'fairway','fwy.':'freeway','gly':'gully','pnt':'point','pass':'pass'}
TYPEWORDS = set(ABBR.values()) | {'link','turn','loop','rise','mews','bend','pass','view','cove','access','spur','way'}
DIRS = {'north','south','east','west','n','s','e','w','nth','sth'}
def norm_tokens(name):
    s = re.sub(r'\(.*?\)', ' ', name.lower()); s = re.sub(r"[^a-z0-9 ]", ' ', s.replace("'", ''))
    return [ABBR.get(t, t) for t in s.split()]
def core(name):
    """name without its street-type word and direction suffix -> robust comparison key"""
    if not name: return None
    t = norm_tokens(name)
    while len(t) > 1 and t[-1] in DIRS: t = t[:-1]
    if len(t) > 1 and (t[-1] in TYPEWORDS or len(t[-1]) <= 4): t = t[:-1]
    return ' '.join(t) or None
def expand(name):
    """MRWA 'Lake Valley Dr' -> 'Lake Valley Drive'; None if not confidently expandable"""
    if not name or '(' in name or re.search(r'\b(svc|spur|cwy|psp|path|ramp|crossover|on to|off to|footbridge|unnamed|access)\b', name.lower()):
        return None
    w = name.split(); i = len(w) - 1
    if i > 0 and w[i].lower() in DIRS: i -= 1
    if i <= 0: return None
    k = w[i].lower().rstrip('.')
    if k in ABBR: w[i] = ABBR[k].title()
    elif k not in TYPEWORDS: return None
    return ' '.join(w)

# ---------------- OSM via OPL ----------------
def opl_unescape(s): return re.sub(r'%([0-9a-fA-F]+)%', lambda m: chr(int(m.group(1), 16)), s)
def opl_tags(s):
    if not s: return {}
    out = {}
    for kv in s.split(','):
        if '=' in kv:
            k, v = kv.split('=', 1); out[opl_unescape(k)] = opl_unescape(v)
    return out

log('filtering OSM')
filt = os.path.join(OUT, '_hw.osm.pbf')
subprocess.run(['osmium', 'tags-filter', PBF, 'w/highway', 'w/railway', 'n/highway', 'n/railway',
                'nw/amenity=parking', 'nw/highway=rest_area,services', '-o', filt, '--overwrite'], check=True)
proc = subprocess.Popen(['osmium', 'cat', filt, '-f', 'opl'], stdout=subprocess.PIPE, text=True, bufsize=1 << 20)
NIDX = {}; NX = array('d'); NY = array('d'); NLON = array('d'); NLAT = array('d'); NVER = array('i')
NTAGS = {}                        # node idx -> tags (only tagged nodes)
WAYS = []                         # (id, version, tags, [node idx])
OTHER_HW = []                     # non-drivable highway ways (for gap annotation): (hw, [node idx])
RAIL_NODES = set(); PARK_NODES = []
for line in proc.stdout:
    tok = line.rstrip('\n').split(' ')
    kind, oid = tok[0][0], int(tok[0][1:])
    f = {t[0]: t[1:] for t in tok[1:] if t}
    if kind == 'n':
        lon, lat = float(f['x']), float(f['y'])
        i = len(NX); NIDX[oid] = i
        x, y = xy(lon, lat); NX.append(x); NY.append(y); NLON.append(lon); NLAT.append(lat); NVER.append(int(f.get('v', '1')))
        tg = opl_tags(f.get('T', ''))
        if tg: NTAGS[i] = tg
    elif kind == 'w':
        tg = opl_tags(f.get('T', '')); nds = [NIDX[int(n[1:])] for n in f.get('N', '').split(',') if n and int(n[1:]) in NIDX]
        if len(nds) < 2: continue
        hw = tg.get('highway')
        if hw in DRIVE: WAYS.append((oid, int(f.get('v', '1')), tg, nds))
        elif hw: OTHER_HW.append((hw, nds))
        if tg.get('railway') in ('rail', 'light_rail', 'tram', 'narrow_gauge', 'preserved'): RAIL_NODES.update(nds)
        if tg.get('amenity') == 'parking' or tg.get('highway') in ('rest_area', 'services'): PARK_NODES.append(nds[0])
proc.wait()
for i, tg in NTAGS.items():
    if tg.get('amenity') == 'parking' or tg.get('highway') in ('rest_area', 'services'): PARK_NODES.append(i)
log(f'OSM: {len(NX)} nodes, {len(WAYS)} drivable ways, {len(OTHER_HW)} other highway ways')

# ---------------- MRWA ----------------
def load(name):
    base = os.path.join(MRWA, name + '.geojson.gz')
    if os.path.exists(base): return json.load(gzip.open(base))['features']
    parts = sorted(p for p in os.listdir(MRWA) if p.startswith(name + '.geojson.gz.part_'))
    if parts:
        data = b''.join(open(os.path.join(MRWA, p), 'rb').read() for p in parts)
        return json.loads(gzip.decompress(data))['features']
    return []
def lines(g):
    if not g: return []
    return [g['coordinates']] if g['type'] == 'LineString' else g['coordinates'] if g['type'] == 'MultiLineString' else []

CELL = 50.0
class SegIndex:
    """segments in flat arrays; grid built by walking each segment (no bbox blow-up for long rural segments)"""
    def __init__(self, feats, keep):
        self.P = [{k: f['properties'].get(k) for k in keep} for f in feats]
        for p in self.P:
            n = p.get('COMMON_USAGE_NAME') or p.get('ROAD_NAME')
            p['_core'] = core(n); p['_core2'] = core(p.get('ROAD_NAME'))
        self.S = array('d'); self.F = array('i'); g = defaultdict(list)
        for fi, f in enumerate(feats):
            for l in lines(f['geometry']):
                pts = [xy(*p[:2]) for p in l]
                for a, b in zip(pts, pts[1:]):
                    si = len(self.F); self.S.extend((a[0], a[1], b[0], b[1])); self.F.append(fi)
                    L = math.hypot(b[0]-a[0], b[1]-a[1]); n = max(1, int(L / (CELL / 2)))
                    cells = {(int((a[0] + (b[0]-a[0])*k/n)//CELL), int((a[1] + (b[1]-a[1])*k/n)//CELL)) for k in range(n+1)}
                    for c in cells: g[c].append(si)
        self.G = {c: array('i', v) for c, v in g.items()}
    def near(self, x, y, tol, brg=None, maxang=35.0):
        cx, cy = int(x//CELL), int(y//CELL); r = int(tol//CELL) + 1; best = None; S = self.S
        for dx in range(-r, r+1):
            for dy in range(-r, r+1):
                v = self.G.get((cx+dx, cy+dy))
                if v is None: continue
                for si in v:
                    o = si*4; ax, ay, bx, by = S[o], S[o+1], S[o+2], S[o+3]
                    vx, vy = bx-ax, by-ay; L2 = vx*vx + vy*vy
                    t = 0.0 if L2 == 0 else max(0.0, min(1.0, ((x-ax)*vx + (y-ay)*vy) / L2))
                    d = math.hypot(x-ax-t*vx, y-ay-t*vy)
                    if d > tol or (best and d >= best[0]): continue
                    if brg is not None:
                        da = abs((math.degrees(math.atan2(vy, vx) - brg) + 90) % 180 - 90)
                        if da > maxang: continue
                    best = (d, self.F[si])
        return best

KEEP = ['ROAD','ROAD_NAME','COMMON_USAGE_NAME','NETWORK_TYPE','CWY','LG_NAME','SPEED_LIMIT','ROAD_HIERARCHY',
        'NO_OF_LANES','UNSEALED','SPEED_ZONE_SIGN_TYPE','START_SLK','END_SLK']
LINES = {}
for k in ['road-network','legal-speed-limits','legal-speed-zones','road-hierarchy','pavement-and-surfacing-state']:
    feats = load('mrwa-' + k); LINES[k] = SegIndex(feats, KEEP); log(f'MRWA {k}: {len(feats)} features, {len(LINES[k].F)} segs')
    if k == 'road-network': RN_FEATS = feats
    else: del feats

# ---------------- per-way matching (parallel, fork) ----------------
def samples(nds, step):
    for a, b in zip(nds, nds[1:]):
        ax, ay, bx, by = NX[a], NY[a], NX[b], NY[b]
        L = math.hypot(bx-ax, by-ay)
        if L == 0: continue
        brg = math.atan2(by-ay, bx-ax); k = max(1, int(L // step))
        for i in range(k):
            t = (i + .5) / k; yield ax + t*(bx-ax), ay + t*(by-ay), brg, L/k
def waylen(nds): return sum(math.hypot(NX[b]-NX[a], NY[b]-NY[a]) for a, b in zip(nds, nds[1:]))

def match(idx, tg, nds, tol=15.0, step=10.0):
    oc = core(tg.get('name')); tot = 0.0; got = Counter()
    for x, y, brg, l in samples(nds, step):
        tot += l; m = idx.near(x, y, tol, brg)
        if not m: continue
        p = idx.P[m[1]]
        if oc and p['_core'] and oc != p['_core'] and oc != p['_core2']: continue
        got[m[1]] += l
    return (sum(got.values()) / tot if tot else 0.0), got
def majority(idx, got, key):
    c = Counter()
    for fi, l in got.items():
        v = idx.P[fi].get(key)
        if v not in (None, ''): c[v] += l
    if not c: return None, 0.0
    v, l = c.most_common(1)[0]; return v, l / sum(got.values())
def parse_speed(s):
    if not s: return None
    if s.startswith('50km/h applies in built up'): return ('50', 'default')
    m = re.match(r'(\d+)\s*km/h', s); return (m.group(1), 'signed') if m else None

HIER_OK = {'Primary Distributor': {'motorway','trunk','primary'},
 'Regional Distributor': {'trunk','primary','secondary'},
 'Distributor A': {'trunk','primary','secondary'},
 'Distributor B': {'primary','secondary','tertiary'},
 'Local Distributor': {'secondary','tertiary','unclassified','residential'},
 'Access Road': {'residential','unclassified','service','living_street','tertiary','track','road'}}
SCHOOL = '40 @ (Mo-Fr 07:30-09:00,14:30-16:00; SH off)'

def do_way(wi):
    oid, ver, tg, nds = WAYS[wi]; hw = tg['highway']
    if hw == 'service' and 'name' not in tg: return None
    if hw == 'track' and 'name' not in tg: step = 25.0
    else: step = 10.0
    new = {}; gaps = []; st = Counter()
    mid = nds[len(nds)//2]
    frac, got = match(LINES['road-network'], tg, nds, step=step)
    if frac < 0.3: return None                                  # not an MRWA road: skip everything else
    rn = LINES['road-network']
    lga, _ = majority(rn, got, 'LG_NAME'); road, _ = majority(rn, got, 'ROAD'); ntype, _ = majority(rn, got, 'NETWORK_TYPE')
    base = {'osm_way': oid, 'mrwa_road': road, 'lga': lga, 'network': ntype, 'highway': hw, 'osm_name': tg.get('name')}
    if frac >= 0.6:
        st['ways_matched'] += 1
        if road: new['mrwa:road'] = road
        mname, _ = majority(rn, got, 'COMMON_USAGE_NAME')
        if mname and 'name' not in tg and tg.get('junction') not in ('roundabout', 'circular') and not hw.endswith('_link'):
            e = expand(mname)
            if e: new['name'] = e; new['source:name'] = SRC; st['name_added'] += 1
            gaps.append(dict(base, type='osm_unnamed', name=e or mname, note=f'OSM way has no name; MRWA: {mname}', idx=mid, length=waylen(nds)))
    # speed limits: MRWA has priority
    f2, got = match(LINES['legal-speed-limits'], tg, nds, step=step)
    if f2 >= 0.6:
        v, share = majority(LINES['legal-speed-limits'], got, 'SPEED_LIMIT'); sp = parse_speed(v)
        if sp and share >= 0.8:
            cur = (tg.get('maxspeed') or '').split(' ')[0]
            if sp[1] == 'signed':
                if cur != sp[0]:
                    new['maxspeed'] = sp[0]; new['source:maxspeed'] = SRC
                    if cur:
                        st['maxspeed_replaced'] += 1
                        gaps.append(dict(base, type='speed_conflict', name=tg.get('name'), note=f'OSM {tg["maxspeed"]} -> MRWA {sp[0]} (applied locally)', osm_value=tg['maxspeed'], mrwa_value=sp[0], idx=mid, length=waylen(nds)))
                    else: st['maxspeed_added_signed'] += 1
            else:   # MRWA: no signed limit -> default (50 built-up / 110 outside)
                if hw in ('residential', 'living_street', 'service'):
                    if cur != '50':
                        new['maxspeed'] = '50'; new['maxspeed:type'] = 'AU:urban'; new['source:maxspeed'] = SRC
                        if cur:
                            st['maxspeed_replaced_default50'] += 1
                            gaps.append(dict(base, type='speed_conflict', name=tg.get('name'), note=f'OSM {tg["maxspeed"]}; MRWA: no signed limit (default 50 built-up) -> 50 applied locally', osm_value=tg['maxspeed'], mrwa_value='default', idx=mid, length=waylen(nds)))
                        else: st['maxspeed_added_default50'] += 1
                elif cur in ('50', '110'):
                    st['maxspeed_default_consistent'] += 1      # OSM states a default value: not a conflict
                elif cur:
                    st['maxspeed_default_vs_osm_kept'] += 1
                    gaps.append(dict(base, type='speed_conflict', name=tg.get('name'), note=f'OSM {tg["maxspeed"]}; MRWA lists no signed limit (default 50/110). OSM kept', osm_value=tg['maxspeed'], mrwa_value='default', idx=mid, length=waylen(nds)))
                else: st['maxspeed_default_nonresidential_skipped'] += 1
    # school zones: MRWA priority
    f3, got = match(LINES['legal-speed-zones'], tg, nds, step=step)
    if f3 >= 0.5:
        if tg.get('maxspeed:conditional') != SCHOOL:
            new['maxspeed:conditional'] = SCHOOL; new['source:maxspeed:conditional'] = SRC; st['school_zone_set'] += 1
    elif f3 >= 0.1:
        st['school_zone_needs_split'] += 1
        gaps.append(dict(base, type='school_zone_split', name=tg.get('name'), note=f'{int(f3*100)}% of way is a school zone; split way to tag', idx=mid, length=waylen(nds)))
    # hierarchy -> tag + class conflict
    f4, got = match(LINES['road-hierarchy'], tg, nds, step=step)
    if f4 >= 0.6:
        h, _ = majority(LINES['road-hierarchy'], got, 'ROAD_HIERARCHY')
        if h:
            new['mrwa:road_hierarchy'] = h
            if not hw.endswith('_link') and h in HIER_OK and hw not in HIER_OK[h]:
                st['class_conflict'] += 1
                gaps.append(dict(base, type='class_conflict', name=tg.get('name'), note=f'OSM highway={hw}; MRWA hierarchy {h}', osm_value=hw, mrwa_value=h, idx=mid, length=waylen(nds)))
    # lanes / surface (state roads); OSM kept for lanes
    f5, got = match(LINES['pavement-and-surfacing-state'], tg, nds, step=step)
    if f5 >= 0.6:
        pv = LINES['pavement-and-surfacing-state']
        lanes, share = majority(pv, got, 'NO_OF_LANES'); cwy, _ = majority(pv, got, 'CWY'); uns, _ = majority(pv, got, 'UNSEALED')
        oneway = tg.get('oneway') in ('yes', '-1') or hw in ('motorway', 'motorway_link')
        if lanes and share >= 0.8 and oneway == (cwy in ('Left', 'Right')):
            if 'lanes' not in tg: new['lanes'] = str(int(lanes)); new['source:lanes'] = SRC; st['lanes_added'] += 1
            elif tg['lanes'] != str(int(lanes)): st['lanes_conflict_osm_kept'] += 1
        if uns and 'surface' not in tg:
            new['surface'] = 'unpaved' if uns == 'Yes' else 'paved'; new['source:surface'] = SRC; st['surface_added'] += 1
    if new:
        new['source:mrwa'] = 'MRWA conflation 2026-11-28 (local use only)'
    return (wi, new, gaps, st)

def run_chunk(r): return [x for x in (do_way(i) for i in r) if x]

log('matching ways')
chunks = [range(i, min(i + 2000, len(WAYS))) for i in range(0, len(WAYS), 2000)]
WAY_EDITS = {}; GAPS = []; STATS = Counter()
with mp.get_context('fork').Pool(WORKERS) as pool:
    for k, res in enumerate(pool.imap_unordered(run_chunk, chunks)):
        for wi, new, gaps, st in res:
            if new: WAY_EDITS[wi] = new
            GAPS.extend(gaps); STATS.update(st)
        if k % 25 == 0: log(f'  {k+1}/{len(chunks)} chunks')
STATS['ways_tagged'] = len(WAY_EDITS)
log('ways done', dict(STATS))

# ---------------- OSM spatial indexes for gaps / points ----------------
log('indexing OSM')
OG = defaultdict(list)                 # drivable segments by cell: (a, b, wi) ; wi<0 => other highway
def add_way_cells(nds, tagref):
    for a, b in zip(nds, nds[1:]):
        L = math.hypot(NX[b]-NX[a], NY[b]-NY[a]); n = max(1, int(L / (CELL/2)))
        for c in {(int((NX[a] + (NX[b]-NX[a])*k/n)//CELL), int((NY[a] + (NY[b]-NY[a])*k/n)//CELL)) for k in range(n+1)}:
            OG[c].append((a, b, tagref))
for wi, (_, _, tg, nds) in enumerate(WAYS): add_way_cells(nds, wi)
for oi, (hw, nds) in enumerate(OTHER_HW): add_way_cells(nds, -1 - oi)
def osm_near(x, y, tol, brg=None, maxang=45.0, drivable=True):
    cx, cy = int(x//CELL), int(y//CELL); r = int(tol//CELL) + 1; best = None
    for dx in range(-r, r+1):
        for dy in range(-r, r+1):
            for a, b, ref in OG.get((cx+dx, cy+dy), ()):
                if drivable != (ref >= 0): continue
                ax, ay, bx, by = NX[a], NY[a], NX[b], NY[b]; vx, vy = bx-ax, by-ay; L2 = vx*vx+vy*vy
                t = 0.0 if L2 == 0 else max(0.0, min(1.0, ((x-ax)*vx + (y-ay)*vy)/L2))
                d = math.hypot(x-ax-t*vx, y-ay-t*vy)
                if d > tol or (best and d >= best[0]): continue
                if brg is not None and abs((math.degrees(math.atan2(vy, vx) - brg) + 90) % 180 - 90) > maxang: continue
                best = (d, ref)
    return best
NG = defaultdict(list)
for i in NTAGS: NG[(int(NX[i]//CELL), int(NY[i]//CELL))].append(i)
WAYNODE = set()
for _, _, _, nds in WAYS: WAYNODE.update(nds)
NODE_DEG = Counter()
for _, _, _, nds in WAYS:
    for n in set(nds): NODE_DEG[n] += 1
    NODE_DEG[nds[0]] += 1; NODE_DEG[nds[-1]] += 1
def tagged_near(x, y, r, pred):
    cx, cy = int(x//CELL), int(y//CELL); k = int(r//CELL) + 1
    for dx in range(-k, k+1):
        for dy in range(-k, k+1):
            for i in NG.get((cx+dx, cy+dy), ()):
                if math.hypot(NX[i]-x, NY[i]-y) <= r and pred(NTAGS[i]): return i
    return None
WG = defaultdict(list)
for i in WAYNODE: WG[(int(NX[i]//CELL), int(NY[i]//CELL))].append(i)
def waynode_near(x, y, r, pred=lambda i: True):
    cx, cy = int(x//CELL), int(y//CELL); k = int(r//CELL) + 1; best = None
    for dx in range(-k, k+1):
        for dy in range(-k, k+1):
            for i in WG.get((cx+dx, cy+dy), ()):
                d = math.hypot(NX[i]-x, NY[i]-y)
                if d <= r and (best is None or d < best[0]) and pred(i): best = (d, i)
    return best[1] if best else None

NODE_EDITS = defaultdict(dict); NEW_NODES = []
def pt(f):
    g = f.get('geometry')
    if not g or g['type'] != 'Point': return None
    lon, lat = g['coordinates'][:2]; return lon, lat, *xy(lon, lat)

# ---- roads in MRWA but not in OSM ----
log('road gaps')
for f in RN_FEATS:
    p = f['properties']; nt = p.get('NETWORK_TYPE'); nm = p.get('COMMON_USAGE_NAME') or p.get('ROAD_NAME') or ''
    if nt not in ('Local Road', 'State Road', 'Miscellaneous Road'): continue
    if re.search(r'\b(psp|path|footbridge|cycleway|crossover|proposed|closed|private)\b', nm.lower()): continue
    for l in lines(f['geometry']):
        pts = [xy(*q[:2]) for q in l]; tot = miss = 0.0; run = []; runs = []; other = Counter()
        for (a, b), (la, lb) in zip(zip(pts, pts[1:]), zip(l, l[1:])):
            L = math.hypot(b[0]-a[0], b[1]-a[1]); k = max(1, int(L // 20)); brg = math.atan2(b[1]-a[1], b[0]-a[0])
            for i in range(k):
                t = (i + .5) / k; x, y = a[0] + t*(b[0]-a[0]), a[1] + t*(b[1]-a[1]); tot += L/k
                if osm_near(x, y, 25, brg, 45):
                    if run: runs.append(run); run = []
                else:
                    miss += L/k; run.append((la[0] + t*(lb[0]-la[0]), la[1] + t*(lb[1]-la[1]), L/k))
                    o = osm_near(x, y, 25, None, drivable=False)
                    if o: other[OTHER_HW[-1 - o[1]][0]] += 1
        if run: runs.append(run)
        for r in runs:
            rl = sum(s[2] for s in r)
            if rl < 60: continue
            m = r[len(r)//2]
            note = f'{nt}, {rl:.0f} m not in OSM drivable network'
            if other: note += f'; OSM has highway={other.most_common(1)[0][0]} here'
            GAPS.append({'type': 'road_missing', 'name': nm, 'lga': p.get('LG_NAME'), 'mrwa_road': p.get('ROAD'),
                         'network': nt, 'length': rl, 'lon': m[0], 'lat': m[1], 'note': note,
                         'geom': [[s[0], s[1]] for s in r]})
            STATS['road_missing'] += 1; STATS['road_missing_m'] += int(rl)

# ---- traffic signals ----
log('points')
for f in load('mrwa-traffic-signal-sites'):
    q = pt(f); p = f['properties']
    if not q: continue
    lon, lat, x, y = q
    if tagged_near(x, y, 60, lambda t: t.get('highway') == 'traffic_signals' or t.get('crossing') == 'traffic_signals'):
        STATS['signals_in_osm'] += 1; continue
    inter = p.get('SIGNAL_TYPE') == 'Intersection'
    n = waynode_near(x, y, 35, (lambda i: NODE_DEG[i] >= 3) if inter else (lambda i: True))
    if n is not None:
        NODE_EDITS[n].update({'highway': 'traffic_signals', 'source:highway': SRC}); STATS['signals_added'] += 1
        note = 'added locally on nearest junction node'
    else: note = 'no OSM node within 35 m'; STATS['signals_unplaced'] += 1
    GAPS.append({'type': 'signals_missing', 'name': p.get('NODE_DESCR'), 'mrwa_road': p.get('SITE_REFERENCE_ID'),
                 'lon': lon, 'lat': lat, 'note': f"{p.get('SIGNAL_TYPE')} signals; {note}"})
# ---- rail crossings ----
for f in load('mrwa-rail-crossings'):
    q = pt(f); p = f['properties']
    if not q: continue
    lon, lat, x, y = q
    if tagged_near(x, y, 50, lambda t: t.get('railway') in ('level_crossing', 'crossing')):
        STATS['rail_xing_in_osm'] += 1; continue
    n = waynode_near(x, y, 50, lambda i: i in RAIL_NODES)
    if n is not None:
        NODE_EDITS[n].update({'railway': 'level_crossing', 'source:railway': SRC}); note = 'added locally on shared road/rail node'
        STATS['rail_xing_added'] += 1
    else: note = 'no shared road/rail node in OSM (missing road, rail or junction)'; STATS['rail_xing_unplaced'] += 1
    GAPS.append({'type': 'rail_crossing_missing', 'name': p.get('COMMON_USAGE_NAME'), 'lga': p.get('LG_NAME'),
                 'mrwa_road': f"XING {p.get('XING_NO')}", 'lon': lon, 'lat': lat,
                 'note': f"{p.get('XING_TYPE')} crossing, protection: {p.get('IIT_PROTECTION')}; {note}"})
# ---- pedestrian crossings (local only, not a gap type) ----
XMAP = {'Zebra': 'zebra', 'School Crossing': 'uncontrolled', 'Signalised': 'traffic_signals'}
for f in load('mrwa-pedestrian-crossings'):
    q = pt(f); p = f['properties']
    if not q: continue
    lon, lat, x, y = q
    if tagged_near(x, y, 30, lambda t: t.get('highway') == 'crossing' or 'crossing' in t): continue
    n = waynode_near(x, y, 20)
    if n is not None:
        e = {'highway': 'crossing', 'crossing': XMAP.get(p.get('XING_TYPE'), 'uncontrolled'), 'source:crossing': SRC}
        if p.get('XING_TYPE') == 'School Crossing': e['crossing:supervision'] = 'yes'
        NODE_EDITS[n].update(e); STATS['ped_crossings_added'] += 1
# ---- rest areas (new nodes, local only) ----
PG = defaultdict(list)
for i in PARK_NODES: PG[(int(NX[i]//200), int(NY[i]//200))].append(i)
seen = set(); nid = 9000000000000
for lay in ('mrwa-road-stopping-places', 'mrwa-major-rest-area', 'mrwa-minor-rest-area', 'mrwa-roadhouse'):
    for f in load(lay):
        q = pt(f); p = f['properties']; gid = p.get('GlobalID')
        if not q or gid in seen: continue
        seen.add(gid); lon, lat, x, y = q
        if any(math.hypot(NX[i]-x, NY[i]-y) < 150 for dx in (-1, 0, 1) for dy in (-1, 0, 1) for i in PG.get((int(x//200)+dx, int(y//200)+dy), ())):
            STATS['rest_areas_in_osm'] += 1; continue
        rt = p.get('REST_AREA_TYPE'); tg = {'source': SRC}
        if rt == 'Roadhouse': tg.update({'amenity': 'fuel'})
        elif rt == 'Heavy Vehicle Rest Area': tg.update({'amenity': 'parking', 'hgv': 'designated', 'parking': 'layby'})
        else: tg['highway'] = 'rest_area'
        if p.get('REST_AREA_NAME'): tg['name'] = p['REST_AREA_NAME']
        if p.get('NUMBER_OF_TOILETS'): tg['toilets'] = 'yes'
        if p.get('NUMBER_OF_TABLES'): tg['picnic_table'] = 'yes'
        NEW_NODES.append((nid, lon, lat, tg)); nid += 1; STATS['rest_areas_added'] += 1
        GAPS.append({'type': 'rest_area_missing', 'name': p.get('REST_AREA_NAME') or rt, 'lga': p.get('LG_NAME'),
                     'mrwa_road': p.get('ROAD'), 'lon': lon, 'lat': lat, 'note': f"{rt} on {p.get('COMMON_USAGE_NAME')}; added locally"})
# ---- height limits ----
for f in load('mrwa-drive-under-structures'):
    q = pt(f); p = f['properties']; h = p.get('MAXIMUM_LOAD_HEIGHT')
    if not q or not h: continue
    lon, lat, x, y = q; rc = core(p.get('ROAD_NAME')); best = None
    for dx in (-1, 0, 1):
        for dy in (-1, 0, 1):
            for a, b, ref in OG.get((int(x//CELL)+dx, int(y//CELL)+dy), ()):
                if ref < 0: continue
                tg = WAYS[ref][2]
                if tg.get('bridge') in ('yes', 'viaduct') or (rc and tg.get('name') and core(tg['name']) != rc): continue
                ax, ay, bx, by = NX[a], NY[a], NX[b], NY[b]; vx, vy = bx-ax, by-ay; L2 = vx*vx+vy*vy
                t = 0.0 if L2 == 0 else max(0.0, min(1.0, ((x-ax)*vx + (y-ay)*vy)/L2))
                d = math.hypot(x-ax-t*vx, y-ay-t*vy)
                if d < 30 and (best is None or d < best[0]): best = (d, ref)
    hv = f'{float(h):.1f}'
    if best:
        tg = WAYS[best[1]][2]
        if 'maxheight' in tg: STATS['maxheight_in_osm'] += 1; continue
        if waylen(WAYS[best[1]][3]) <= 400:
            WAY_EDITS.setdefault(best[1], {}).update({'maxheight': hv, 'source:maxheight': SRC}); note = 'added locally (short way)'
            STATS['maxheight_added'] += 1
        else: note = 'way is long; split at structure and tag'; STATS['maxheight_needs_split'] += 1
        osm_way = WAYS[best[1]][0]
    else: note = 'no matching OSM way under structure'; osm_way = None; STATS['maxheight_unplaced'] += 1
    GAPS.append({'type': 'height_limit_missing', 'name': f"{p.get('ROAD_NAME')} under {p.get('STR_DESCR') or p.get('STR_NAME')}",
                 'lga': p.get('LG_NAME'), 'mrwa_road': f"STR {p.get('STR_NO')}", 'lon': lon, 'lat': lat, 'osm_way': osm_way,
                 'mrwa_value': hv, 'note': f'max load height {hv} m; {note}'})
# ---- bridges ----
BRIDGE_CELLS = set()
for wi, (_, _, tg, nds) in enumerate(WAYS):
    if tg.get('bridge') in ('yes', 'viaduct', 'boardwalk') or tg.get('man_made') == 'bridge':
        for n in nds: BRIDGE_CELLS.add((int(NX[n]//100), int(NY[n]//100)))
for f in load('mrwa-structures'):
    q = pt(f); p = f['properties']
    if not q or p.get('PRIMARY_FUNCTION_NAME') != 'Road Bridge' or p.get('STATUS') not in (None, 'Built/In Use'): continue
    lon, lat, x, y = q
    if any((int(x//100)+dx, int(y//100)+dy) in BRIDGE_CELLS for dx in (-1, 0, 1) for dy in (-1, 0, 1)):
        STATS['bridges_in_osm'] += 1; continue
    STATS['bridge_missing'] += 1
    GAPS.append({'type': 'bridge_missing', 'name': f"{p.get('COMMON_USAGE_NAME')} over {p.get('CROSSING_NAME')}", 'lga': p.get('LG_NAME'),
                 'mrwa_road': f"STR {p.get('STR_NO')}", 'lon': lon, 'lat': lat, 'length': p.get('LENGTH'),
                 'note': f"{p.get('SECONDARY_FUNCTION_NAME')}, {p.get('LENGTH')} m long, built {str(p.get('DATE_BUILT') or '')[:4]}"})
# ---- stop / give way signs ----
for f in load('mrwa-signs-regulatory'):
    p = f['properties']; ty = p.get('REGULATORY_SIGN_TYPE')
    if ty not in ('Stop', 'Give Way'): continue
    q = pt(f)
    if not q: continue
    lon, lat, x, y = q; want = 'stop' if ty == 'Stop' else 'give_way'
    if tagged_near(x, y, 40, lambda t: t.get('highway') == want or t.get(want) or t.get('highway') in ('stop', 'give_way')):
        STATS[f'{want}_in_osm'] += 1; continue
    STATS[f'{want}_missing'] += 1
    GAPS.append({'type': f'{want}_sign_missing', 'name': p.get('COMMON_USAGE_NAME'), 'lga': p.get('LG_NAME'),
                 'mrwa_road': p.get('ROAD'), 'lon': lon, 'lat': lat,
                 'note': f"{ty} sign ({p.get('XSP')} side, SLK {p.get('SLK')}); tag the approach node with highway={want} + direction"})

# ---------------- write OSC + apply ----------------
log(f'writing changes: {len(WAY_EDITS)} ways, {len(NODE_EDITS)} nodes, {len(NEW_NODES)} new nodes')
inv = {v: k for k, v in NIDX.items()}
osc = os.path.join(OUT, '_changes.osc')
with open(osc, 'w', encoding='utf-8') as o:
    o.write("<?xml version='1.0' encoding='UTF-8'?>\n<osmChange version=\"0.6\" generator=\"mrwa-conflate\">\n<create>\n")
    for i, lon, lat, tg in NEW_NODES:
        o.write(f'<node id="{i}" version="1" timestamp="2026-11-28T00:00:00Z" lat="{lat:.7f}" lon="{lon:.7f}">' +
                ''.join(f'<tag k={quoteattr(k)} v={quoteattr(str(v))}/>' for k, v in tg.items()) + '</node>\n')
    o.write('</create>\n<modify>\n')
    for i, e in sorted(NODE_EDITS.items(), key=lambda kv: inv[kv[0]]):
        tg = dict(NTAGS.get(i, {})); tg.update(e)
        o.write(f'<node id="{inv[i]}" version="{NVER[i]+1}" timestamp="2026-11-28T00:00:00Z" lat="{NLAT[i]:.7f}" lon="{NLON[i]:.7f}">' +
                ''.join(f'<tag k={quoteattr(k)} v={quoteattr(str(v))}/>' for k, v in tg.items()) + '</node>\n')
    for wi, e in sorted(WAY_EDITS.items(), key=lambda kv: WAYS[kv[0]][0]):
        oid, ver, tg, nds = WAYS[wi]; tg = dict(tg); tg.update(e)
        o.write(f'<way id="{oid}" version="{ver+1}" timestamp="2026-11-28T00:00:00Z">' + ''.join(f'<nd ref="{inv[n]}"/>' for n in nds) +
                ''.join(f'<tag k={quoteattr(k)} v={quoteattr(str(v))}/>' for k, v in tg.items()) + '</way>\n')
    o.write('</modify>\n</osmChange>\n')
outpbf = os.path.join(OUT, OUTNAME or 'wa_mrwa.osm.pbf')
subprocess.run(['osmium', 'apply-changes', APPLY_TO or PBF, osc, '-o', outpbf, '--overwrite'], check=True)
subprocess.run(['gzip', '-9f', osc], check=True); os.replace(osc + '.gz', os.path.join(OUT, 'changes.osc.gz'))
os.remove(filt)

# ---------------- gap pack ----------------
if ADM == '-':
    log('done (no gap pack)'); sys.exit(0)
log('gap pack')
adm = json.load(open(ADM))['features']
POLY = []
for a in adm:
    g = a['geometry']; polys = g['coordinates'] if g['type'] == 'MultiPolygon' else [g['coordinates']]
    for poly in polys:
        xs = [c[0] for c in poly[0]]; ys = [c[1] for c in poly[0]]
        POLY.append((min(xs), min(ys), max(xs), max(ys), poly, a['properties'].get('name')))
PGRID = defaultdict(list)
for k, (x0, y0, x1, y1, _, _) in enumerate(POLY):
    for gx in range(int(x0*10), int(x1*10)+1):
        for gy in range(int(y0*10), int(y1*10)+1): PGRID[(gx, gy)].append(k)
def inring(x, y, ring):
    c = False; j = len(ring) - 1
    for i in range(len(ring)):
        xi, yi = ring[i][:2]; xj, yj = ring[j][:2]
        if (yi > y) != (yj > y) and x < (xj-xi)*(y-yi)/(yj-yi+1e-300) + xi: c = not c
        j = i
    return c
def locality(lon, lat):
    for k in PGRID.get((int(lon*10), int(lat*10)), ()):
        x0, y0, x1, y1, poly, name = POLY[k]
        if x0 <= lon <= x1 and y0 <= lat <= y1 and inring(lon, lat, poly[0]) and not any(inring(lon, lat, h) for h in poly[1:]):
            return name
    return None

BASE = {'road_missing': 100, 'speed_conflict': 80, 'rail_crossing_missing': 75, 'signals_missing': 70,
        'height_limit_missing': 65, 'bridge_missing': 55, 'class_conflict': 45, 'osm_unnamed': 40,
        'school_zone_split': 35, 'rest_area_missing': 30, 'stop_sign_missing': 25, 'give_way_sign_missing': 15}
NETW = {'State Road': 1.5, 'Local Road': 1.0, 'Miscellaneous Road': 0.6}
for g in GAPS:
    if 'idx' in g:
        i = g.pop('idx'); g['lon'], g['lat'] = NLON[i], NLAT[i]
    L = float(g.get('length') or 0)
    g['score'] = round(BASE[g['type']] * NETW.get(g.get('network'), 1.0) + (10 * math.log10(1 + L) if g['type'] in ('road_missing', 'osm_unnamed', 'speed_conflict', 'class_conflict') else 0), 1)
    g['locality'] = locality(g['lon'], g['lat'])
GAPS.sort(key=lambda g: -g['score'])
for k, g in enumerate(GAPS): g['rank'] = k + 1
COLS = ['rank', 'type', 'name', 'locality', 'lga', 'length', 'lon', 'lat', 'mrwa_road', 'osm_way', 'osm_value', 'mrwa_value', 'note', 'score']
with open(os.path.join(OUT, 'gaps.csv'), 'w', newline='', encoding='utf-8') as fh:
    w = csv.writer(fh); w.writerow(COLS)
    for g in GAPS:
        w.writerow([round(g[c]) if c == 'length' and g.get(c) not in (None, '') else
                    f'{g[c]:.6f}' if c in ('lon', 'lat') else g.get(c, '') for c in COLS])
def gfeat(g, lines_ok=True):
    props = {c: g.get(c) for c in COLS if g.get(c) not in (None, '')}
    if 'length' in props: props['length'] = round(float(props['length']))
    if g.get('osm_way'): props['osm_url'] = f"https://www.openstreetmap.org/way/{g['osm_way']}"
    geom = {'type': 'LineString', 'coordinates': g['geom']} if lines_ok and g.get('geom') and len(g['geom']) > 1 else \
           {'type': 'Point', 'coordinates': [round(g['lon'], 7), round(g['lat'], 7)]}
    return {'type': 'Feature', 'properties': props, 'geometry': geom}
json.dump({'type': 'FeatureCollection', 'features': [gfeat(g) for g in GAPS]}, open(os.path.join(OUT, 'gaps.geojson'), 'w'))
area_dir = os.path.join(OUT, 'gaps_by_area'); os.makedirs(area_dir, exist_ok=True)
by = defaultdict(list)
for g in GAPS: by[g['locality'] or ('LGA ' + g['lga'] if g.get('lga') else 'Unknown area')].append(g)
safe = lambda s: re.sub(r'[^A-Za-z0-9]+', '_', s).strip('_')
for area, gs in by.items():
    json.dump({'type': 'FeatureCollection', 'features': [gfeat(g) for g in gs]}, open(os.path.join(area_dir, safe(area) + '.geojson'), 'w'))
top = sorted(by.items(), key=lambda kv: -len(kv[1]))[:30]
for area, gs in top:
    with open(os.path.join(area_dir, safe(area) + '.gpx'), 'w', encoding='utf-8') as o:
        o.write('<?xml version="1.0" encoding="UTF-8"?>\n<gpx version="1.1" creator="mrwa-conflate" xmlns="http://www.topografix.com/GPX/1/1">\n')
        o.write(f'<metadata><name>{escape(area)} MRWA gaps</name><desc>Contains Main Roads Western Australia data, CC BY 4.0</desc></metadata>\n')
        for g in gs:
            o.write(f'<wpt lat="{g["lat"]:.7f}" lon="{g["lon"]:.7f}"><name>{escape(str(g["rank"]) + " " + g["type"] + ": " + str(g.get("name") or ""))}</name>'
                    f'<desc>{escape(g.get("note") or "")}</desc><type>{g["type"]}</type></wpt>\n')
        o.write('</gpx>\n')
TYPES = Counter(g['type'] for g in GAPS)
json.dump({'stats': dict(STATS), 'gap_types': dict(TYPES), 'osm_drivable_ways': len(WAYS),
           'areas': len(by), 'top30_areas': [(a, len(g)) for a, g in top]}, open(os.path.join(OUT, 'stats.json'), 'w'), indent=1)
log('done', dict(TYPES))
