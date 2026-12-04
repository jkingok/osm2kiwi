#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.13"
# dependencies = ["numpy==2.5.3", "protobuf==7.36.2"]
# ///
"""Snap G-NAF addresses, OSM POIs and streets to the shared KIWI link IDs.

Link IDs follow osm_link_ids.py (branch routing-region) exactly: one ID per routable OSM
way segment between junctions; junction = node used >=2 times across routable ways (or
twice by one way); ways sorted by way_id; segment index within way; IDs from 1. This
script rebuilds the segment geometry from the .pbf with the bundled pure-python reader
(src/opendata/osm_pbf.py, no pyosmium) and verifies it row-by-row against link_ids.tsv.

usage:
  python3 src/index/link_snap.py --pbf western-australia-261124.osm.pbf \
      --link-ids build/link_ids.tsv --opendata idx_build/opendata --out idx_build/links [--procs 4]

outputs (in --out):
  link_geom.npz          compact geometry cache (reused if newer than the pbf; --rebuild to force)
                         row i (OSM way order; link_id comes from the tsv): way_id, seg, from_node, to_node, oneway, hw,
                         name1/name2 (ids into names[]), pt_off (CSR offsets into lat/lon,
                         int32 1e-7 deg)
  addresses_linked.csv   addresses.csv + link_id, snap_dist_m, name_match, side
  pois_linked.csv        pois.csv + same columns (name match uses addr_street)
  streets_linked.csv     streets.csv + link_id, snap_dist_m, name_match, side, link_source
  link_verify.txt        reproduction check vs link_ids.tsv
rules:
  name_match=1  nearest link whose normalized OSM name/alt_name equals the normalized
                street name (uppercase, punctuation dropped, ST/STREET, RD/ROAD, ... and
                N/NORTH ... unified), within --name-radius (250 m)
  name_match=0  else nearest link of any name within --any-radius (100 m; POIs 250 m)
  blank         no link (link_id empty)
  side          L/R of the link direction from_node -> to_node AS GIVEN IN link_ids.tsv
                (flipped from OSM way order where rev=1); blank if unsnapped
  link_id       taken from link_ids.tsv by (way_id, seg), so stroke-ordered or any other
                numbering from osm_link_ids.py is honoured (rebuilt row order is irrelevant)
  streets       link_source=addr: most frequent name-matched link among that street's
                addresses (same name/type/suffix/locality; tie -> lowest link_id); else
                'snap' of the street point
determinism (no libm, no float accumulation; identical on every CPU / Python / numpy):
  coordinates are int 1e-7 deg (parsed exactly from the csv text; pbf nanodegrees rounded
  half-even); geometry is cut into <=75 m pieces whose ends are integer-interpolated; each
  query cell projects to integer micrometres with detnum's fixed cos table (kx at the cell
  centre).  Distance query->piece uses only int64 arithmetic plus correctly rounded IEEE
  ops (int->float, sqrt, /), is rounded to whole mm, and the winner is the minimum of
  (dist_mm, link_id): equal mm -> lowest link_id, then first piece in fixed piece order.
  side = sign of the int64 cross product of the chosen piece: >0 L, <=0 R.
"""
import os, sys, pathlib  # noqa: E401  kiwi-tools path bootstrap: makes every src/<area>/ importable, sets KIWI_WORK
_REPO = next(p for p in pathlib.Path(__file__).resolve().parents if (p / "pyproject.toml").is_file())
sys.path[:0] = [str(d) for d in sorted((_REPO / "src").iterdir()) if d.is_dir() and str(d) not in sys.path]
os.environ.setdefault("KIWI_WORK", str(_REPO.parent))  # work folder: inputs and outputs live outside the repo
import argparse, csv, io, os, re, sys, time, collections, zipfile
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..', 'opendata'))
import osm_pbf  # noqa: E402
from detnum import KY_UM, kx_nm, parse_e7, fmt_dm  # noqa: E402

ROUTABLE = {'motorway', 'motorway_link', 'trunk', 'trunk_link', 'primary', 'primary_link',
            'secondary', 'secondary_link', 'tertiary', 'tertiary_link', 'unclassified',
            'residential', 'living_street', 'service', 'road'}
NO_ACCESS = {'no', 'private'}


def routable(t):  # identical to osm_link_ids.py
    h = t.get('highway')
    if h not in ROUTABLE: return False
    if t.get('area') == 'yes': return False
    if t.get('access') in NO_ACCESS or t.get('motor_vehicle') in NO_ACCESS or t.get('motorcar') in NO_ACCESS:
        return False
    if h == 'service' and t.get('service') in ('parking_aisle', 'driveway', 'drive-through'):
        return False
    return True


def oneway(t):
    o = t.get('oneway')
    if o in ('yes', '1', 'true'): return 1
    if o == '-1': return -1
    if t.get('highway') in ('motorway', 'motorway_link') or t.get('junction') in ('roundabout', 'circular'):
        return 1
    return 0


