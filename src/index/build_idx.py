#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.13"
# dependencies = ["numpy==2.5.3", "protobuf==7.36.2"]
# ///
"""build_idx.py - the national (all-zone) clean-room DCTR index set for the Australia disc.

Every Australian zone of the disc manifest (ZONESEL: 1 WA, 2 NT, 3 SA, 4 QLD, 5 NSW+ACT,
6 VIC, 7 TAS) gets real data; NZ zones 8/9 stay empty frame files.  Always the factory
layout (INDEXDAT 8 volumes + 34 POI-info records, ZONESEL/ZN* as on the disc, DESL 5).

  python3 src/index/build_idx.py all OUT [options]          # every step below, one process each
  python3 src/index/build_idx.py ids OUT --zone N           # zone N's locality/street names
  python3 src/index/build_idx.py ids-merge OUT              # national ARCD/STID -> OUT/build/sad_ids.tsv
  python3 src/index/build_idx.py zone OUT --zone N --part sad|minor|poi
  python3 src/index/build_idx.py finish OUT                 # FMCDT, ARSSR, zones, empty NZ, INDEXDAT
  python3 src/index/build_idx.py validate OUT

Inputs: --zones ZD (src/index/au_split.py output: ZD/zNNN/opendata/*.csv, ZD/zNNN/links/*_linked.csv
from link_snap.py on the national link table, ZD/zNNN/osm_cache.pkl), --geom (national
link_geom.npz) + --link-ids (national link_ids.tsv) for freeway ramps, --disc (reference
manifest/templates only).  Steps run as separate processes so peak memory is one zone.

National ID spaces (shared by SAD, ITS, FWY, ARCSR, POI and FMCDT001):
  ARCD = 0x1e000000 + 16 * k, k = 1, 2, ... in byte order of the full locality key
         "LOCALITY, STATE NAME" over all zones (own rule: alphabetical, stride 16 leaves room
         for 15 inserts between neighbours; factory codes are alphabetical too, with irregular
         gaps, see INDEX_FORMAT.md)
  STID = 1, 2, ... in sorted order of the full street name over all zones (one ID per name)
"""
import os, sys, pathlib  # noqa: E401  kiwi-tools path bootstrap: makes every src/<area>/ importable, sets KIWI_WORK
_REPO = next(p for p in pathlib.Path(__file__).resolve().parents if (p / "pyproject.toml").is_file())
sys.path[:0] = [str(d) for d in sorted((_REPO / "src").iterdir()) if d.is_dir() and str(d) not in sys.path]
os.environ.setdefault("KIWI_WORK", str(_REPO.parent))  # work folder: inputs and outputs live outside the repo
import argparse, json, os, pickle, shutil, subprocess, sys, time
from argparse import Namespace
from collections import Counter

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, '..', 'opendata'))
import dctr                                   # noqa: E402
import zones                                  # noqa: E402
import zone_table                             # noqa: E402
import build_idx_wa as B                      # noqa: E402

PRADO = B.PRADO
AU_ZONES = [1, 2, 3, 4, 5, 6, 7]
ARCD_BASE = 0x1e000000
T0 = time.time()


def log(*a):
    print('[%6.0fs]' % (time.time() - T0), *a, flush=True)


def zdir(a, z):
    return os.path.join(a.zones, 'z%03d' % z)


def keep_zones(a):
    return zone_table.parse_zones(a.keep_zones) if getattr(a, 'keep_zones', None) else None


def ref_files(a):
    """expected INDEXDAT/ZONESEL/ZN* before frame sizes are set: from the zone table (own
    writer, --zone-table, optionally --keep-zones) or the reference disc."""
    if a.zone_table:
        files, _ = zone_table.build(zone_table.load(a.zone_table), keep_zones(a))
        return files
    rd = lambda rel: open(os.path.join(a.disc, rel), 'rb').read()
    return {rel: rd(rel) for rel in ['INDEXDAT.KWI'] + ['IDX/%s.IDX' % n for n in ['ZONESEL'] + zones.ZN]}


def template(a):
    if a.zone_table:
        x = zone_table.indexdat(zone_table.load(a.zone_table), keep_zones(a))
    else:
        x = dctr.IndexDat.parse(open(os.path.join(a.disc, 'INDEXDAT.KWI'), 'rb').read())
    nz = len(keep_zones(a)) if keep_zones(a) else 9
    assert len(x.pois) == {9: 34, 7: 26}.get(nz, len(x.pois)), len(x.pois)
    pos = {z: B.zone_positions(x, z) for z in range(1, 10)}
    vmin = {v.filename.split('\\')[-1]: tuple(v.bbox()[:2]) for v in x.volumes}
    return x, pos, vmin


