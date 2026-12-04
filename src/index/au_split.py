#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.13"
# dependencies = ["numpy==2.5.3"]
# ///
"""au_split.py - split the national open-data inputs into the disc's Australian search zones.

  python3 src/index/au_split.py grid  --opendata OD --out ZD              # state grid from G-NAF
  python3 src/index/au_split.py gnaf  --opendata OD --out ZD --zone N     # per-zone G-NAF csvs
  python3 src/index/au_split.py pois  --pois pois.csv --out ZD            # per-zone OSM POIs
  python3 src/index/au_split.py cache --cache osm_cache.pkl --out ZD      # per-zone OSM road cache

OD holds one gnaf_extract.py output per state (OD/<ST>/{addresses,streets,localities}.csv,
made with --state ST, so every row carries a state column).  ZD/zNNN/ receives
opendata/{addresses,streets,localities,pois}.csv and osm_cache.pkl for zone NNN.

Zones (ZONESEL on the disc): 1 WA, 2 NT, 3 SA, 4 QLD, 5 NSW + ACT, 6 VIC, 7 TAS
(8/9 = NZ, no data).  Other Territories (G-NAF OT): rows inside zone 5's INDEXDAT bbox
(Jervis Bay, Wreck Bay) go to zone 5 with state JERVIS BAY TERRITORY; the rest (Christmas
Island, Cocos, Norfolk Island) lie outside every zone bbox and are dropped.

Locality keys are made national: locality_name becomes "NAME, STATE NAME" (state spelled
out, ACT = AUSTRALIAN CAPITAL TERRITORY), the string FMCDT shows and the ARCD sort key, so
two states' localities of the same name stay distinct inside one zone and across the set.

State of an OSM point (POI, junction node, freeway node): a 0.02 deg grid over 110..160 E,
45..9 S; a cell holding G-NAF street/locality points takes the state with the most points
(tie: lowest state code), empty cells take the state of their 4-neighbours by repeated
dilation (lowest code wins), so every land cell has a state.  Integer cell arithmetic on
1e-7 deg coordinates, no floats; the point is also required to lie in its zone's INDEXDAT
bbox (else it is dropped and counted).
"""
import os, sys, pathlib  # noqa: E401  kiwi-tools path bootstrap: makes every src/<area>/ importable, sets KIWI_WORK
_REPO = next(p for p in pathlib.Path(__file__).resolve().parents if (p / "pyproject.toml").is_file())
sys.path[:0] = [str(d) for d in sorted((_REPO / "src").iterdir()) if d.is_dir() and str(d) not in sys.path]
os.environ.setdefault("KIWI_WORK", str(_REPO.parent))  # work folder: inputs and outputs live outside the repo
import argparse, csv, os, pickle, sys, time
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, '..', 'opendata'))
from detnum import parse_e7    # noqa: E402

PRADO = os.path.abspath(os.path.join(HERE, '..', '..'))
STATES = ['WA', 'NT', 'SA', 'QLD', 'NSW', 'ACT', 'VIC', 'TAS']        # grid codes 1..8
STATE_NAME = {'WA': 'WESTERN AUSTRALIA', 'NT': 'NORTHERN TERRITORY', 'SA': 'SOUTH AUSTRALIA',
              'QLD': 'QUEENSLAND', 'NSW': 'NEW SOUTH WALES', 'ACT': 'AUSTRALIAN CAPITAL TERRITORY',
              'VIC': 'VICTORIA', 'TAS': 'TASMANIA', 'OT': 'JERVIS BAY TERRITORY'}
ZONE_OF = {'WA': 1, 'NT': 2, 'SA': 3, 'QLD': 4, 'NSW': 5, 'ACT': 5, 'VIC': 6, 'TAS': 7, 'OT': 5}
AU_ZONES = [1, 2, 3, 4, 5, 6, 7]
CELL = 200000                       # 0.02 deg in 1e-7 deg
LAT0, LON0 = -450000000, 1100000000
NY, NX = 1800, 2500                 # 45..9 S, 110..160 E


def zone_bboxes(disc=PRADO):
    """{zone: (minlat, minlon, maxlat, maxlon) int 1e-7 deg} from the reference INDEXDAT
    POI-info records (SADDTnnn), which every theme of a zone shares."""
    import dctr
    x = dctr.IndexDat.parse(open(os.path.join(disc, 'INDEXDAT.KWI'), 'rb').read())
    out = {}
    for p in x.pois:
        if p.filename[4:9] == 'SADDT':
            out[int(p.filename[-7:-4])] = tuple(parse_e7('%.7f' % c) for c in p.bbox())
    return out


def in_bbox(bb, la, lo):
    return bb[0] <= la <= bb[2] and bb[1] <= lo <= bb[3]


def cells(la, lo):
    """int64 arrays -> (row, col, inside-grid mask)"""
    r = (np.asarray(la, np.int64) - LAT0) // CELL
    c = (np.asarray(lo, np.int64) - LON0) // CELL
    ok = (r >= 0) & (r < NY) & (c >= 0) & (c < NX)
    return r, c, ok