# ---- name normalization ---------------------------------------------------
ABBR = {
    'STREET': 'ST', 'ROAD': 'RD', 'DRIVE': 'DR', 'AVENUE': 'AVE', 'AV': 'AVE', 'PLACE': 'PL',
    'COURT': 'CT', 'CRESCENT': 'CRES', 'CR': 'CRES', 'CRS': 'CRES', 'CLOSE': 'CL', 'LANE': 'LN',
    'TERRACE': 'TCE', 'TER': 'TCE', 'BOULEVARD': 'BVD', 'BOULEVARDE': 'BVD', 'BLVD': 'BVD',
    'PARADE': 'PDE', 'HIGHWAY': 'HWY', 'GROVE': 'GR', 'GV': 'GR', 'CIRCUIT': 'CCT',
    'ENTRANCE': 'ENT', 'ESPLANADE': 'ESP', 'GARDENS': 'GDNS', 'SQUARE': 'SQ', 'PARKWAY': 'PKWY',
    'FREEWAY': 'FWY', 'RETREAT': 'RTT', 'GLADE': 'GLD', 'GLDE': 'GLD', 'VISTA': 'VSTA',
    'CIRCLE': 'CIR', 'CRT': 'CT', 'PROMENADE': 'PROM', 'MEANDER': 'MNDR', 'APPROACH': 'APP',
    'CORNER': 'CNR', 'HEIGHTS': 'HTS', 'MOUNT': 'MT', 'TRACK': 'TRK', 'TRAIL': 'TRL',
    'BEND': 'BND', 'BROW': 'BRW', 'CHASE': 'CH', 'CONCOURSE': 'CON', 'COVE': 'CV',
    'ELBOW': 'ELB', 'FAIRWAY': 'FAWY', 'GARDEN': 'GDN', 'GATE': 'GTE', 'GATEWAY': 'GWY',
    'GREEN': 'GRN', 'HEATH': 'HTH', 'HILL': 'HL', 'HOLLOW': 'HLLW', 'JUNCTION': 'JNC',
    'LINK': 'LNK', 'LOOKOUT': 'LKT', 'NOOK': 'NK', 'OUTLOOK': 'OTLK', 'PASS': 'PS',
    'PATHWAY': 'PWAY', 'POINT': 'PT', 'QUAY': 'QY', 'RAMBLE': 'RMBL', 'REACH': 'RCH',
    'RIDGE': 'RDGE', 'ROW': 'RW', 'STRAND': 'STRA', 'TURN': 'TRN', 'VIEW': 'VW',
    'WALK': 'WK', 'WYND': 'WYN', 'NORTH': 'N', 'SOUTH': 'S', 'EAST': 'E', 'WEST': 'W',
    'EXTENSION': 'EX', 'UPPER': 'UP', 'LOWER': 'LR',
}
_PUNCT = re.compile(r"[^A-Z0-9 ]+")


def norm_name(s):
    if not s: return ''
    s = _PUNCT.sub(' ', s.upper().replace("'", '').replace('’', ''))
    return ' '.join(ABBR.get(t, t) for t in s.split())


# ---- pbf passes ------------------------------------------------------------
def _ways_job(job):
    path, off, size = job
    pb = osm_pbf.read_block(path, off, size)
    st = None
    out = []
    for grp in pb.primitivegroup:
        if not len(grp.ways): continue
        if st is None: st = osm_pbf.block_strings(pb)
        for w in grp.ways:
            t = osm_pbf.obj_tags(w, st)
            if not routable(t): continue
            refs = np.cumsum(np.array(w.refs, dtype=np.int64))
            if len(refs) < 2: continue
            out.append((w.id, refs, t.get('highway'), oneway(t), t.get('name', ''), t.get('alt_name', '')))
    return out


_NEED = None


def _nodes_job(job):
    path, off, size = job
    pb = osm_pbf.read_block(path, off, size)
    ids_l, la_l, lo_l = [], [], []
    for grp in pb.primitivegroup:
        if len(grp.dense.id):
            ids, lat, lon = osm_pbf.dense_e7(pb, grp)       # exact int 1e-7 deg
        elif len(grp.nodes):
            ids = np.array([n.id for n in grp.nodes], dtype=np.int64)
            ll = np.array([osm_pbf.node_e7(pb, n) for n in grp.nodes], dtype=np.int64).reshape(-1, 2)
            lat, lon = ll[:, 0], ll[:, 1]
        else:
            continue
        p = np.searchsorted(_NEED, ids)
        p[p >= len(_NEED)] = 0
        m = _NEED[p] == ids
        if m.any():
            ids_l.append(ids[m]); la_l.append(lat[m].astype(np.int32))
            lo_l.append(lon[m].astype(np.int32))
    if not ids_l: return None
    return np.concatenate(ids_l), np.concatenate(la_l), np.concatenate(lo_l)