def read_ids(path):
    arcd, stid = {}, {}
    for line in open(path, encoding='latin-1'):
        k, v, n = line.rstrip('\n').split('\t')
        if k == 'ARCD':
            arcd[n] = int(v, 16)
        else:
            stid[n] = int(v)
    return arcd, stid


def sad_ns(a, z, out, cmd='build', pinr=1, ids=None):
    linked = not a.no_links
    d = zdir(a, z)
    src = os.path.join(d, 'links') if linked else os.path.join(d, 'opendata')
    return Namespace(cmd=cmd, out=out, zone=z, bbox=None, span=a.span, lkid_null='0', state=None,
                     side=linked and not a.no_side, pinr=pinr, ids=ids,
                     csv=os.path.join(src, 'addresses_linked.csv' if linked else 'addresses.csv'),
                     streets=os.path.join(src, 'streets_linked.csv' if linked else 'streets.csv'),
                     localities=os.path.join(d, 'opendata', 'localities.csv'),
                     lkid_split=a.lkid_split, sad_lkid_absent=a.sad_lkid_absent)


# ---------------------------------------------------------------- steps
def step_ids(a):
    import sad_write
    work = os.path.join(a.out, 'build', 'ids_z%03d' % a.zone)
    os.makedirs(work, exist_ok=True)
    sad_write.build(sad_ns(a, a.zone, work, cmd='ids'))


def step_ids_merge(a):
    locs, streets = set(), set()
    for z in AU_ZONES:
        arcd, stid = read_ids(os.path.join(a.out, 'build', 'ids_z%03d' % z, 'sad_ids.tsv'))
        locs |= set(arcd); streets |= set(stid)
    import minor_write as mw
    codes = mw.fmcdt_codes(locs)          # ARCD = 0x1e000000 + FMCDT record offset
    path = os.path.join(a.out, 'build', 'sad_ids.tsv')
    with open(path, 'w', encoding='latin-1') as f:
        for l in sorted(locs):
            f.write('ARCD\t0x%08x\t%s\n' % (codes[l], l))
        for k, s in enumerate(sorted(streets), 1):
            f.write('STID\t%d\t%s\n' % (k, s))
    log('national IDs: %d localities (ARCD 0x%08x..0x%08x = 0x1e000000 + FMCDT record offset), '
        '%d street names' % (len(locs), min(codes.values()), max(codes.values()), len(streets)))


def stats_write(a, z, part, d):
    p = os.path.join(a.out, 'build', 'stats_z%03d_%s.json' % (z, part))
    json.dump(d, open(p, 'w'), sort_keys=True, indent=1)


def step_sad(a, z, pos):
    import sad_write
    idx = os.path.join(a.out, 'IDX')
    ns = sad_ns(a, z, idx, pinr=pos[z]['SADDT'], ids=read_ids(os.path.join(a.out, 'build', 'sad_ids.tsv')))
    sad_write.build(ns)
    os.replace(os.path.join(idx, 'sad_ids.tsv'), os.path.join(a.out, 'build', 'sad_ids_z%03d.tsv' % z))
    st = getattr(ns, 'lkid_stats', None)
    if st:
        log('zone %d lkid-split SADDT: %d points, %d real link id, %d dropped (odd postcode), %d unlinked' % (
            z, st['points'], st['kept'], st['dropped'], st['points'] - st['kept'] - st['dropped']))
        stats_write(a, z, 'sad', st)


