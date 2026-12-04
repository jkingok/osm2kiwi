#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.13"
# dependencies = ["numpy==2.5.3", "protobuf==7.36.2"]
# ///
"""minor_osm.py - open-data models for the minor indexes (see minor_write.py, MINOR_FORMAT.md).

Sources: OSM PBF (intersections, freeway ramps) and the G-NAF CSVs of ../opendata
(localities, streets).  IDs come from sad_write's assignment (sad_ids.tsv written by
`sad_write.py ids|build`): STID = street-name serial, ARCD = 0x1e000000 + locality serial.
No disc data is read here.

  python3 minor_osm.py extract PBF CACHE.pkl            # OSM pass (~minutes, 4 procs)
  python3 minor_osm.py build CACHE.pkl IDS.tsv OPENDATA_DIR OUTDIR [--zone 1]
  python3 minor_osm.py check OUTDIR [zone]
"""
import os, sys, pathlib  # noqa: E401  kiwi-tools path bootstrap: makes every src/<area>/ importable, sets KIWI_WORK
_REPO = next(p for p in pathlib.Path(__file__).resolve().parents if (p / "pyproject.toml").is_file())
sys.path[:0] = [str(d) for d in sorted((_REPO / "src").iterdir()) if d.is_dir() and str(d) not in sys.path]
os.environ.setdefault("KIWI_WORK", str(_REPO.parent))  # work folder: inputs and outputs live outside the repo
import os, sys, csv, math, time, pickle, struct, argparse
from collections import defaultdict, Counter

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, '..', 'opendata'))
import numpy as np                                     # noqa: E402
import minor_write as mw                               # noqa: E402
import dctr                                            # noqa: E402
from dctr_sad import p6_encode, p6_decode              # noqa: E402
from sad_write import asc                              # noqa: E402
from detnum import dist_mm, mean_ll                    # noqa: E402

ROADS = {'motorway', 'trunk', 'primary', 'secondary', 'tertiary', 'unclassified', 'residential',
         'living_street', 'road', 'service', 'track', 'motorway_link', 'trunk_link',
         'primary_link', 'secondary_link', 'tertiary_link'}
LINKS = {'motorway_link', 'trunk_link'}
FWY_HW = {'motorway', 'trunk'}
MESH_ORIGIN = (-50.0, 106.25)   # INDEXDAT volume FMNC (ZNARCSRC) PID minimum on the AU disc
ABBR = {'ST': 'STREET', 'RD': 'ROAD', 'AVE': 'AVENUE', 'AV': 'AVENUE', 'DR': 'DRIVE', 'HWY': 'HIGHWAY',
        'FWY': 'FREEWAY', 'PL': 'PLACE', 'CT': 'COURT', 'CRES': 'CRESCENT', 'TCE': 'TERRACE',
        'PDE': 'PARADE', 'BLVD': 'BOULEVARD', 'LN': 'LANE', 'CL': 'CLOSE', 'WY': 'WAY'}


def norm(name):
    s = asc(name.replace('’', "'"))
    w = s.split(' ')
    if len(w) > 1 and w[-1] in ABBR:
        w[-1] = ABBR[w[-1]]
    return ' '.join(w)


# ---------------------------------------------------------------- OSM extraction
def _pass_a(job):
    import osm_pbf
    path, off, size = job
    pb = osm_pbf.read_block(path, off, size)
    st = osm_pbf.block_strings(pb)
    junc, ways = [], []
    for grp in pb.primitivegroup:
        if len(grp.dense.id):
            ids, lat, lon = osm_pbf.dense_arrays(pb, grp)
            for i, t in osm_pbf.dense_tags(grp, st):
                if t.get('highway') == 'motorway_junction':
                    junc.append((int(ids[i]), float(lat[i]), float(lon[i]), t.get('ref', ''),
                                 t.get('name', ''), t.get('exit_to', '')))
        for w in grp.ways:
            t = osm_pbf.obj_tags(w, st)
            hw = t.get('highway')
            if hw not in ROADS:
                continue
            nm = t.get('name', '')
            if not nm and hw not in LINKS and hw not in FWY_HW:
                continue
            refs = np.cumsum(np.array(w.refs, dtype=np.int64))
            ways.append((w.id, hw, nm, t.get('ref', ''), refs,
                         t.get('destination', '') or t.get('destination:street', ''), t.get('oneway', '')))
    return junc, ways