class StateGrid:
    def __init__(self, path):
        self.g = np.load(path)['grid']
        self.bb = None

    def state(self, la, lo):
        """int64 arrays (1e-7 deg) -> grid state code per point (0 = outside the grid)."""
        r, c, ok = cells(la, lo)
        out = np.zeros(len(r), np.int64)
        out[ok] = self.g[r[ok], c[ok]]
        return out

    def zone(self, la, lo, bboxes):
        """-> (zone per point, 0 = outside; state code per point)"""
        st = self.state(la, lo)
        z = np.array([ZONE_OF[STATES[s - 1]] if s else 0 for s in st.tolist()], np.int64)
        la, lo = np.asarray(la, np.int64), np.asarray(lo, np.int64)
        for zn in AU_ZONES:
            bb = bboxes[zn]
            m = (z == zn) & ~((la >= bb[0]) & (la <= bb[2]) & (lo >= bb[1]) & (lo <= bb[3]))
            z[m] = 0
        return z, st


def read_ll(path):
    la, lo = [], []
    with open(path, newline='', encoding='latin-1') as f:
        r = csv.reader(f); h = next(r)
        i, j = h.index('lat'), h.index('lon')
        for row in r:
            a, b = parse_e7(row[i]), parse_e7(row[j])
            if a is not None and b is not None:
                la.append(a); lo.append(b)
    return np.array(la, np.int64), np.array(lo, np.int64)


def cmd_grid(a):
    t0 = time.time()
    cnt = np.zeros((len(STATES) + 1, NY, NX), np.int32)
    for k, st in enumerate(STATES, 1):
        for fn in ('streets.csv', 'localities.csv'):
            la, lo = read_ll(os.path.join(a.opendata, st, fn))
            r, c, ok = cells(la, lo)
            np.add.at(cnt[k], (r[ok], c[ok]), 1)
        print('grid: %s points added [%.0fs]' % (st, time.time() - t0), flush=True)
    has = cnt[1:].sum(0) > 0
    g = np.where(has, cnt[1:].argmax(0) + 1, 0).astype(np.uint8)   # argmax: first = lowest code
    it = 0
    big = np.uint8(255)
    while (g == 0).any():
        it += 1
        cand = np.full((4, NY, NX), big, np.uint8)
        cand[0, 1:, :] = g[:-1, :]; cand[1, :-1, :] = g[1:, :]
        cand[2, :, 1:] = g[:, :-1]; cand[3, :, :-1] = g[:, 1:]
        cand[cand == 0] = big
        m = cand.min(0)
        fill = (g == 0) & (m != big)
        if not fill.any():
            break
        g[fill] = m[fill]
    os.makedirs(a.out, exist_ok=True)
    np.savez_compressed(os.path.join(a.out, 'state_grid.npz'), grid=g)
    occ = {STATES[k - 1]: int(((g == k) & has).sum()) for k in range(1, len(STATES) + 1)}
    print('grid: %d occupied cells %s, filled by %d dilation steps [%.0fs]' % (int(has.sum()), occ, it,
                                                                             time.time() - t0))


def rewrite(src, dst_w, header_done, state, bb, stats, key):
    """copy one state csv into the zone csv with the national locality name."""
    sname = STATE_NAME[state]
    with open(src, newline='', encoding='latin-1') as f:
        r = csv.reader(f); h = next(r)
        if not header_done:
            dst_w.writerow(h)
        il, ila, ilo = h.index('locality_name'), h.index('lat'), h.index('lon')
        for row in r:
            if bb is not None:          # OT: only rows inside the zone bbox
                la, lo = parse_e7(row[ila]), parse_e7(row[ilo])
                if la is None or lo is None or not in_bbox(bb, la, lo):
                    stats[key + ' dropped (outside zone bbox)'] = stats.get(key + ' dropped (outside zone bbox)', 0) + 1
                    continue
            row[il] = '%s, %s' % (row[il], sname)
            dst_w.writerow(row)
            stats[key] = stats.get(key, 0) + 1
    return h


def cmd_gnaf(a):
    t0 = time.time()
    z = a.zone
    sts = [s for s in STATES + ['OT'] if ZONE_OF[s] == z]
    bbs = zone_bboxes(a.disc)
    od = os.path.join(a.out, 'z%03d' % z, 'opendata')
    os.makedirs(od, exist_ok=True)
    stats = {}
    for fn in ('addresses.csv', 'streets.csv', 'localities.csv'):
        with open(os.path.join(od, fn), 'w', newline='', encoding='latin-1') as g:
            w = csv.writer(g, lineterminator='\n')
            hd = None
            for st in sts:
                src = os.path.join(a.opendata, st, fn)
                if not os.path.exists(src):
                    continue
                h = rewrite(src, w, hd is not None, st, bbs[z] if st == 'OT' else None, stats,
                            '%s %s' % (st, fn))
                assert hd is None or h == hd, (src, h, hd)
                hd = h
    with open(os.path.join(od, 'split.log'), 'w') as f:
        for k in sorted(stats):
            f.write('%-50s %d\n' % (k, stats[k]))
            print('zone %d: %-50s %d' % (z, k, stats[k]))
    print('zone %d gnaf done [%.0fs]' % (z, time.time() - t0))