def build_geometry(pbf, procs, log):
    global _NEED
    import multiprocessing as mp
    jobs = [(pbf, o, s) for o, s in osm_pbf.blob_offsets(pbf)]
    t0 = time.time()
    ctx = mp.get_context('fork')
    ways = []
    with ctx.Pool(procs) as pool:
        for r in pool.imap(_ways_job, jobs, chunksize=8):
            ways.extend(r)
    ways.sort(key=lambda w: w[0])
    log(f'routable ways {len(ways)} ({time.time()-t0:.0f}s)')
    allrefs = np.concatenate([w[1] for w in ways])
    uniq, cnt = np.unique(allrefs, return_counts=True)
    del allrefs
    _NEED = uniq
    ids_l, la_l, lo_l = [], [], []
    with ctx.Pool(procs) as pool:
        for r in pool.imap(_nodes_job, jobs, chunksize=8):
            if r is not None:
                ids_l.append(r[0]); la_l.append(r[1]); lo_l.append(r[2])
    nid = np.concatenate(ids_l); o = np.argsort(nid, kind='stable')
    nid, nla, nlo = nid[o], np.concatenate(la_l)[o], np.concatenate(lo_l)[o]
    log(f'nodes needed {len(uniq)} found {len(nid)} ({time.time()-t0:.0f}s)')
    names, name_ix = [''], {'': 0}

    def nix(s):
        s = norm_name(s)
        if s not in name_ix:
            name_ix[s] = len(names); names.append(s)
        return name_ix[s]
    L = collections.defaultdict(list)
    pts_la, pts_lo, pt_off = [], [], [0]
    tot = 0
    for wid, refs, hw, ow, nm, alt in ways:
        p = np.searchsorted(nid, refs); p[p >= len(nid)] = 0
        ok = nid[p] == refs
        refs, p = refs[ok], p[ok]
        if len(refs) < 2: continue
        use = cnt[np.searchsorted(uniq, refs)]
        cuts = [0] + (np.nonzero(use[1:-1] > 1)[0] + 1).tolist() + [len(refs) - 1]
        n1, n2 = nix(nm), nix(alt)
        la, lo = nla[p], nlo[p]
        for s, (a, b) in enumerate(zip(cuts, cuts[1:])):
            L['way_id'].append(wid); L['seg'].append(s); L['from_node'].append(refs[a])
            L['to_node'].append(refs[b]); L['oneway'].append(ow); L['hw'].append(hw)
            L['name1'].append(n1); L['name2'].append(n2)
            pts_la.append(la[a:b + 1]); pts_lo.append(lo[a:b + 1])
            tot += b - a + 1; pt_off.append(tot)
    hws = sorted(set(L['hw']))
    G = dict(way_id=np.array(L['way_id'], np.int64), seg=np.array(L['seg'], np.int32),
             from_node=np.array(L['from_node'], np.int64), to_node=np.array(L['to_node'], np.int64),
             oneway=np.array(L['oneway'], np.int8), name1=np.array(L['name1'], np.int32),
             name2=np.array(L['name2'], np.int32),
             hw=np.array([hws.index(h) for h in L['hw']], np.int8), hw_names=np.array(hws),
             pt_off=np.array(pt_off, np.int64), lat=np.concatenate(pts_la), lon=np.concatenate(pts_lo),
             names=np.array(names))
    log(f'links {len(G["way_id"])} points {tot} names {len(names)} ({time.time()-t0:.0f}s)')
    return G


def save_npz(path, arrays):
    """np.savez equivalent with fixed zip timestamps and no pickles (byte-reproducible)."""
    with zipfile.ZipFile(path, 'w', zipfile.ZIP_STORED) as zf:
        for k, v in arrays.items():
            buf = io.BytesIO()
            np.lib.format.write_array(buf, np.asarray(v), allow_pickle=False)
            zi = zipfile.ZipInfo(k + '.npy', date_time=(1980, 1, 1, 0, 0, 0))
            zi.external_attr = 0o644 << 16
            zf.writestr(zi, buf.getvalue())


def rdiv_np(a, b):
    """int64 a / b rounded half to even (b > 0), element-wise, exact."""
    q = a // b
    r2 = 2 * (a - q * b)
    return q + ((r2 > b) | ((r2 == b) & (q % 2 == 1)))