_NEED = None


def _init_b(need):
    global _NEED
    _NEED = need


def _pass_b(job):
    import osm_pbf
    path, off, size = job
    pb = osm_pbf.read_block(path, off, size)
    out = []
    for grp in pb.primitivegroup:
        if len(grp.dense.id):
            ids, lat, lon = osm_pbf.dense_arrays(pb, grp)
            m = np.isin(ids, _NEED, assume_unique=False)
            if m.any():
                out.append((ids[m], lat[m], lon[m]))
    return out


def extract(pbf, cache, procs=4):
    import multiprocessing as mp
    import osm_pbf
    t0 = time.time()
    jobs = [(pbf, o, s) for o, s in osm_pbf.blob_offsets(pbf)]
    junc, ways = [], []
    with mp.Pool(procs) as pool:
        for j, w in pool.imap(_pass_a, jobs, chunksize=8):     # ordered: block order
            junc += j; ways += w
    junc.sort(key=lambda j: j[0]); ways.sort(key=lambda w: w[0])
    print('pass A: %d ways, %d junctions [%.0fs]' % (len(ways), len(junc), time.time() - t0), flush=True)
    # nodes shared by >= 2 differently named roads
    names = sorted({norm(w[2]) for w in ways if w[2]})
    nid = {n: i for i, n in enumerate(names)}
    pn, pi = [], []
    for w in ways:
        if w[2] and w[1] not in LINKS:
            pn.append(w[4]); pi.append(np.full(len(w[4]), nid[norm(w[2])], dtype=np.int32))
    pn = np.concatenate(pn); pi = np.concatenate(pi)
    o = np.lexsort((pi, pn)); pn, pi = pn[o], pi[o]
    keep = np.ones(len(pn), bool); keep[1:] = (pn[1:] != pn[:-1]) | (pi[1:] != pi[:-1])
    pn, pi = pn[keep], pi[keep]
    multi = np.zeros(len(pn), bool)
    same = pn[1:] == pn[:-1]
    multi[1:] |= same; multi[:-1] |= same
    pn, pi = pn[multi], pi[multi]
    print('junction node/name pairs: %d [%.0fs]' % (len(pn), time.time() - t0), flush=True)
    fw = [w for w in ways if w[1] in FWY_HW or w[1] in LINKS]
    need = np.unique(np.concatenate([pn] + [w[4] for w in fw] + [np.array([j[0] for j in junc], np.int64)]))
    coords = {}
    with mp.Pool(procs, initializer=_init_b, initargs=(need,)) as pool:
        for res in pool.imap(_pass_b, jobs, chunksize=8):
            for i, la, lo in res:
                coords.update(zip(i.tolist(), zip(la.tolist(), lo.tolist())))
    print('pass B: %d/%d coords [%.0fs]' % (len(coords), len(need), time.time() - t0), flush=True)
    # freeway-side ways: motorway/trunk/links and every named way touching one of their nodes
    fwn = np.unique(np.concatenate([w[4] for w in fw]))
    allref = np.concatenate([w[4] for w in ways])
    widx = np.repeat(np.arange(len(ways)), [len(w[4]) for w in ways])
    touch = set(np.unique(widx[np.isin(allref, fwn)]).tolist())
    side = [(w[0], w[1], norm(w[2]) if w[2] else '', w[3], w[4].tolist(), w[5], w[6])
            for k, w in enumerate(ways)
            if w[1] in FWY_HW or w[1] in LINKS or (w[2] and k in touch)]
    # plain Python lists/ints/floats only (no numpy pickles, whose module paths differ by version)
    pickle.dump({'names': names, 'pn': pn.tolist(), 'pi': pi.tolist(), 'coords': coords, 'junc': junc,
                 'side': side},
                open(cache, 'wb'), protocol=4)
    print('wrote %s [%.0fs]' % (cache, time.time() - t0))