def cmd_pois(a):
    t0 = time.time()
    G = StateGrid(os.path.join(a.out, 'state_grid.npz'))
    bbs = zone_bboxes(a.disc)
    with open(a.pois, newline='', encoding='utf-8') as f:
        r = csv.reader(f); h = next(r); rows = list(r)
    il, io = h.index('lat'), h.index('lon')
    la = np.array([parse_e7(x[il]) for x in rows], np.int64)
    lo = np.array([parse_e7(x[io]) for x in rows], np.int64)
    zn, st = G.zone(la, lo, bbs)
    out = {}
    for zz in AU_ZONES:
        d = os.path.join(a.out, 'z%03d' % zz, 'opendata'); os.makedirs(d, exist_ok=True)
        f = open(os.path.join(d, 'pois.csv'), 'w', newline='', encoding='utf-8')
        w = csv.writer(f, lineterminator='\n'); w.writerow(h + ['state', 'state_name'])
        out[zz] = (f, w)
    n = {}
    for row, zz, s in zip(rows, zn.tolist(), st.tolist()):
        if not zz:
            n['dropped'] = n.get('dropped', 0) + 1
            continue
        stc = STATES[s - 1]
        out[zz][1].writerow(row + [stc, STATE_NAME[stc]])
        n[zz] = n.get(zz, 0) + 1
    for f, _ in out.values():
        f.close()
    print('pois per zone %s [%.0fs]' % (n, time.time() - t0))
    with open(os.path.join(a.out, 'pois_split.log'), 'w') as f:
        f.write('%s\n' % n)


def cmd_cache(a):
    t0 = time.time()
    G = StateGrid(os.path.join(a.out, 'state_grid.npz'))
    bbs = zone_bboxes(a.disc)
    C = pickle.load(open(a.cache, 'rb'))
    print('cache loaded [%.0fs]' % (time.time() - t0), flush=True)
    ids = sorted(C['coords'])
    la = np.array([parse_e7('%.7f' % C['coords'][i][0]) for i in ids], np.int64)
    lo = np.array([parse_e7('%.7f' % C['coords'][i][1]) for i in ids], np.int64)
    zn, _ = G.zone(la, lo, bbs)
    nz = dict(zip(ids, zn.tolist()))
    jz, _ = G.zone(np.array([parse_e7('%.7f' % j[1]) for j in C['junc']], np.int64),
                   np.array([parse_e7('%.7f' % j[2]) for j in C['junc']], np.int64), bbs)
    del la, lo
    rep = []
    for z in AU_ZONES:
        keep = [k for k, nd in enumerate(C['pn']) if nz.get(nd) == z]
        pn = [C['pn'][k] for k in keep]; pi = [C['pi'][k] for k in keep]
        side = [w for w in C['side'] if any(nz.get(nd) == z for nd in w[4])]
        junc = [j for j, zz in zip(C['junc'], jz.tolist()) if zz == z]
        need = set(pn) | {nd for w in side for nd in w[4]} | {j[0] for j in junc}
        coords = {i: C['coords'][i] for i in sorted(need) if i in C['coords']}
        d = os.path.join(a.out, 'z%03d' % z); os.makedirs(d, exist_ok=True)
        pickle.dump({'names': C['names'], 'pn': pn, 'pi': pi, 'coords': coords, 'junc': junc, 'side': side},
                    open(os.path.join(d, 'osm_cache.pkl'), 'wb'), protocol=4)
        rep.append('zone %d: %d junction node/name pairs, %d freeway-side ways, %d junctions, %d coords' % (
            z, len(pn), len(side), len(junc), len(coords)))
        print(rep[-1], '[%.0fs]' % (time.time() - t0), flush=True)
    with open(os.path.join(a.out, 'cache_split.log'), 'w') as f:
        f.write('\n'.join(rep) + '\n')


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('cmd', choices=['grid', 'gnaf', 'pois', 'cache'])
    ap.add_argument('--opendata', default=os.path.join(PRADO, 'idx_build', 'au', 'opendata'))
    ap.add_argument('--pois', default=os.path.join(PRADO, 'idx_build', 'au', 'osm', 'pois.csv'))
    ap.add_argument('--cache', default=os.path.join(PRADO, 'idx_build', 'au', 'osm', 'osm_cache.pkl'))
    ap.add_argument('--out', default=os.path.join(PRADO, 'idx_build', 'au', 'zones'))
    ap.add_argument('--disc', default=PRADO)
    ap.add_argument('--zone', type=int)
    a = ap.parse_args()
    {'grid': cmd_grid, 'gnaf': cmd_gnaf, 'pois': cmd_pois, 'cache': cmd_cache}[a.cmd](a)


if __name__ == '__main__':
    main()