def snapper(a):
    """f([(lat, lon, name)]) -> [link id | None] on the national geometry; only the links near
    the query points are indexed (per 1-degree tile; same result as indexing all links)."""
    import numpy as np
    import link_snap
    from detnum import e7
    G = dict(np.load(a.geom, allow_pickle=True))
    good, _ = link_snap.verify(G, a.link_ids, lambda m: log('link ids:', m))
    if not good:
        raise SystemExit('link_ids.tsv does not match link_geom.npz segments: re-run link_snap.py')
    ix = {s: i for i, s in enumerate(G['names'].tolist())}
    off = G['pt_off'][:-1]
    la_, lo_ = G['lat'].astype(np.int64), G['lon'].astype(np.int64)
    bb = (np.minimum.reduceat(la_, off), np.maximum.reduceat(la_, off),
          np.minimum.reduceat(lo_, off), np.maximum.reduceat(lo_, off))
    del la_, lo_

    def snap(pts):
        if not pts:
            return []
        la = np.array([e7(p[0]) for p in pts], np.int64); lo = np.array([e7(p[1]) for p in pts], np.int64)
        mask = np.zeros(len(off), bool)
        tiles = sorted(set(zip((la // 10000000).tolist(), (lo // 10000000).tolist())))
        for ty, tx in tiles:
            m = (la // 10000000 == ty) & (lo // 10000000 == tx)
            a0, a1 = int(la[m].min()) - 50000, int(la[m].max()) + 50000
            b0, b1 = int(lo[m].min()) - 50000, int(lo[m].max()) + 50000
            mask |= (bb[1] >= a0) & (bb[0] <= a1) & (bb[3] >= b0) & (bb[2] <= b1)
        P = link_snap.build_pieces(G, mask)
        qn = np.array([ix.get(link_snap.norm_name(p[2]), -1) for p in pts], np.int64)
        rl, rd, rm, rs = link_snap.snap(P, la, lo, qn, 250000, 100000)
        return [int(link_snap.LINK_ID[l]) if l >= 0 and link_snap.LINK_ID[l] > 0 else None for l in rl.tolist()]
    return snap


def step_minor(a, z, pos, vmin):
    import minor_osm as mo
    import minor_write as mw
    idx = os.path.join(a.out, 'IDX')
    cache = pickle.load(open(os.path.join(zdir(a, z), 'osm_cache.pkl'), 'rb'))
    arcd, stid = read_ids(os.path.join(a.out, 'build', 'sad_ids.tsv'))
    # streets: only this zone's SAD street names (national STIDs), as the single-zone build
    zst = read_ids(os.path.join(a.out, 'build', 'sad_ids_z%03d.tsv' % z))[1]
    stid = {n: stid[n] for n in zst}
    locc, sp = mo.load_gnaf(os.path.join(zdir(a, z), 'opendata'), arcd)
    wr = lambda n, b: open(os.path.join(idx, n), 'wb').write(b)
    m = mo.model_arcsr(arcd, locc, sp, vmin['ZNARCSRC.IDX'])
    log('zone %d ARCSR: %d meshes, %d entries' % (z, len(m), sum(len(L) for _, L in m)))
    wr('ARCSR%03d.IDX' % z, mw.build_arcsr(m, z))
    sr, dt = mw.build_its(mo.model_its(cache, arcd, stid, sp), z, pos[z]['ITSDT'])
    wr('ITSSR%03d.IDX' % z, sr); wr('ITSDT%03d.IDX' % z, dt)
    fwys = mo.model_fwy(cache, arcd, stid, locc, 0)
    items = [(key, it) for key, gs in fwys for _, _, its in gs for it in its]
    if 'FWYDT' not in pos[z]:
        log('zone %d has no FWY files in the disc manifest: %d freeways / %d ramps not written' % (
            z, len(fwys), len(items)))
        return
    n_l = 0
    if not a.no_links and items:
        from dctr_sad import p6_decode
        ids = snapper(a)([p6_decode(it[1]) + (key,) for key, it in items])
        for (key, it), lk in zip(items, ids):
            if lk is not None:
                it[2]['LKID'] = lk.to_bytes(4, 'big'); n_l += 1
    log('zone %d FWY: %d freeways, %d ramps, %d with a link id' % (z, len(fwys), len(items), n_l))
    sr, dt = mw.build_fwy(fwys, z, pos[z]['FWYDT'])
    wr('FWYSR%03d.IDX' % z, sr); wr('FWYDT%03d.IDX' % z, dt)


def step_poi(a, z, pos, vmin):
    import poi_write as pw
    idx = os.path.join(a.out, 'IDX')
    linked = not a.no_links
    pw.set_origin(*vmin['ARSSR001.IDX'])
    pw.FULL_STATE = None
    d = zdir(a, z)
    ns = Namespace(csv=os.path.join(d, 'links', 'pois_linked.csv') if linked else
                   os.path.join(d, 'opendata', 'pois.csv'),
                   localities=os.path.join(d, 'opendata', 'localities.csv'), bbox=None,
                   drop_generated=a.drop_generated, ids=os.path.join(a.out, 'build', 'sad_ids.tsv'),
                   lkid_split=a.lkid_split)
    pois = pw.load_pois(ns)
    dt, woff = pw.build_poidt(pois, z, lkid_zero=not a.poi_omit_lkid)
    sr, st = pw.build_poisr(pois, woff, z, a.slim, pos[z]['POIDT'])
    for n, b in (('POIDT%03d.IDX' % z, dt), ('POISR%03d.IDX' % z, sr)):
        open(os.path.join(idx, n), 'wb').write(b)
    pickle.dump([(p['lat'], p['lon'], p['ctgy'], w) for p, w in zip(pois, woff)],
                open(os.path.join(a.out, 'build', 'arssr_z%03d.pkl' % z), 'wb'), protocol=4)
    s = dict(pois=len(pois), linked=sum(p.get('lkid') is not None for p in pois), cities=st['cities'])
    if a.lkid_split:
        fc = pw.map_cat(pw.load_catmap(), 'amenity', 'fuel', 'fuel')
        fuel = [p for p in pois if p['ctgy'] == fc]
        s.update(omitted=sum(1 for p in pois if p.get('lkid_omit')), fuel=len(fuel),
                 fuel_linked=sum(p.get('lkid') is not None for p in fuel))
        stats_write(a, z, 'poi', s)
    log('zone %d POI: %s' % (z, s))


def step_finish(a, x, pos, vmin):
    import minor_osm as mo
    import minor_write as mw
    import poi_write as pw
    idx = os.path.join(a.out, 'IDX')
    if a.zone_table:                          # own writer, repo table (zone_table.py)
        for rel, b in ref_files(a).items():
            if rel.startswith('IDX/'):
                open(os.path.join(a.out, rel), 'wb').write(b)
    else:
        B.build_zones(idx, a.disc, factory=True)
    if a.own_genre_menu:
        import genre_write
        open(os.path.join(idx, 'ARGSR001.IDX'), 'wb').write(genre_write.build(genre_write.load_csv()))
    else:
        shutil.copyfile(os.path.join(a.disc, 'IDX', 'ARGSR001.IDX'), os.path.join(idx, 'ARGSR001.IDX'))
    arcd, _ = read_ids(os.path.join(a.out, 'build', 'sad_ids.tsv'))
    open(os.path.join(idx, 'FMCDT001.IDX'), 'wb').write(mw.build_fmcdt(mo.model_fmcdt(arcd, None)))
    pw.set_origin(*vmin['ARSSR001.IDX'])
    pois, woff, pg = [], [], []
    for z in AU_ZONES:
        for la, lo, c, w in pickle.load(open(os.path.join(a.out, 'build', 'arssr_z%03d.pkl' % z), 'rb')):
            pois.append(dict(lat=la, lon=lo, ctgy=c)); woff.append(w); pg.append(pos[z]['POIDT'])
    ar, nm = pw.build_arssr(pois, woff, 1, pg)
    open(os.path.join(idx, 'ARSSR001.IDX'), 'wb').write(ar)
    log('FMCDT001: %d localities; ARSSR001: %d POIs in %d meshes' % (len(arcd), len(pois), nm))
    B.build_empty_zones(a.disc, idx, x)
    n = B.finalize_indexdat(x, a.out)
    with open(os.path.join(a.out, 'build', 'build_info.txt'), 'w') as f:
        f.write('build_idx.py %s\n' % json.dumps(vars(a), sort_keys=True))
        f.write('INDEXDAT %d B\n' % n)
        for fn in sorted(os.listdir(idx)):
            f.write('%-14s %12d\n' % (fn, os.path.getsize(os.path.join(idx, fn))))
    log('finish done: %s' % a.out)


# ---------------------------------------------------------------- validation
def validate(a):
    """Re-parse every file, cross-check references across all zones. -> number of failures"""
    import numpy as np
    import minor_write as mw
    import sad as sadr
    import poi
    from dctr_sad import p6_decode, iter_records
    from dctr_poi import read_frame
    out, disc = a.out, a.disc
    idx = os.path.join(out, 'IDX')
    fails = []

    def ok(cond, what):
        print('  %-4s %s' % ('ok' if cond else 'FAIL', what), flush=True)
        if not cond:
            fails.append(what)
    rd = lambda n: open(os.path.join(idx, n), 'rb').read()
    print('== INDEXDAT (factory layout)')
    raw = open(os.path.join(out, 'INDEXDAT.KWI'), 'rb').read()
    x = dctr.IndexDat.parse(raw)
    REF = ref_files(a)
    fx = dctr.IndexDat.parse(REF['INDEXDAT.KWI'])
    ok(x.build() == raw, 'INDEXDAT re-parses and rebuilds identically')
    ok([r.filename for r in x.volumes] == [r.filename for r in fx.volumes] and
       [r.filename for r in x.pois] == [r.filename for r in fx.pois],
       'INDEXDAT %d volumes + %d POI-info records == reference, in reference order' % (len(x.volumes), len(x.pois)))
    same = lambda r, f: (r.decl, r.func, r.addr_decl, r.kb, r.title.build(), r.tail, r.min, r.max) == (
        f.decl, f.func, f.addr_decl, f.kb, f.title.build(), f.tail, f.min, f.max)
    ok(all(same(r, f) for r, f in zip(x.volumes + x.pois, fx.volumes + fx.pois)),
       'record types/functions/titles/bboxes == disc')
    refs = [r.filename for r in x.volumes + x.pois] + [r['name'] for t in x.ext for r in t.recs
                                                        if r['name'].upper().startswith('IDX\\')]
    ok(all(os.path.exists(os.path.join(out, f.replace('\\', '/'))) for f in refs),
       'every INDEXDAT reference exists (%d)' % len(refs))
    ok(all(r.frame_size * 2 == dctr.FrameFile(rd(r.filename[4:])[:65536]).mgmt_size for r in x.volumes + x.pois),
       'management-frame sizes match the files')
    pos = {z: B.zone_positions(x, z) for z in range(1, 10)}
    if keep_zones(a):
        ok(pos == {z: B.zone_positions(fx, z) for z in range(1, 10)} and not any(pos[z] for z in range(1, 10)
           if z not in keep_zones(a)), 'POI-info positions == reference, none for dropped zones')
    else:
        ok(pos[1] == B.FACTORY_POS, 'zone 1 positions SAD 1, ITS 10, FWY 19, POI 26')
    print('  POI-info positions:', {z: pos[z] for z in AU_ZONES})
    vmin = {v.filename.split('\\')[-1]: tuple(v.bbox()[:2]) for v in x.volumes}
    print('== zones')
    zfiles = set()
    for n in ['ZONESEL'] + zones.ZN:
        ok(rd(n + '.IDX') == REF['IDX/%s.IDX' % n], '%s == %s' % (n, 'zone table' if a.zone_table else 'disc file'))
        z = zones.ZoneFile(rd(n + '.IDX'))
        if n == 'ZONESEL':
            ok(z.parent.get('DESL') == 5, 'ZONESEL default zone DESL = 5')
        else:
            zfiles |= {r['NXFM'].rstrip(b'\0').decode()[4:] for r in z.zones}
    ok(all(os.path.exists(os.path.join(idx, f)) for f in zfiles), 'every ZN* file exists (%d)' % len(zfiles))
    extra = sorted(set(os.listdir(idx)) - ({f[4:] for f in refs} | zfiles))
    ok(not extra, 'every IDX file is referenced (unreferenced: %s)' % extra)
    bad = [(fn, f.name) for fn in sorted(os.listdir(idx))
           for d in dctr.FrameFile(rd(fn)[:65536]).details for f in d.fnmes.values() if f.name[4:] != fn]
    ok(not bad, 'every top-level FNME names its own file %s' % (bad[:5] or ''))
    print('== NZ zones (empty frame files)')
    emp = sorted(f for f in os.listdir(idx) if f[-7:-4] in ('008', '009'))
    nrec = []
    for fn in emp:
        ff = dctr.FrameFile(rd(fn))
        cnt = [ff.d.word(32)] if ff.d.kind == 'DP' else [ff.d.word(44), ff.d.word(76)]
        if any(cnt) or len(rd(fn)) > 4096:
            nrec.append(fn)
    if keep_zones(a) and not ({8, 9} & keep_zones(a)):
        ok(not emp, 'no NZ zone files (Australia-only manifest): %s' % emp)
    else:
        ok(not nrec and len(emp) == 18, '%d NZ zone files, 0 records %s' % (len(emp), nrec))
    ids_arcd, ids_stid = read_ids(os.path.join(out, 'build', 'sad_ids.tsv'))
    print('== FMCDT001 (national)')
    fm = dict(mw.parse_fmcdt(rd('FMCDT001.IDX')))
    ok(mw.build_fmcdt(sorted(fm.items())) == rd('FMCDT001.IDX'), 'FMCDT001 rebuilds identically')
    ok(fm == {v: k for k, v in ids_arcd.items()}, 'FMCDT == national sad_ids ARCDs/names (%d)' % len(fm))
    codes = sorted(fm)
    n_e, bad_e, _ = mw.fmcdt_check(rd('FMCDT001.IDX'))
    ok(bad_e == 0, 'FMCDT ARCD & 0xffffff == NXST (record offset) for %d/%d entries' % (n_e - bad_e, n_e))
    ok(all(fm[codes[i]] < fm[codes[i + 1]] for i in range(len(codes) - 1)),
       'FMCDT names alphabetical in ARCD order ("LOCALITY, STATE NAME")')
    used = set()                         # every ARCD written anywhere, checked at the end
    print('  by state: %s' % dict(Counter(n.rsplit(', ', 1)[1] for n in fm.values())))
    maxlink = len(np.load(a.geom, allow_pickle=True)['pt_off']) - 1 if not a.no_links else None
    lk_tot = Counter()

    def lkstat(what, vals):
        vals = [int.from_bytes(v, 'big') if isinstance(v, (bytes, bytearray)) and len(v) else
                (None if isinstance(v, (bytes, bytearray)) else v) for v in vals]
        nz = [v for v in vals if v]
        print('  %s LKID: %d records, %d real link ids, %d zero, %d absent' % (
            what, len(vals), len(nz), sum(v == 0 for v in vals), sum(v is None for v in vals)))
        k = what.split()[-1]
        lk_tot[k + ' real'] += len(nz)
        lk_tot[k + ' zero'] += sum(v == 0 for v in vals)
        lk_tot[k + ' absent'] += sum(v is None for v in vals)
        if maxlink:
            ok(all(1 <= v <= maxlink for v in nz) and all(v < 3000001 for v in nz),
               '%s link ids within the routable range 1..%d' % (what, maxlink))
    poi.IDX = idx
    poi.MESH_LAT0, poi.MESH_LON0 = vmin['ARSSR001.IDX']
    seen_stid = set()
    for zn in ([a.zone] if a.zone else AU_ZONES):
        p = pos[zn]
        print('== zone %d' % zn)
        z = sadr.SADFile(os.path.join(idx, 'SADSR%03d.IDX' % zn), os.path.join(idx, 'SADDT%03d.IDX' % zn))
        errs = sadr.check(os.path.join(idx, 'SADSR%03d.IDX' % zn), os.path.join(idx, 'SADDT%03d.IDX' % zn))
        ok(errs == 0, 'zone %d sad.check: 0 structural errors' % zn)
        ok(z.range.r['default_poi'] == p['SADDT'], 'SRT1 default POI %d == SADDT position %d' % (
            z.range.r['default_poi'], p['SADDT']))
        za, zs = read_ids(os.path.join(out, 'build', 'sad_ids_z%03d.tsv' % zn))
        st = {r['STID'] for _, r in z.street.matches(0) if 'STID' in r}
        ok(st == set(zs.values()) and all(ids_stid[k] == v for k, v in zs.items()),
           'SADSR STIDs == zone ids, national numbering (%d)' % len(st))
        seen_stid |= st
        ca = {r['MXKY'] for _, r in z.city.matches(0)}
        used |= ca | {r['ARCD'][0] for _, r in z.range.matches(0)}
        ok(ca <= set(fm) and ca == set(za.values()) and all(ids_arcd[k] == v for k, v in za.items()),
           'SADSR city ARCDs == zone localities, resolve in FMCDT (%d)' % len(ca))
        ok({r['ARCD'][0] for _, r in z.range.matches(0)} <= set(fm), 'SRT1 range ARCDs resolve in FMCDT')
        pts = [r for _, r in iter_records(z.dt['fields'], z.dtbuf, z.dt['data_off'])]
        ok(len(pts) == z.dt['count'], 'SADDT walk %d points == header count' % len(pts))
        nhn = sum(1 for r in pts if r['STAD'] != b'\xff' * 8)
        ok(nhn > 0, 'SADDT carries house-number ranges (%d points)' % nhn)
        lkstat('zone %d SADDT' % zn, [r.get('LKID') for r in pts])
        del pts
        sr, dt = rd('ITSSR%03d.IDX' % zn), rd('ITSDT%03d.IDX' % zn)
        recs, _ = mw.parse_its(sr, dt)
        used |= {r[2] for r in recs}
        s2, d2 = mw.build_its(recs, zn, dctr.FrameFile(sr).d.word(80))
        ok(s2 == sr and d2 == dt, 'ITS rebuild identically (%d intersections)' % len(recs))
        ok(dctr.FrameFile(sr).d.word(80) == p['ITSDT'], 'ITSSR PINR == ITSDT position %d' % p['ITSDT'])
        ok(all(r[0] in st and r[1] in st and r[2] in fm for r in recs), 'ITS STIDs in zone SAD, ARCDs in FMCDT')
        m = mw.parse_arcsr(rd('ARCSR%03d.IDX' % zn))
        used |= {a_ for _, L in m for a_, _ in L}
        ok(mw.build_arcsr(m, zn) == rd('ARCSR%03d.IDX' % zn), 'ARCSR rebuilds identically (%d meshes)' % len(m))
        ok(all(a_ in fm for _, L in m for a_, _ in L), 'ARCSR ARCDs resolve in FMCDT')
        ok(all(mw.mesh_number(*p6_decode(r), vmin['ZNARCSRC.IDX']) == s for s, L in m for _, r in L),
           'ARCSR points inside their mesh')
        if 'FWYDT' in p:
            sr, dt = rd('FWYSR%03d.IDX' % zn), rd('FWYDT%03d.IDX' % zn)
            fwys, _ = mw.parse_fwy(sr, dt)
            s2, d2 = mw.build_fwy(fwys, zn, dctr.FrameFile(sr).d.word(80))
            ok(s2 == sr and d2 == dt, 'FWY rebuild identically (%d freeways)' % len(fwys))
            ok(dctr.FrameFile(sr).d.word(80) == p['FWYDT'], 'FWYSR PINR == FWYDT position %d' % p['FWYDT'])
            its = [i[2] for _, g in fwys for _, _, L in g for i in L]
            used |= {i['ARCD'] for i in its}
            ok(all(i['ARCD'] in fm for i in its), 'FWY ramp ARCDs resolve in FMCDT (%d)' % len(its))
            lkstat('zone %d FWYDT' % zn, [i.get('LKID') for i in its])
        stt, er = poi.verify(zn, poig=p['POIDT'])
        ok(not er, 'poi.verify zone %d: no errors %s' % (zn, dict(er) or ''))
        psr = read_frame(rd('POISR%03d.IDX' % zn))['recs']
        ser = {r['poi_serial'] for r in psr}
        ok(ser <= {0, p['POIDT']} and p['POIDT'] in ser, 'POISR default POI serial == POIDT position %d' % p['POIDT'])
        pd = list(poi.PoiData(zn))
        used |= {q['ARCD'] for q in pd}
        ok(all(q['ARCD'] in fm for q in pd), 'POIDT ARCDs resolve in FMCDT (%d POIs)' % len(pd))
        ok(stt['mesh refs'] == len(pd), 'ARSSR001 holds every zone %d POI (%d refs)' % (zn, stt['mesh refs']))
        lkstat('zone %d POIDT' % zn, [q.get('LKID') for q in pd])
        th = poi.Trie(rd('POISR%03d.IDX' % zn), psr[1])
        pc = {r['MXKY'] for r in th.records(th.node(0))}
        used |= pc
        ok(pc <= set(fm), 'POISR city ARCDs resolve in FMCDT')
    _, _, nbad = mw.fmcdt_check(rd('FMCDT001.IDX'), used)
    ok(nbad == 0, 'every ARCD in every checked file (%d distinct) = 0x1e000000 + an FMCDT record start' % len(used))
    ok(seen_stid <= set(ids_stid.values()), 'all zones STIDs from one national space (%d used)' % len(seen_stid))
    print('== ARSSR001 (national)')
    mi = poi.MeshIndex(rd('ARSSR001.IDX'))
    gs = Counter(rr['POIG'] for mm in mi.meshes for _, rr in mi.pois(mm))
    ok(set(gs) == {pos[z]['POIDT'] for z in AU_ZONES}, 'ARSSR POIG == each zone\'s POIDT position: %s' % dict(gs))
    g = list(poi.genre_tree(rd('ARGSR001.IDX')))
    dep = Counter(d for d, _, _ in g)
    ok(dep[0] == 8 and dep[1] == 36, 'ARGSR001 genre menu 8 + 36')
    print('== LKID totals: %s' % dict(sorted(lk_tot.items())))
    print('== size')
    tot = os.path.getsize(os.path.join(out, 'INDEXDAT.KWI'))
    per = Counter()
    for fn in sorted(os.listdir(idx)):
        s = os.path.getsize(os.path.join(idx, fn)); tot += s
        per[fn[-7:-4] if fn[-7:-4].isdigit() and fn[:5] not in ('ARSSR', 'FMCDT', 'ARGSR') else 'shared'] += s
    print('  per zone: %s' % dict(sorted(per.items())))
    print('  total %d B (%.1f MB; disc IDX+INDEXDAT 2,289,482,062 B)' % (tot, tot / 1e6))
    print('VALIDATE', 'PASS' if not fails else 'FAIL (%d): %s' % (len(fails), fails))
    return len(fails)


# ---------------------------------------------------------------- driver
def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('cmd', choices=['all', 'ids', 'ids-merge', 'zone', 'finish', 'validate'])
    ap.add_argument('out')
    ap.add_argument('--zone', type=int)
    ap.add_argument('--part', choices=['sad', 'minor', 'poi'])
    ap.add_argument('--zones', default=os.path.join(PRADO, 'idx_build', 'au', 'zones'))
    ap.add_argument('--geom', default=os.path.join(PRADO, 'idx_build', 'au', 'links', 'link_geom.npz'))
    ap.add_argument('--link-ids', default=os.path.join(PRADO, 'build', 'au', 'link_ids.tsv'))
    ap.add_argument('--disc', default=PRADO)
    ap.add_argument('--zone-table', default=None,
                    help='write INDEXDAT/ZONESEL/ZN* from this repo table (src/index/zone_table.json) instead of the disc')
    ap.add_argument('--keep-zones', default=None, help='with --zone-table: zones to keep, e.g. 1-7 (Australia only)')
    ap.add_argument('--slim', action='store_true')
    ap.add_argument('--drop-generated', action='store_true')
    ap.add_argument('--span', type=float, default=30.0)
    ap.add_argument('--no-links', action='store_true')
    ap.add_argument('--no-side', action='store_true')
    ap.add_argument('--poi-omit-lkid', action='store_true')
    ap.add_argument('--own-genre-menu', action='store_true')
    ap.add_argument('--lkid-split', choices=['postcode-parity'], default=None)
    ap.add_argument('--sad-lkid-absent', choices=['zero', 'empty'], default='zero')
    a = ap.parse_args()
    os.makedirs(os.path.join(a.out, 'IDX'), exist_ok=True)
    os.makedirs(os.path.join(a.out, 'build'), exist_ok=True)
    x, pos, vmin = template(a)
    if a.cmd == 'ids':
        step_ids(a)
    elif a.cmd == 'ids-merge':
        step_ids_merge(a)
    elif a.cmd == 'zone':
        {'sad': lambda: step_sad(a, a.zone, pos), 'minor': lambda: step_minor(a, a.zone, pos, vmin),
         'poi': lambda: step_poi(a, a.zone, pos, vmin)}[a.part]()
    elif a.cmd == 'finish':
        step_finish(a, x, pos, vmin)
    elif a.cmd == 'validate':
        # --zone N: the shared checks plus zone N only (the full run is long for big zones)
        vn = 'validate_z%03d.txt' % a.zone if a.zone else 'validate.txt'
        with open(os.path.join(a.out, 'build', vn), 'w') as f:
            o, sys.stdout = sys.stdout, B.Tee(sys.stdout, f)
            try:
                n = validate(a)
            finally:
                sys.stdout = o
        return 1 if n else 0
    elif a.cmd == 'all':
        argv = sys.argv[2:]
        me = [sys.executable, os.path.abspath(__file__)]
        steps = [['ids'] + argv + ['--zone', str(z)] for z in AU_ZONES] + [['ids-merge'] + argv]
        steps += [['zone'] + argv + ['--zone', str(z), '--part', p] for z in AU_ZONES
                  for p in ('sad', 'minor', 'poi')]
        steps += [['finish'] + argv, ['validate'] + argv]
        for s in steps:
            log('step:', ' '.join(s))
            r = subprocess.run(me + s)
            if r.returncode:
                return r.returncode
    return 0


if __name__ == '__main__':
    sys.exit(main())