def kx_table(lat_e7):
    """detnum.kx_nm for an int64 array (one table entry per 0.001-deg band)."""
    lat_e7 = np.asarray(lat_e7, np.int64)
    ub, inv = np.unique(lat_e7 // 10000, return_inverse=True)
    return np.array([kx_nm(int(b) * 10000) for b in ub], np.int64)[inv.reshape(-1)]


def pair_um(a_la, a_lo, b_la, b_lo):
    """integer um (dx, dy) of point pairs (int64 1e-7 deg), kx at the pair's mid latitude."""
    kx = kx_table((a_la + b_la) // 2)
    return rdiv_np((b_lo - a_lo) * kx, 1000), (b_la - a_la) * KY_UM


def seg_lengths(G):
    """link lengths in m: sum of per-point-pair whole mm (int64), / 1000."""
    la = G['lat'].astype(np.int64); lo = G['lon'].astype(np.int64)
    dx, dy = pair_um(la[:-1], lo[:-1], la[1:], lo[1:])
    dx, dy = dx.astype(np.float64), dy.astype(np.float64)
    d = np.floor((np.sqrt(dx * dx + dy * dy) + 500.0) / 1000.0).astype(np.int64)
    c = np.concatenate([[0], np.cumsum(d)])
    off = G['pt_off']
    return (c[off[1:] - 1] - c[off[:-1]]) / 1000.0


LINK_ID = None    # rebuilt row i -> link_id from link_ids.tsv
LINK_REV = None   # rebuilt row i -> 1 if the tsv link runs against OSM way order


def verify(G, tsv, log):
    """Match rebuilt segments to link_ids.tsv by (way_id, seg); take link_id (and rev) from the
    tsv, so any numbering the routing thread chooses (way order, stroke order...) is honoured."""
    global LINK_ID, LINK_REV
    with open(tsv) as f:
        hdr = f.readline().rstrip('\n').split('\t')
    ix = {c: i for i, c in enumerate(hdr)}
    use = [ix[c] for c in ('link_id', 'way_id', 'seg', 'from_node', 'to_node', 'n_pts')]
    cols = np.loadtxt(tsv, delimiter='\t', skiprows=1, usecols=use, dtype=np.int64, ndmin=2)
    rev = (np.loadtxt(tsv, delimiter='\t', skiprows=1, usecols=(ix['rev'],), dtype=np.int64, ndmin=1)
           if 'rev' in ix else np.zeros(len(cols), np.int64))
    lens = np.loadtxt(tsv, delimiter='\t', skiprows=1, usecols=(ix['length_m'],), dtype=np.float64, ndmin=1)
    n_t, n_g = len(cols), len(G['way_id'])
    msg = [f'link_ids.tsv rows {n_t} ({"with" if "rev" in ix else "no"} rev column), rebuilt links {n_g}']
    key_g = G['way_id'].astype(np.int64) * 100000 + G['seg'].astype(np.int64)
    key_t = cols[:, 1] * 100000 + cols[:, 2]
    order = np.argsort(key_t)
    pos = np.searchsorted(key_t[order], key_g)
    pos = np.clip(pos, 0, n_t - 1)
    found = key_t[order][pos] == key_g
    j = order[pos]                       # tsv row for each rebuilt row
    npts = np.diff(G['pt_off'])
    f_g, t_g = G['from_node'].astype(np.int64), G['to_node'].astype(np.int64)
    r = rev[j]
    ends_ok = np.where(r == 1, (cols[j, 3] == t_g) & (cols[j, 4] == f_g),
                       (cols[j, 3] == f_g) & (cols[j, 4] == t_g))
    ok = found & ends_ok & (cols[j, 5] == npts)
    bad = np.nonzero(~ok)[0]
    msg.append(f'(way_id,seg)->link_id matched {int(found.sum())}; reversed {int((r[found] == 1).sum())}; '
               f'(ends,n_pts) mismatches: {len(bad) + abs(n_t - n_g)}')
    for i in bad[:10]:
        msg.append(f'  rebuilt row {i}: way {int(G["way_id"][i])} seg {int(G["seg"][i])} tsv {cols[j[i]].tolist()} rev {int(r[i])}')
    dl = np.abs(seg_lengths(G) - lens[j])
    msg.append(f'length_m |diff| max {dl[found].max():.2f} m, >0.15 m: {int((dl[found] > 0.15).sum())}')
    LINK_ID = np.where(found, cols[j, 0], -1)
    LINK_REV = np.where(found, r, 0)
    for m in msg: log(m)
    return len(bad) == 0 and n_t == n_g, msg


# ---- spatial index of short pieces ----------------------------------------
CELL = 40000      # 1e-7 deg (0.004 deg); >=364 m E-W anywhere in WA (lat <= 35.2 S)
PIECE_UM = 75000000   # max piece length (75 m); piece filed under its midpoint's cell, so a
                      # 3x3 cell search covers every piece within 364-37.5 m > 250 m of the query
K_TIE = 1 << 24       # dist_mm * K_TIE + (link_id + 1): selection key, link ids < 2**24 - 1


def cell_key(lat, lon):
    """int 1e-7 deg arrays -> cell key (exact integer floor division)."""
    cy = (np.asarray(lat, np.int64) + 900000000) // CELL
    cx = (np.asarray(lon, np.int64) + 1800000000) // CELL
    return cy * 1000000 + cx


def link_mask(G, lat, lon, pad=50000):
    """links whose bounding box meets the query extent (min/max of lat/lon, int 1e-7 deg)
    grown by pad (default 0.005 deg > 250 m + half a piece everywhere south to 50 S).
    Every link with a piece inside the snap radius of a query passes, so snapping on the
    subset gives the same result as on all links (piece order and link ids unchanged)."""
    off = G['pt_off']
    st = off[:-1]
    la, lo = G['lat'].astype(np.int64), G['lon'].astype(np.int64)
    a, b = int(lat.min()) - pad, int(lat.max()) + pad
    c, d = int(lon.min()) - pad, int(lon.max()) + pad
    return ((np.maximum.reduceat(la, st) >= a) & (np.minimum.reduceat(la, st) <= b) &
            (np.maximum.reduceat(lo, st) >= c) & (np.minimum.reduceat(lo, st) <= d))


def build_pieces(G, mask=None):
    """pieces of all links, or only of the links in mask (link indices stay global)."""
    la = G['lat'].astype(np.int64); lo = G['lon'].astype(np.int64)
    off = G['pt_off']
    nl = len(off) - 1
    link_of_pt = np.repeat(np.arange(nl, dtype=np.int32), np.diff(off))
    valid = np.ones(len(la), bool); valid[off[1:] - 1] = False   # segment i -> pts i,i+1
    if mask is not None:
        valid &= np.repeat(np.asarray(mask, bool), np.diff(off))
    si = np.nonzero(valid)[0]
    a_la, a_lo, b_la, b_lo = la[si], lo[si], la[si + 1], lo[si + 1]
    dx, dy = pair_um(a_la, a_lo, b_la, b_lo)
    dx, dy = dx.astype(np.float64), dy.astype(np.float64)
    nsub = np.maximum(1, np.ceil(np.sqrt(dx * dx + dy * dy) / PIECE_UM)).astype(np.int64)
    rep = np.repeat(np.arange(len(si)), nsub)
    j = np.arange(len(rep)) - np.repeat(np.cumsum(nsub) - nsub, nsub)
    ns = nsub[rep]
    dla, dlo = (b_la - a_la)[rep], (b_lo - a_lo)[rep]
    P = dict(alat=a_la[rep] + rdiv_np(dla * j, ns), alon=a_lo[rep] + rdiv_np(dlo * j, ns),
             blat=a_la[rep] + rdiv_np(dla * (j + 1), ns), blon=a_lo[rep] + rdiv_np(dlo * (j + 1), ns),
             link=link_of_pt[si][rep])
    key = cell_key((P['alat'] + P['blat']) // 2, (P['alon'] + P['blon']) // 2)
    o = np.argsort(key, kind='stable')
    for kk in P: P[kk] = P[kk][o]
    key = key[o]
    uk, st = np.unique(key, return_index=True)
    en = np.append(st[1:], len(key))
    P['cells'] = dict(zip(uk.tolist(), zip(st.tolist(), en.tolist())))
    P['n1'] = G['name1'][P['link']]; P['n2'] = G['name2'][P['link']]
    return P


def snap(P, qlat, qlon, qname, name_r_mm, any_r_mm, qok=None):
    """qlat/qlon: int 1e-7 deg; qname: name id per query (<=0 none); qok: valid-coordinate mask.
    Returns link idx (-1), dist mm (-1), match (1/0/-1), side (+1 L, -1 R, 0)."""
    n = len(qlat)
    qlat = np.asarray(qlat, np.int64); qlon = np.asarray(qlon, np.int64)
    rl = np.full(n, -1, np.int64); rd = np.full(n, -1, np.int64); rm = np.full(n, -1, np.int8)
    rs = np.zeros(n, np.int8)
    ok = np.ones(n, bool) if qok is None else np.asarray(qok, bool)
    keys = np.full(n, -1, np.int64); keys[ok] = cell_key(qlat[ok], qlon[ok])
    o = np.argsort(keys, kind='stable'); ks = keys[o]
    uk, st = np.unique(ks, return_index=True); en = np.append(st[1:], n)
    cells = P['cells']
    tie_all = np.where(LINK_ID >= 0, LINK_ID + 1, K_TIE - 1).astype(np.int64)
    BIG = np.iinfo(np.int64).max
    for kv, s0, e0 in zip(uk.tolist(), st.tolist(), en.tolist()):
        if kv < 0: continue
        rng = [cells[c] for c in (kv + dy * 1000000 + dx for dy in (-1, 0, 1) for dx in (-1, 0, 1)) if c in cells]
        if not rng: continue
        pi = np.concatenate([np.arange(a, b) for a, b in rng])
        idx_all = o[s0:e0]
        lat_c = (kv // 1000000) * CELL - 900000000 + CELL // 2      # cell centre, 1e-7 deg
        lon_c = (kv % 1000000) * CELL - 1800000000 + CELL // 2
        kx = kx_nm(lat_c)                                            # nm per 1e-7 deg lon
        ax = rdiv_np((P['alon'][pi] - lon_c) * kx, 1000); ay = (P['alat'][pi] - lat_c) * KY_UM
        bx = rdiv_np((P['blon'][pi] - lon_c) * kx, 1000); by = (P['blat'][pi] - lat_c) * KY_UM
        dx = bx - ax; dy = by - ay
        l2 = dx * dx + dy * dy
        sl = np.sqrt(l2.astype(np.float64))
        tie = tie_all[P['link'][pi]]
        pn1, pn2 = P['n1'][pi], P['n2'][pi]
        for c0 in range(0, len(idx_all), 256):
            idx = idx_all[c0:c0 + 256]
            qx = rdiv_np((qlon[idx] - lon_c) * kx, 1000)[:, None]
            qy = ((qlat[idx] - lat_c) * KY_UM)[:, None]
            ux = qx - ax; uy = qy - ay                              # int64, |.| < 1.1e9 um
            dot = ux * dx + uy * dy
            cross = dx * uy - dy * ux
            ea = ux * ux + uy * uy
            vx = qx - bx; vy = qy - by
            eb = vx * vx + vy * vy
            with np.errstate(divide='ignore', invalid='ignore'):
                d_um = np.where(dot <= 0, np.sqrt(ea.astype(np.float64)),
                                np.where(dot >= l2, np.sqrt(eb.astype(np.float64)),
                                         np.abs(cross).astype(np.float64) / sl))
            mm = np.floor((d_um + 500.0) / 1000.0).astype(np.int64)
            key = mm * K_TIE + tie
            r = np.arange(len(idx))
            qn = qname[idx][:, None]
            mask = ((pn1 == qn) | (pn2 == qn)) & (qn > 0)
            keyn = np.where(mask, key, BIG)
            jn = keyn.argmin(1); hn = keyn[r, jn] != BIG; bn = mm[r, jn]
            ja = key.argmin(1); ba = mm[r, ja]
            use_n = hn & (bn <= name_r_mm)
            use_a = ~use_n & (ba <= any_r_mm)
            j = np.where(use_n, jn, ja); b = np.where(use_n, bn, ba)
            hit = use_n | use_a
            cr = cross[r, j]
            rl[idx] = np.where(hit, P['link'][pi[j]], -1)
            rd[idx] = np.where(hit, b, -1)
            rm[idx] = np.where(use_n, 1, np.where(use_a, 0, -1))
            rs[idx] = np.where(hit, np.where(cr > 0, 1, -1), 0)
    return rl, rd, rm, rs


# ---- csv io -----------------------------------------------------------------
def read_cols(path, fields):
    with open(path, newline='', encoding='utf-8') as f:
        r = csv.reader(f); h = next(r)
        ix = [h.index(c) for c in fields]
        out = [[] for _ in fields]
        for row in r:
            for k, i in enumerate(ix): out[k].append(row[i])
    return h, out


def write_linked(src, dst, extra_cols, extra):
    with open(src, newline='', encoding='utf-8') as f, open(dst, 'w', newline='', encoding='utf-8') as g:
        r = csv.reader(f); w = csv.writer(g, lineterminator='\n')
        w.writerow(next(r) + extra_cols)
        for i, row in enumerate(r):
            w.writerow(row + [c[i] for c in extra])


def fmt(rl, rd, rm, rs):
    lid = ['' if l < 0 or LINK_ID[l] < 0 else str(int(LINK_ID[l])) for l in rl.tolist()]
    # side is computed along OSM way order; flip it where the tsv link runs the other way
    rs = np.where((rl >= 0) & (LINK_REV[np.maximum(rl, 0)] == 1), -rs, rs)
    dist = ['' if l < 0 else fmt_dm(d) for l, d in zip(rl.tolist(), rd.tolist())]
    nm = ['' if m < 0 else str(m) for m in rm.tolist()]
    sd = {1: 'L', -1: 'R', 0: ''}
    return [lid, dist, nm, [sd[s] for s in rs.tolist()]]


def stats(tag, rl, rd, rm, mask, log):
    n = int(mask.sum())
    if not n: return
    m1 = int(((rm == 1) & mask).sum()); m0 = int(((rm == 0) & mask).sum())
    d = rd[mask & (rl >= 0) & (rd >= 0)] / 1000.0
    pc = np.percentile(d, [50, 90, 95, 99]) if len(d) else [np.nan] * 4
    log(f'{tag}: n={n} name={m1} ({100*m1/n:.1f}%) fallback={m0} ({100*m0/n:.1f}%) '
        f'none={n-m1-m0} ({100*(n-m1-m0)/n:.1f}%) dist p50/90/95/99 = ' + '/'.join(f'{x:.1f}' for x in pc))


def coords_e7(xs):
    """csv text -> (int64 1e-7 deg array, valid mask), exact decimal parsing."""
    v = [parse_e7(x) for x in xs]
    return np.array([0 if x is None else x for x in v], np.int64), np.array([x is not None for x in v])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--pbf', required=True); ap.add_argument('--link-ids', required=True)
    ap.add_argument('--opendata', required=True); ap.add_argument('--out', required=True)
    ap.add_argument('--procs', type=int, default=4); ap.add_argument('--rebuild', action='store_true')
    ap.add_argument('--name-radius', type=float, default=250.0)
    ap.add_argument('--any-radius', type=float, default=100.0)
    ap.add_argument('--poi-any-radius', type=float, default=250.0)
    ap.add_argument('--geom', help='geometry cache (default OUT/link_geom.npz); one national cache '
                                   'can serve every state run')
    ap.add_argument('--geometry-only', action='store_true', help='build/verify the cache and stop')
    ap.add_argument('--chunk', type=int, default=0,
                    help='snap addresses in blocks of N rows (bounded memory; same output)')
    ap.add_argument('--subset', action='store_true',
                    help='index only links near this run\'s queries (same result, less memory)')
    a = ap.parse_args()
    t0 = time.time()
    os.makedirs(a.out, exist_ok=True)

    def log(s):
        print(f'[{time.time()-t0:6.0f}s] {s}', flush=True)
    cache = a.geom or os.path.join(a.out, 'link_geom.npz')
    if not a.rebuild and os.path.exists(cache) and os.path.getmtime(cache) > os.path.getmtime(a.pbf):
        G = dict(np.load(cache, allow_pickle=True)); log('geometry from cache')
    else:
        G = build_geometry(a.pbf, a.procs, log)
        save_npz(cache, G)
    good, msg = verify(G, a.link_ids, log)
    with open(os.path.join(a.out, 'link_verify.txt'), 'w') as f:
        f.write('\n'.join(msg) + '\n')
    if not good:
        log('WARNING: rebuilt links do not reproduce link_ids.tsv exactly')
    if a.geometry_only:
        return
    mask = None
    if a.subset:
        ext = []
        for fn_ in ('addresses.csv', 'pois.csv', 'streets.csv'):
            _, (xla, xlo) = read_cols(os.path.join(a.opendata, fn_), ['lat', 'lon'])
            (xla, k1), (xlo, k2) = coords_e7(xla), coords_e7(xlo)
            k = k1 & k2
            if k.any():
                ext.append((xla[k].min(), xla[k].max(), xlo[k].min(), xlo[k].max()))
        e = np.array(ext, np.int64)
        mask = link_mask(G, np.array([e[:, 0].min(), e[:, 1].max()]), np.array([e[:, 2].min(), e[:, 3].max()]))
        log(f'subset: {int(mask.sum())} of {len(mask)} links near the queries')
    P = build_pieces(G, mask); log(f'pieces {len(P["link"])} cells {len(P["cells"])}')
    NR, AR, PR = (int(round(x * 1000)) for x in (a.name_radius, a.any_radius, a.poi_any_radius))  # mm
    name_ix = {s: i for i, s in enumerate(G['names'].tolist())}

    def qnames(strs):
        return np.array([name_ix.get(norm_name(s), -1) if s.strip() else -1 for s in strs], np.int64)
    cols = ['link_id', 'snap_dist_m', 'name_match', 'side']

    # addresses
    src = os.path.join(a.opendata, 'addresses.csv')
    if a.chunk:
        votes = snap_addresses_chunked(a, src, P, qnames, NR, AR, cols, log)
    else:
        votes = snap_addresses(a, src, P, qnames, NR, AR, cols, log)
    poi_street_snap(a, P, qnames, NR, AR, PR, cols, votes, log)


def snap_addresses_chunked(a, src, P, qnames, NR, AR, cols, log):
    """the same per-address snap in blocks of --chunk rows (bounded memory for big states);
    output rows and street votes are identical to the one-block run."""
    votes = collections.defaultdict(collections.Counter)
    names = ['lat', 'lon', 'street_name', 'street_type', 'street_suffix', 'locality_name']
    with open(src, newline='', encoding='utf-8') as f, \
            open(os.path.join(a.out, 'addresses_linked.csv'), 'w', newline='', encoding='utf-8') as g:
        r = csv.reader(f); w = csv.writer(g, lineterminator='\n')
        h = next(r); w.writerow(h + cols)
        ix = [h.index(c) for c in names]
        n_tot = n_hit = 0
        while True:
            rows = []
            for row in r:
                rows.append(row)
                if len(rows) >= a.chunk:
                    break
            if not rows:
                break
            la, lo, sn, sty, ssf, loc = ([row[i] for row in rows] for i in ix)
            qn = qnames([f'{x} {y} {z}' for x, y, z in zip(sn, sty, ssf)])
            (la, ok), (lo, ok2) = coords_e7(la), coords_e7(lo); ok &= ok2
            rl, rd, rm, rs = snap(P, la, lo, qn, NR, AR, ok)
            ext = fmt(rl, rd, rm, rs)
            for i, row in enumerate(rows):
                w.writerow(row + [c[i] for c in ext])
            for i in np.nonzero(rm == 1)[0].tolist():
                votes[(sn[i], sty[i], ssf[i], loc[i])][int(rl[i])] += 1
            n_tot += len(rows); n_hit += int((rl >= 0).sum())
            log(f'addresses {n_tot} snapped ({n_hit} linked)')
    log('addresses_linked.csv written')
    return votes


def snap_addresses(a, src, P, qnames, NR, AR, cols, log):
    _, (la, lo, sn, sty, ssf, loc, mbb, mar) = read_cols(src, ['lat', 'lon', 'street_name', 'street_type',
                                                             'street_suffix', 'locality_name',
                                                             'in_mandurah_bbox', 'mandurah_area'])
    qn = qnames([f'{x} {y} {z}' for x, y, z in zip(sn, sty, ssf)])
    (la, ok), (lo, ok2) = coords_e7(la), coords_e7(lo); ok &= ok2
    log(f'addresses {len(la)} read; street name exists in OSM names: {100*(qn>0).mean():.1f}%')
    rl, rd, rm, rs = snap(P, la, lo, qn, NR, AR, ok)
    log('addresses snapped')
    stats('addresses WA', rl, rd, rm, np.ones(len(la), bool), log)
    stats('addresses in_mandurah_bbox', rl, rd, rm, np.array([x == '1' for x in mbb]), log)
    stats('addresses mandurah_area', rl, rd, rm, np.array([x not in ('', '0') for x in mar]), log)
    write_linked(src, os.path.join(a.out, 'addresses_linked.csv'), cols, fmt(rl, rd, rm, rs))
    log('addresses_linked.csv written')
    votes = collections.defaultdict(collections.Counter)
    for i in np.nonzero(rm == 1)[0].tolist():
        votes[(sn[i], sty[i], ssf[i], loc[i])][int(rl[i])] += 1
    del sn, sty, ssf, loc, mbb, mar, la, lo, qn, rl, rd, rm, rs
    return votes


def poi_street_snap(a, P, qnames, NR, AR, PR, cols, votes, log):
    # POIs
    src = os.path.join(a.opendata, 'pois.csv')
    _, (la, lo, ast, mbb) = read_cols(src, ['lat', 'lon', 'addr_street', 'in_mandurah_bbox'])
    (la, ok), (lo, ok2) = coords_e7(la), coords_e7(lo); ok &= ok2
    rl, rd, rm, rs = snap(P, la, lo, qnames(ast), NR, PR, ok)
    stats('pois WA', rl, rd, rm, np.ones(len(la), bool), log)
    stats('pois in_mandurah_bbox', rl, rd, rm, np.array([x == '1' for x in mbb]), log)
    write_linked(src, os.path.join(a.out, 'pois_linked.csv'), cols, fmt(rl, rd, rm, rs))

    # streets
    src = os.path.join(a.opendata, 'streets.csv')
    _, (la, lo, sn, sty, ssf, loc, mbb) = read_cols(src, ['lat', 'lon', 'street_name', 'street_type',
                                                        'street_suffix', 'locality_name', 'in_mandurah_bbox'])
    (la, ok), (lo, ok2) = coords_e7(la), coords_e7(lo); ok &= ok2
    qn = qnames([f'{x} {y} {z}' for x, y, z in zip(sn, sty, ssf)])
    rl, rd, rm, rs = snap(P, la, lo, qn, NR, AR, ok)
    lid, dist, nm, side = fmt(rl, rd, rm, rs)
    srcs = ['snap' if l >= 0 else '' for l in rl.tolist()]
    nv = 0
    for i, k in enumerate(zip(sn, sty, ssf, loc)):
        v = votes.get(k)
        if v:
            # most votes, tie -> lowest link_id (explicit; not Counter insertion order)
            best = min(v.items(), key=lambda kv: (-kv[1], int(LINK_ID[kv[0]])))[0]
            lid[i], dist[i], nm[i], side[i], srcs[i] = str(int(LINK_ID[best])), '', '1', '', 'addr'
            rm[i] = 1; rl[i] = best; rd[i] = -1; nv += 1
    log(f'streets {len(sn)}: link from addresses {nv}')
    stats('streets WA', rl, rd, rm, np.ones(len(sn), bool), log)
    stats('streets in_mandurah_bbox', rl, rd, rm, np.array([x == '1' for x in mbb]), log)
    write_linked(src, os.path.join(a.out, 'streets_linked.csv'), cols + ['link_source'],
                 [lid, dist, nm, side, srcs])
    log('done')


if __name__ == '__main__':
    main()