# ---------------------------------------------------------------- helpers
def read_ids(path):
    arcd, stid = {}, {}
    for line in open(path):
        k, v, n = line.rstrip('\n').split('\t')
        if k == 'ARCD':
            arcd[n] = int(v, 16)
        else:
            stid[n] = int(v)
    return arcd, stid


def dist_m(a, b):
    """integer mm (detnum metric; no libm)."""
    return dist_mm(a, b)


class Grid:
    """nearest-point lookup on a 0.05 deg grid."""
    def __init__(self, pts, cell=0.05):
        self.c, self.g = cell, defaultdict(list)
        for p in pts:
            self.g[(int(p[0] // cell), int(p[1] // cell))].append(p)

    def near(self, lat, lon, rmax=40, pred=None):
        gy, gx = int(lat // self.c), int(lon // self.c)
        best, bd = None, 1e18
        for r in range(rmax):
            for dy in range(-r, r + 1):
                for dx in range(-r, r + 1):
                    if max(abs(dy), abs(dx)) != r:
                        continue
                    for p in self.g.get((gy + dy, gx + dx), ()):
                        if pred and not pred(p):
                            continue
                        d = dist_m((lat, lon), p)
                        if d < bd or (d == bd and p < best):     # tie -> smallest point tuple
                            best, bd = p, d
            if best is not None and bd < r * self.c * 80000000:      # mm
                break
        return best, bd


def load_gnaf(od, arcd):
    """-> (locality centroids {name:(lat,lon)}, street points [(lat,lon,street,loc)])"""
    from sad_write import street_full
    locc = {}
    for r in csv.DictReader(open(os.path.join(od, 'localities.csv'), newline='')):
        try:
            locc[asc(r['locality_name'])] = (float(r['lat']), float(r['lon']))
        except ValueError:
            pass
    sp = []
    for r in csv.DictReader(open(os.path.join(od, 'streets.csv'), newline='')):
        try:
            sp.append((float(r['lat']), float(r['lon']), street_full(r), asc(r['locality_name'])))
        except ValueError:
            pass
    return locc, sp


# ---------------------------------------------------------------- FMCDT
def model_fmcdt(arcd, state='WESTERN AUSTRALIA'):
    """state None: the names already carry their state (national build)."""
    return sorted((a, n if state is None else '%s, %s' % (n, state)) for n, a in arcd.items())


# ---------------------------------------------------------------- ARCSR
def model_arcsr(arcd, locc, sp, origin=MESH_ORIGIN):
    """One entry per (locality, search mesh) that holds the locality centroid or any of its
    G-NAF street points; the point is the centroid when it lies in that mesh, otherwise the
    street point in the mesh nearest the centroid.  Within a mesh: Morton order (level 2)."""
    pts = defaultdict(list)
    q = lambda la, lo: p6_decode(p6_encode(la, lo))  # mesh of the stored (rounded) point
    for la, lo, _, l in sp:
        if l in arcd:
            pts[l].append(q(la, lo))
    cells = defaultdict(list)
    for l, a in arcd.items():
        c = locc.get(l)
        P = pts.get(l, [])
        if c is None:
            if not P:
                continue
            c = mean_ll(P)
        c = q(*c)
        best = {mw.mesh_number(c[0], c[1], origin): (0, c)}
        for p in P:
            m = mw.mesh_number(p[0], p[1], origin)
            d = dist_m(p, c)
            if m not in best or d < best[m][0]:
                best[m] = (d, p)
        for m, (_, p) in best.items():
            cells[m].append((a, p))
    out = []
    for m in sorted(cells):
        L = sorted(cells[m], key=lambda x: (mw.mesh_number(x[1][0], x[1][1], origin, 2), x[0]))
        out.append((m, [(a, p6_encode(*p)) for a, p in L]))
    return out


# ---------------------------------------------------------------- ITS
def model_its(cache, arcd, stid, sp, cluster_m=150.0):
    """Street pairs sharing an OSM node (named roads, links excluded).  Both names must be
    G-NAF street names (so they have a sad_write STID).  Nodes of one pair within cluster_m
    of each other are one intersection (dual carriageways, roundabouts).  ARCD: the locality
    of the nearest G-NAF street point of either street, preferring localities holding both."""
    names, pn, pi, coords = cache['names'], cache['pn'], cache['pi'], cache['coords']
    sid = np.array([stid.get(n, 0) for n in names], dtype=np.int64)
    byst = defaultdict(list)
    for la, lo, s, l in sp:
        if l in arcd:
            byst[s].append((la, lo, l))
    pairs = defaultdict(list)
    i, n = 0, len(pn)
    while i < n:
        j = i
        while j < n and pn[j] == pn[i]:
            j += 1
        ids = sorted({int(sid[pi[k]]) for k in range(i, j)} - {0})
        if len(ids) > 1 and int(pn[i]) in coords:
            c = coords[int(pn[i])]
            for a in range(len(ids)):
                for b in range(a + 1, len(ids)):
                    pairs[(ids[a], ids[b])].append(c)
        i = j
    rid = {v: k for k, v in stid.items()}
    recs, nloc_both = [], 0
    for (a, b), P in pairs.items():
        clusters = []
        for p in P:
            for cl in clusters:
                if dist_m(cl[0], p) < cluster_m * 1000:
                    cl.append(p); break
            else:
                clusters.append([p])
        for cl in clusters:
            m = mean_ll(cl)
            rep = min(cl, key=lambda p: (dist_m(p, m), p))
            la_, lb = byst.get(rid[a], []), byst.get(rid[b], [])
            both = {x[2] for x in la_} & {x[2] for x in lb}
            cand = [x for x in la_ + lb if x[2] in both] or la_ + lb
            if not cand:
                continue
            nloc_both += bool(both)
            loc = min(cand, key=lambda x: (dist_m(x, rep), x))[2]
            recs.append((a, b, arcd[loc], p6_encode(*rep)))
    recs.sort(key=lambda r: (r[0], r[1], r[2], r[3]))
    print('ITS: %d street pairs, %d intersections (%d with a locality shared by both streets)' % (
        len(pairs), len(recs), nloc_both))
    return recs


# ---------------------------------------------------------------- FWY
def model_fwy(cache, arcd, stid, locc, lkid_null=0, dedup_m=60.0, min_ways=5):
    """Freeways = names (and numeric refs) of highway=motorway ways (keys with >= min_ways
    ways; drops collector-distributor/exit fragments).  A ramp is a
    motorway_link/trunk_link chain leaving (EXIT) or joining (ENTRANCE) the freeway; its item
    name is the named road reached at the far end of the chain (kept only if it is a G-NAF
    street name or another freeway, which drops car-park/service-centre/destination noise),
    plus the exit number (motorway_junction ref) for exits.  Point = the node on the freeway."""
    coords, side = cache['coords'], cache['side']
    jref = {j[0]: j for j in cache['junc']}
    fw_ways = defaultdict(list)          # freeway key (name or numeric route ref) -> motorway ways
    for w in side:
        if w[1] == 'motorway':
            if w[2]:
                fw_ways[w[2]].append(w)
            for r in w[3].split(';'):
                if r.strip().isdigit():
                    fw_ways[r.strip()].append(w)
    fw_ways = {k: v for k, v in fw_ways.items() if len(v) >= min_ways}
    node_road = defaultdict(set)         # node -> names of non-link roads through it
    for w in side:
        if w[1] not in LINKS and w[2]:
            for nd in w[4]:
                node_road[nd].add(w[2])
    links = [w for w in side if w[1] in LINKS]
    out_l, in_l = defaultdict(list), defaultdict(list)
    for w in links:
        out_l[w[4][0]].append(w); in_l[w[4][-1]].append(w)
        if w[6] == 'no':                 # two-way link: usable both ways
            rw = (w[0], w[1], w[2], w[3], w[4][::-1], w[5], w[6])
            out_l[rw[4][0]].append(rw); in_l[rw[4][-1]].append(rw)

    def follow(start, fwd, own, depth=0, seen=None):
        """names of roads (other than own freeway's nodes) reached along link chains."""
        seen = seen or set()
        res = []
        for w in (out_l if fwd else in_l).get(start, []):
            if w[0] in seen:
                continue
            seen.add(w[0])
            seq = w[4] if fwd else w[4][::-1]
            hit = None
            for nd in seq[1:]:
                rn = node_road.get(nd, set()) - own
                if rn:
                    hit = sorted(rn)[0]; break
            sub = [hit] if hit else (follow(seq[-1], fwd, own, depth + 1, seen) if depth < 6 else [])
            if not sub and w[5]:             # fall back to the link's destination tag
                sub = [norm(w[5].split(';')[0])]
            res += sub
        return res
    locg = Grid([(c[0], c[1], l) for l, c in locc.items() if l in arcd])
    fwys = []
    for key in sorted(fw_ways):
        nodes = {nd for w in fw_ways[key] for nd in w[4]}
        own = {key} | {w[2] for w in fw_ways[key] if w[2]}
        groups = []
        for kych, gname, fwd in ((mw.KEY_ENTRANCE, 'ENTRANCE', False), (mw.KEY_EXIT, 'EXIT', True)):
            items = []
            for nd in sorted(nodes):
                if nd not in coords:
                    continue
                if not (out_l if fwd else in_l).get(nd):
                    continue
                c = coords[nd]
                names = set(n for n in follow(nd, fwd, own)
                            if n and n not in own and (n in stid or n in fw_ways))
                if fwd and nd in jref and jref[nd][3]:
                    names.add(asc(jref[nd][3].split(';')[0]))
                for nm in names:
                    items.append((nm, c))
            items.sort(key=lambda x: (x[0], x[1]))
            ded = []
            for nm, c in items:
                if ded and ded[-1][0] == nm and dist_m(ded[-1][1], c) < dedup_m * 1000:
                    continue
                ded.append((nm, c))
            if ded:
                its = []
                for nm, c in ded:
                    loc = locg.near(c[0], c[1])[0]
                    rl = p6_encode(*c)
                    its.append((nm, rl, {'RLXY': rl, 'ARCD': arcd[loc[2]] if loc else 0,
                                         'LKID': lkid_null.to_bytes(4, 'big'), 'NAME': '%s,%s' % (key, nm)}))
                groups.append((kych, gname, its))
        if groups:
            fwys.append((key, groups))
    print('FWY: %d freeways: %s' % (len(fwys), ', '.join('%s(%d)' % (k, sum(len(g[2]) for g in gs))
                                                          for k, gs in fwys)))
    return fwys


# ---------------------------------------------------------------- build / check
def build(a):
    t0 = time.time()
    cache = pickle.load(open(a.cache, 'rb'))
    arcd, stid = read_ids(a.ids)
    locc, sp = load_gnaf(a.opendata, arcd)
    os.makedirs(a.out, exist_ok=True)
    z = a.zone
    sizes = {}

    def wr(name, data):
        open(os.path.join(a.out, name), 'wb').write(data); sizes[name] = len(data)
    wr('FMCDT001.IDX', mw.build_fmcdt(model_fmcdt(arcd, a.state)))
    m = model_arcsr(arcd, locc, sp, tuple(float(x) for x in a.origin.split(',')))
    print('ARCSR: %d meshes, %d entries, %d localities' % (len(m), sum(len(L) for _, L in m), len(arcd)))
    wr('ARCSR%03d.IDX' % z, mw.build_arcsr(m, z))
    sr, dt = mw.build_its(model_its(cache, arcd, stid, sp), z, a.its_pinr)
    wr('ITSSR%03d.IDX' % z, sr); wr('ITSDT%03d.IDX' % z, dt)
    sr, dt = mw.build_fwy(model_fwy(cache, arcd, stid, locc, int(a.lkid_null, 0)), z, a.fwy_pinr)
    wr('FWYSR%03d.IDX' % z, sr); wr('FWYDT%03d.IDX' % z, dt)
    for k, v in sizes.items():
        print('  %-13s %10d B' % (k, v))
    print('built in %.0fs' % (time.time() - t0))


def check(out, zone=1):
    """Re-parse every output with the same parsers the disc selftest uses, rebuild from the
    parsed model (must be identical), and check cross references."""
    ok = True
    p = lambda n: os.path.join(out, n)
    rd = lambda n: open(p(n), 'rb').read()
    names = dict(mw.parse_fmcdt(rd('FMCDT001.IDX')))
    n_e, bad_e, _ = mw.fmcdt_check(rd('FMCDT001.IDX'))
    print('  FMCDT: %d entries, ARCD & 0xffffff != NXST: %d' % (n_e, bad_e))
    ok &= bad_e == 0
    ok &= mw._cmp('FMCDT001', mw.build_fmcdt(sorted(names.items())), rd('FMCDT001.IDX'))
    ids = os.path.join(out, '..', 'sad_ids.tsv')
    m = mw.parse_arcsr(rd('ARCSR%03d.IDX' % zone))
    ok &= mw._cmp('ARCSR', mw.build_arcsr(m, zone), rd('ARCSR%03d.IDX' % zone))
    miss = sum(a not in names for _, L in m for a, _ in L)
    inmesh = all(mw.mesh_number(*p6_decode(r), MESH_ORIGIN) == s for s, L in m for _, r in L)
    print('  ARCSR: %d meshes, %d entries, ARCD missing from FMCDT: %d, points inside own mesh: %s' % (
        len(m), sum(len(L) for _, L in m), miss, inmesh))
    ok &= miss == 0 and inmesh
    sr, dt = rd('ITSSR%03d.IDX' % zone), rd('ITSDT%03d.IDX' % zone)
    recs, leaves = mw.parse_its(sr, dt)
    pi_its = dctr.FrameFile(sr).d.word(80)
    s2, d2 = mw.build_its(recs, zone, pi_its)
    ok &= mw._cmp('ITSSR', s2, sr) & mw._cmp('ITSDT', d2, dt)
    good = all(r[0] < r[1] for r in recs) and recs == sorted(recs, key=lambda r: (r[0], r[1], r[2], r[3]))
    miss = sum(r[2] not in names for r in recs)
    print('  ITS: %d records, %d keys, sorted/STID<SIDC: %s, ARCD missing: %d' % (len(recs), len(leaves), good, miss))
    if os.path.exists(ids):
        _, stid = read_ids(ids)
        sv = set(stid.values())
        bad = sum(r[0] not in sv or r[1] not in sv for r in recs)
        print('  ITS: STIDs not in sad_ids.tsv: %d' % bad); ok &= bad == 0
    ok &= good and miss == 0
    sr, dt = rd('FWYSR%03d.IDX' % zone), rd('FWYDT%03d.IDX' % zone)
    fwys, mrecs = mw.parse_fwy(sr, dt)
    pi_fwy = dctr.FrameFile(sr).d.word(80)
    s2, d2 = mw.build_fwy(fwys, zone, pi_fwy)
    ok &= mw._cmp('FWYSR', s2, sr) & mw._cmp('FWYDT', d2, dt)
    miss = sum(i[2]['ARCD'] not in names for _, g in fwys for _, _, its in g for i in its)
    print('  FWY: %d freeways, %d match recs, %d ramps, ARCD missing: %d' % (
        len(fwys), len(mrecs), sum(len(its) for _, g in fwys for _, _, its in g), miss))
    ok &= miss == 0
    print('  POI-info indexes (word @80): ITSSR %d, FWYSR %d (WA-only INDEXDAT order SAD,ITS,FWY,POI = 1..4)'
          % (pi_its, pi_fwy))
    print('CHECK', 'PASS' if ok else 'FAIL')
    return ok


if __name__ == '__main__':
    if sys.argv[1] == 'extract':
        extract(sys.argv[2], sys.argv[3])
    elif sys.argv[1] == 'check':
        sys.exit(0 if check(sys.argv[2], int(sys.argv[3]) if len(sys.argv) > 3 else 1) else 1)
    else:
        ap = argparse.ArgumentParser()
        ap.add_argument('cmd'); ap.add_argument('cache'); ap.add_argument('ids')
        ap.add_argument('opendata'); ap.add_argument('out')
        ap.add_argument('--zone', type=int, default=1)
        ap.add_argument('--state', default='WESTERN AUSTRALIA')
        ap.add_argument('--origin', default='%r,%r' % MESH_ORIGIN)
        ap.add_argument('--lkid-null', default='0')
        ap.add_argument('--its-pinr', type=int, default=2, help='1-based INDEXDAT POI-info index of ITSDT')
        ap.add_argument('--fwy-pinr', type=int, default=3, help='1-based INDEXDAT POI-info index of FWYDT')
        build(ap.parse_args())
