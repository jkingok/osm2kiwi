#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.13"
# dependencies = ["numpy==2.5.3", "protobuf==7.36.2"]
# ///
"""build_idx_wa.py - build the complete clean-room Western Australia DCTR index set
(INDEXDAT.KWI + IDX/*.IDX) from open data in one command, then validate it.

  python3 src/index/build_idx_wa.py OUT [--mandurah | --bbox W,S,E,N] [--slim] [--drop-generated]
          [--span 30] [--no-links] [--no-side] [--poi-omit-lkid] [--origin LAT,LON]
          [--own-genre-menu] [--factory-layout]
  python3 src/index/build_idx_wa.py --validate OUT

OUT is laid out like the disc root: OUT/INDEXDAT.KWI, OUT/IDX/*.IDX (18 files), plus
OUT/build/ (sad_ids.tsv, build_info.txt, validate.txt) which is NOT disc content.
Inputs (defaults under $KIWI_WORK): idx_build/opendata/*.csv, idx_build/links/*_linked.csv
+ link_geom.npz (link_snap.py), idx_build/minor/osm_cache.pkl (minor_osm.py extract), and
from the reference disc only the format templates INDEXDAT.KWI, ZONESEL/ZN*SRC.IDX and the
genre menu ARGSR001.IDX (copied unchanged by default; --own-genre-menu generates it from
src/index/genre_menu.csv with genre_write.py instead).
--factory-layout keeps the reference disc's full manifest instead of trimming it to WA:
INDEXDAT with all 8 volumes + all 34 POI-info records in disc order (so WA's POI-info
positions are the disc's SAD 1, ITS 10, FWY 19, POI 26, and every in-file reference uses
them), ZONESEL/ZN*SRC with all 9 zones unchanged (default zone DESL as on the disc), our WA
files as zone 001, and every other zone file the manifest names written as
dctr.empty_frame_file() of the disc file (headers/definitions only, 0 records).
See BUILD.md.
"""
import os, sys, pathlib  # noqa: E401  kiwi-tools path bootstrap: makes every src/<area>/ importable, sets KIWI_WORK
_REPO = next(p for p in pathlib.Path(__file__).resolve().parents if (p / "pyproject.toml").is_file())
sys.path[:0] = [str(d) for d in sorted((_REPO / "src").iterdir()) if d.is_dir() and str(d) not in sys.path]
os.environ.setdefault("KIWI_WORK", str(_REPO.parent))  # work folder: inputs and outputs live outside the repo
import argparse, csv, os, pickle, shutil, struct, sys, time
from argparse import Namespace
from collections import Counter

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, '..', 'opendata'))
import dctr                                   # noqa: E402
import zones                                  # noqa: E402

PRADO = os.path.abspath(os.path.join(HERE, '..', '..'))
MANDURAH = '115.68,-32.56,115.82,-32.40'
ZONE = 1
POI_KINDS = ('SADDT', 'ITSDT', 'FWYDT', 'POIDT')
FACTORY_POS = {'SADDT': 1, 'ITSDT': 10, 'FWYDT': 19, 'POIDT': 26}   # disc POI-info positions


def log(*a):
    print('[%6.0fs]' % (time.time() - T0), *a, flush=True)


T0 = time.time()


def in_bbox(bbox, lat, lon):
    return not bbox or (bbox[0] <= lon <= bbox[2] and bbox[1] <= lat <= bbox[3])


# ---------------------------------------------------------------- INDEXDAT
def zone_positions(x, zone=ZONE):
    """{kind: 1-based POI-info index} of the zone's POI-info records in INDEXDAT x."""
    return {p.filename[4:9]: i + 1 for i, p in enumerate(x.pois)
            if p.filename[-7:-4].isdigit() and int(p.filename[-7:-4]) == zone}


def indexdat_template(disc, origin=None, factory=False):
    """INDEXDAT from the reference manifest: 8 volumes + the zone's 4 POI-info records
    (factory=True: all 34, disc order).
    -> (IndexDat, {kind: 1-based POI-info index}, {volume file: (lat, lon) PID min})"""
    x = dctr.IndexDat.parse(open(os.path.join(disc, 'INDEXDAT.KWI'), 'rb').read())
    if not factory:
        x.keep_zone(ZONE)
    if origin:          # mesh-search volumes (FMNC = ZNARCSRC, FMES = ARSSR001) get a new origin
        for v in x.volumes:
            if v.func in (b'FMNC', b'FMES'):
                v.min = dctr.pid_encode(*origin)
    pos = zone_positions(x)
    assert sorted(pos) == sorted(POI_KINDS) and len(x.pois) == (34 if factory else 4), pos
    assert not factory or pos == FACTORY_POS, pos
    vmin = {v.filename.split('\\')[-1]: tuple(v.bbox()[:2]) for v in x.volumes}
    return x, pos, vmin


def finalize_indexdat(x, out):
    """management-frame sizes (SWS) of every target from the files actually written."""
    def mg(name):
        with open(os.path.join(out, name.replace('\\', '/')), 'rb') as f:
            return dctr.FrameFile(f.read(65536)).mgmt_size // 2
    for r in x.volumes + x.pois:
        r.frame_size = mg(r.filename)
    for t in x.ext:
        for r in t.recs:
            if r['name'].upper().startswith('IDX\\'):
                r['size'], r['off'] = mg(r['name']), 0
    b = x.build()
    dctr.IndexDat.parse(b)
    open(os.path.join(out, 'INDEXDAT.KWI'), 'wb').write(b)
    return len(b)


# ---------------------------------------------------------------- themes
def build_zones(idx, disc, factory=False):
    for n in ['ZONESEL'] + zones.ZN:
        z = zones.ZoneFile(open(os.path.join(disc, 'IDX', n + '.IDX'), 'rb').read())
        if not factory:
            z.keep({ZONE})
        open(os.path.join(idx, n + '.IDX'), 'wb').write(z.build())


def manifest_files(x, idx):
    """IDX file names (no 'IDX\\') named by INDEXDAT x and by the ZN*SRC lists in idx."""
    names = [r.filename for r in x.volumes + x.pois] + [
        r['name'] for t in x.ext for r in t.recs if r['name'].upper().startswith('IDX\\')]
    for n in zones.ZN:
        names += [r['NXFM'].rstrip(b'\0').decode() for r in
                  zones.ZoneFile(open(os.path.join(idx, n + '.IDX'), 'rb').read()).zones]
    return sorted({n[4:] for n in names})


def build_empty_zones(disc, idx, x):
    """factory layout: every manifest file we did not write = empty frame file of the disc's."""
    out = []
    for fn in manifest_files(x, idx):
        if not os.path.exists(os.path.join(idx, fn)):
            b = dctr.empty_frame_file(open(os.path.join(disc, 'IDX', fn), 'rb').read())
            open(os.path.join(idx, fn), 'wb').write(b)
            out.append((fn, len(b)))
    log('empty zone files: %d (%d B): %s' % (len(out), sum(n for _, n in out),
                                            ' '.join('%s=%d' % o for o in out)))


def build_sad(a, idx, work, pos):
    import sad_write
    linked = not a.no_links
    ns = Namespace(cmd='build', out=idx, zone=ZONE, bbox=a.bbox, span=a.span, lkid_null='0',
                   state='WESTERN AUSTRALIA', side=linked and not a.no_side, pinr=pos['SADDT'],
                   csv=os.path.join(a.links if linked else a.opendata,
                                    'addresses_linked.csv' if linked else 'addresses.csv'),
                   streets=os.path.join(a.links if linked else a.opendata,
                                        'streets_linked.csv' if linked else 'streets.csv'),
                   localities=os.path.join(a.opendata, 'localities.csv'),
                   lkid_split=getattr(a, 'lkid_split', None),
                   sad_lkid_absent=getattr(a, 'sad_lkid_absent', 'zero'))
    sad_write.build(ns)
    if getattr(ns, 'lkid_stats', None):
        st = ns.lkid_stats
        log('lkid-split SADDT: %d points, %d with a real link id, %d LKID dropped (odd postcode, '
            'written as %s), %d unlinked' % (st['points'], st['kept'], st['dropped'],
                                             'zero-length LKID' if ns.sad_lkid_absent == 'empty' else 'LKID 0',
                                             st['points'] - st['kept'] - st['dropped']))
        a.split_stats = dict(sad=st)
    os.replace(os.path.join(idx, 'sad_ids.tsv'), os.path.join(work, 'sad_ids.tsv'))
    # ZNSADSRC is (re)written by build_zones, from the same template as the other ZN* files


def link_snapper(a):
    """-> f(lat, lon, name) -> link id or None, on link_snap.py's geometry cache."""
    import numpy as np
    import link_snap
    from detnum import e7
    G = dict(np.load(os.path.join(a.links, 'link_geom.npz'), allow_pickle=True))
    good, _ = link_snap.verify(G, a.link_ids, lambda m: log('link ids:', m))
    if not good:
        raise SystemExit('link_ids.tsv does not match link_geom.npz segments: re-run link_snap.py')
    P = link_snap.build_pieces(G)
    ix = {s: i for i, s in enumerate(G['names'].tolist())}

    def snap(pts):
        if not pts:
            return []
        la = np.array([e7(p[0]) for p in pts], np.int64); lo = np.array([e7(p[1]) for p in pts], np.int64)
        qn = np.array([ix.get(link_snap.norm_name(p[2]), -1) for p in pts], np.int64)
        rl, rd, rm, rs = link_snap.snap(P, la, lo, qn, 250000, 100000)       # radii in mm
        return [int(link_snap.LINK_ID[l]) if l >= 0 and link_snap.LINK_ID[l] > 0 else None for l in rl.tolist()]
    return snap


def build_minor(a, idx, work, pos, origin, bbox):
    import minor_osm as mo
    import minor_write as mw
    from dctr_sad import p6_decode
    if not os.path.exists(a.osm_cache):
        log('OSM cache missing, extracting', a.pbf)
        mo.extract(a.pbf, a.osm_cache)
    cache = pickle.load(open(a.osm_cache, 'rb'))
    arcd, stid = mo.read_ids(os.path.join(work, 'sad_ids.tsv'))
    locc, sp = mo.load_gnaf(a.opendata, arcd)
    sp = [p for p in sp if in_bbox(bbox, p[0], p[1])]
    wr = lambda n, b: open(os.path.join(idx, n), 'wb').write(b)
    wr('FMCDT001.IDX', mw.build_fmcdt(mo.model_fmcdt(arcd)))
    m = mo.model_arcsr(arcd, locc, sp, origin)
    log('ARCSR: %d meshes, %d entries' % (len(m), sum(len(L) for _, L in m)))
    wr('ARCSR%03d.IDX' % ZONE, mw.build_arcsr(m, ZONE))
    recs = [r for r in mo.model_its(cache, arcd, stid, sp) if in_bbox(bbox, *p6_decode(r[3]))]
    sr, dt = mw.build_its(recs, ZONE, pos['ITSDT'])
    wr('ITSSR%03d.IDX' % ZONE, sr); wr('ITSDT%03d.IDX' % ZONE, dt)
    fwys = []
    for key, groups in mo.model_fwy(cache, arcd, stid, locc, 0):
        gs = [(k, g, [it for it in its if in_bbox(bbox, *p6_decode(it[1]))]) for k, g, its in groups]
        gs = [g for g in gs if g[2]]
        if gs:
            fwys.append((key, gs))
    items = [(key, it) for key, gs in fwys for _, _, its in gs for it in its]
    n_l = 0
    if not a.no_links and items:
        snap = link_snapper(a)
        ids = snap([p6_decode(it[1]) + (key,) for key, it in items])
        for (key, it), lk in zip(items, ids):
            if lk is not None:
                it[2]['LKID'] = lk.to_bytes(4, 'big'); n_l += 1
    log('FWY: %d freeways, %d ramps, %d with a link id' % (len(fwys), len(items), n_l))
    sr, dt = mw.build_fwy(fwys, ZONE, pos['FWYDT'])
    wr('FWYSR%03d.IDX' % ZONE, sr); wr('FWYDT%03d.IDX' % ZONE, dt)


def build_poi(a, idx, work, pos, origin):
    import poi_write as pw
    linked = not a.no_links
    pw.set_origin(*origin)
    ns = Namespace(csv=os.path.join(a.links, 'pois_linked.csv') if linked else
                   os.path.join(a.opendata, 'pois.csv'),
                   localities=os.path.join(a.opendata, 'localities.csv'), bbox=a.bbox,
                   drop_generated=a.drop_generated, ids=os.path.join(work, 'sad_ids.tsv'),
                   lkid_split=getattr(a, 'lkid_split', None))
    pois = pw.load_pois(ns)
    if ns.lkid_split:
        om = sum(1 for p in pois if p.get('lkid_omit'))
        fc = pw.map_cat(pw.load_catmap(), 'amenity', 'fuel', 'fuel')
        fuel = [p for p in pois if p['ctgy'] == fc]
        log('lkid-split POIDT: %d supermarkets without LKID; fuel %d (%d with a real link id); '
            'other POIs unchanged' % (om, len(fuel), sum(p.get('lkid') is not None for p in fuel)))
        getattr(a, 'split_stats', {}).update(poi_omitted=om)
    dt, woff = pw.build_poidt(pois, ZONE, lkid_zero=not a.poi_omit_lkid)
    sr, st = pw.build_poisr(pois, woff, ZONE, a.slim, pos['POIDT'])
    ar, nm = pw.build_arssr(pois, woff, ZONE, pos['POIDT'])
    for n, b in (('POIDT%03d.IDX' % ZONE, dt), ('POISR%03d.IDX' % ZONE, sr), ('ARSSR001.IDX', ar)):
        open(os.path.join(idx, n), 'wb').write(b)
    log('POI: %d POIs, %d linked, %d cities, %d meshes' % (
        len(pois), sum(p.get('lkid') is not None for p in pois), st['cities'], nm))


def build(a):
    bbox = [float(x) for x in a.bbox.split(',')] if a.bbox else None
    out = a.out
    idx, work = os.path.join(out, 'IDX'), os.path.join(out, 'build')
    os.makedirs(idx, exist_ok=True); os.makedirs(work, exist_ok=True)
    origin = tuple(float(x) for x in a.origin.split(',')) if a.origin else None
    factory = getattr(a, 'factory_layout', False)
    x, pos, vmin = indexdat_template(a.disc, origin, factory)
    log('INDEXDAT POI-info positions:', pos, '| mesh origins ARCSR %s ARSSR %s' % (
        vmin['ZNARCSRC.IDX'], vmin['ARSSR001.IDX']))
    build_sad(a, idx, work, pos)
    log('SAD done')
    build_zones(idx, a.disc, factory)
    if getattr(a, 'own_genre_menu', False):
        import genre_write
        with open(os.path.join(idx, 'ARGSR001.IDX'), 'wb') as f:
            f.write(genre_write.build(genre_write.load_csv()))
        log('zones + ARGSR001 (own genre menu from genre_menu.csv) done')
    else:
        shutil.copyfile(os.path.join(a.disc, 'IDX', 'ARGSR001.IDX'), os.path.join(idx, 'ARGSR001.IDX'))
        log('zones + ARGSR001 (reference disc copy) done')
    build_minor(a, idx, work, pos, vmin['ZNARCSRC.IDX'], bbox)
    log('minor done')
    build_poi(a, idx, work, pos, vmin['ARSSR001.IDX'])
    log('POI done')
    if factory:
        build_empty_zones(a.disc, idx, x)
    n = finalize_indexdat(x, out)
    with open(os.path.join(work, 'build_info.txt'), 'w') as f:
        f.write('build_idx_wa.py %s\n' % ' '.join(sys.argv[1:]))
        f.write('POI-info positions %s\nINDEXDAT %d B\n' % (pos, n))
        if getattr(a, 'split_stats', None):
            f.write('lkid-split %s: %s\n' % (a.lkid_split, a.split_stats))
        for fn in sorted(os.listdir(idx)):
            f.write('%-14s %12d\n' % (fn, os.path.getsize(os.path.join(idx, fn))))
    log('build done: %s' % out)


# ---------------------------------------------------------------- validation
def validate(out, links=None, disc=PRADO):
    """Re-parse every output file with the readers and cross-check all references.
    Returns the number of failed checks."""
    import numpy as np
    import minor_write as mw
    import sad as sadr
    import poi
    from dctr_sad import p6_decode, iter_records
    from dctr_poi import read_frame
    fails = []
    idx = os.path.join(out, 'IDX')

    def ok(cond, what):
        print('  %-4s %s' % ('ok' if cond else 'FAIL', what))
        if not cond:
            fails.append(what)
    rd = lambda n: open(os.path.join(idx, n), 'rb').read()
    print('== INDEXDAT')
    x = dctr.IndexDat.parse(open(os.path.join(out, 'INDEXDAT.KWI'), 'rb').read())
    ok(x.build() == open(os.path.join(out, 'INDEXDAT.KWI'), 'rb').read(), 'INDEXDAT re-parses and rebuilds identically')
    refs = [r.filename for r in x.volumes + x.pois] + [r['name'] for t in x.ext for r in t.recs
                                                        if r['name'].upper().startswith('IDX\\')]
    for fn in refs:
        p = os.path.join(out, fn.replace('\\', '/'))
        ok(os.path.exists(p), 'INDEXDAT -> %s exists' % fn)
    for r in x.volumes + x.pois:
        ok(r.frame_size * 2 == dctr.FrameFile(rd(r.filename[4:])[:65536]).mgmt_size,
           '%s management-frame size %d B matches' % (r.filename, r.frame_size * 2))
    factory = len(x.pois) > 4
    pos = zone_positions(x)
    ok(sorted(pos) == sorted(POI_KINDS), 'zone %d POI-info records = SADDT, ITSDT, FWYDT, POIDT: %s' % (ZONE, pos))
    if factory:
        print('== factory layout')
        fx = dctr.IndexDat.parse(open(os.path.join(disc, 'INDEXDAT.KWI'), 'rb').read())
        ok([r.filename for r in x.volumes] == [r.filename for r in fx.volumes]
           and [r.filename for r in x.pois] == [r.filename for r in fx.pois],
           'INDEXDAT %d volumes + %d POI-info records == disc, in disc order' % (len(x.volumes), len(x.pois)))
        ok(pos == FACTORY_POS, 'zone 001 POI-info positions == disc SAD 1, ITS 10, FWY 19, POI 26: %s' % pos)
        same = lambda r, f: (r.decl, r.func, r.addr_decl, r.kb, r.title.build(), r.tail) == (
            f.decl, f.func, f.addr_decl, f.kb, f.title.build(), f.tail)
        ok(all(same(r, f) for r, f in zip(x.volumes + x.pois, fx.volumes + fx.pois)),
           'record types/functions/titles == disc')
        ok(all((r.min, r.max) == (f.min, f.max) for r, f in zip(x.pois, fx.pois)), 'POI-info bboxes == disc')
        vb = [r.filename[4:] for r, f in zip(x.volumes, fx.volumes) if (r.min, r.max) != (f.min, f.max)]
        ok(set(vb) <= {'ZNARCSRC.IDX', 'ARSSR001.IDX'}, 'volume bboxes == disc (origin changed: %s)' % (vb or 'none'))
        fr = [(r.filename[4:], f.frame_size * 2, r.frame_size * 2)
              for r, f in zip(x.volumes + x.pois, fx.volumes + fx.pois) if r.frame_size != f.frame_size]
        print('  frame sizes changed vs disc: %s' % (fr or 'none'))
    vmin = {v.filename.split('\\')[-1]: tuple(round(c, 4) for c in v.bbox()[:2]) for v in x.volumes}
    print('  mesh origins: ZNARCSRC %s, ARSSR001 %s' % (vmin['ZNARCSRC.IDX'], vmin['ARSSR001.IDX']))
    print('== zones')
    zfiles = set()
    for n in ['ZONESEL'] + zones.ZN:
        z = zones.ZoneFile(rd(n + '.IDX'))
        if factory:
            fz = zones.ZoneFile(open(os.path.join(disc, 'IDX', n + '.IDX'), 'rb').read())
            ok([r['SZCD'] for r in z.zones] == [r['SZCD'] for r in fz.zones] and z.zones[0]['SZCD'] == ZONE,
               '%s lists disc zones %s' % (n, [r['SZCD'] for r in z.zones]))
            ok(rd(n + '.IDX') == open(os.path.join(disc, 'IDX', n + '.IDX'), 'rb').read(), '%s == disc file' % n)
        else:
            ok([r['SZCD'] for r in z.zones] == [ZONE], '%s lists only zone %d' % (n, ZONE))
        if n == 'ZONESEL':
            if factory:
                ok(z.parent.get('DESL') == fz.parent.get('DESL') and z.zones[0]['VDID'] == 0x0bb9,
                   'ZONESEL default zone DESL=%s as disc; zone 1 = WA (0x0bb9)' % z.parent.get('DESL'))
            else:
                ok(z.parent.get('DESL') == ZONE and z.zones[0]['VDID'] == 0x0bb9, 'ZONESEL default zone 1 = WA (0x0bb9)')
        else:
            for r in z.zones:
                f = r['NXFM'].rstrip(b'\0').decode()
                zfiles.add(f[4:])
                ok(os.path.exists(os.path.join(idx, f[4:])), '%s -> %s exists' % (n, f))
    referenced = {f[4:] for f in refs} | zfiles
    extra = sorted(set(os.listdir(idx)) - referenced)
    ok(not extra, 'every IDX file is referenced by INDEXDAT or a ZN* list (unreferenced: %s)' % extra)
    bad = [(fn, f.name) for fn in sorted(os.listdir(idx))
           for d in dctr.FrameFile(rd(fn)[:65536]).details for f in d.fnmes.values() if f.name[4:] != fn]
    ok(not bad, 'every top-level FNME address names its own file %s' % (bad or ''))
    if factory:
        print('== empty zone files')
        own = {'ARGSR001.IDX', 'ARSSR001.IDX', 'FMCDT001.IDX'} | {n + '.IDX' for n in ['ZONESEL'] + zones.ZN}
        emp = sorted(f for f in os.listdir(idx) if f not in own and not f[-7:-4] == '%03d' % ZONE)
        bad = []
        for fn in emp:
            b = rd(fn); fb = open(os.path.join(disc, 'IDX', fn), 'rb').read()
            ff, gf = dctr.FrameFile(b), dctr.FrameFile(fb[:65536])
            for a_ in (16, 60):
                if a_ in ff.d.fnmes:
                    dctr.Dctf.parse(b, ff.frame(a_)[0])
            cnt = [ff.d.word(32)] if ff.d.kind == 'DP' else [ff.d.word(44), ff.d.word(76)]
            frames = sorted(ff.d.fnmes)
            e = []
            if any(cnt): e.append('records %s' % cnt)
            if b == fb or len(b) > 4096: e.append('size %d' % len(b))
            if ff.d.kind == 'DP' and ff.frame(24)[1]: e.append('data frame not empty')
            if ff.d.kind == 'SR' and (ff.d.word(80) != gf.d.word(80) or not set(frames) <= {16, 24, 60, 68}
                                      or (68 in frames and ff.frame(68)[1])):
                e.append('SR frames/PINR')
            if ff.sig != gf.sig or ff.d.kind != gf.d.kind: e.append('signature')
            if e: bad.append((fn, e))
        ok(not bad and len(emp) == 68, '%d non-WA zone files parse, 0 records, definitions only (%d B total) %s' % (
            len(emp), sum(os.path.getsize(os.path.join(idx, f)) for f in emp), bad or ''))
        print('  sizes: %s' % ' '.join(sorted({'%s*=%d' % (f[:5], os.path.getsize(os.path.join(idx, f)))
                                               for f in emp})))
    # ID spaces
    ids = os.path.join(out, 'build', 'sad_ids.tsv')
    ids_arcd, ids_stid = {}, {}
    for line in open(ids):
        k, v, n = line.rstrip('\n').split('\t')
        (ids_arcd.__setitem__(int(v, 16), n) if k == 'ARCD' else ids_stid.__setitem__(int(v), n))
    maxlink = None
    if links and os.path.exists(os.path.join(links, 'link_geom.npz')):
        maxlink = len(np.load(os.path.join(links, 'link_geom.npz'), allow_pickle=True)['pt_off']) - 1

    def lkstat(what, vals):
        vals = [int.from_bytes(v, 'big') if isinstance(v, (bytes, bytearray)) else v for v in vals]
        nz = [v for v in vals if v]
        print('  %s LKID: %d records, %d real link ids, %d zero, %d absent' % (
            what, len(vals), len(nz), sum(v == 0 for v in vals), sum(v is None for v in vals)))
        if maxlink:
            ok(all(1 <= v <= maxlink for v in nz), '%s link ids within 1..%d' % (what, maxlink))
    print('== FMCDT001')
    fm = dict(mw.parse_fmcdt(rd('FMCDT001.IDX')))
    ok(mw.build_fmcdt(sorted(fm.items())) == rd('FMCDT001.IDX'), 'FMCDT001 rebuilds identically')
    ok(set(fm) == set(ids_arcd), 'FMCDT ARCDs == sad_ids.tsv ARCDs (%d)' % len(fm))
    ok(all(fm[k] == '%s, WESTERN AUSTRALIA' % n for k, n in ids_arcd.items() if k in fm), 'FMCDT names match sad_ids')
    n_e, bad_e, _ = mw.fmcdt_check(rd('FMCDT001.IDX'))
    ok(bad_e == 0, 'FMCDT ARCD & 0xffffff == NXST (record offset) for %d/%d entries' % (n_e - bad_e, n_e))
    used = set(ids_arcd)
    print('== SAD')
    errs = sadr.check(os.path.join(idx, 'SADSR001.IDX'), os.path.join(idx, 'SADDT001.IDX'))
    ok(errs == 0, 'sad.check: 0 structural errors')
    z = sadr.SADFile(os.path.join(idx, 'SADSR001.IDX'), os.path.join(idx, 'SADDT001.IDX'))
    ok(z.range.r['default_poi'] == pos['SADDT'], 'SRT1 default POI %d == INDEXDAT SADDT position %d' % (
        z.range.r['default_poi'], pos['SADDT']))
    st = {r['STID'] for _, r in z.street.matches(0) if 'STID' in r}
    ok(st == set(ids_stid), 'SADSR STIDs == sad_ids.tsv STIDs (%d)' % len(st))
    ca = {r['MXKY'] for _, r in z.city.matches(0)}
    ok(ca <= set(fm), 'SADSR city ARCDs resolve in FMCDT (%d)' % len(ca))
    ra = {r['ARCD'][0] for _, r in z.range.matches(0)}
    ok(ra <= set(fm), 'SRT1 range ARCDs resolve in FMCDT (%d)' % len(ra))
    pts = [r for _, r in iter_records(z.dt['fields'], z.dtbuf, z.dt['data_off'])]
    ok(len(pts) == z.dt['count'], 'SADDT walk %d points == header count %d' % (len(pts), z.dt['count']))
    lkstat('SADDT', [r.get('LKID') for r in pts])
    fg = Counter(r['FGSA'] & 0x0f for r in pts)
    print('  SADDT FGSA side/parity bits: %s' % {hex(k): v for k, v in sorted(fg.items())})
    print('== ITS')
    sr, dt = rd('ITSSR001.IDX'), rd('ITSDT001.IDX')
    recs, leaves = mw.parse_its(sr, dt)
    s2, d2 = mw.build_its(recs, ZONE, dctr.FrameFile(sr).d.word(80))
    ok(s2 == sr and d2 == dt, 'ITSSR/ITSDT rebuild identically (%d records)' % len(recs))
    ok(dctr.FrameFile(sr).d.word(80) == pos['ITSDT'], 'ITSSR PINR word @80 == ITSDT position %d' % pos['ITSDT'])
    ok(all(r[0] < r[1] and r[0] in ids_stid and r[1] in ids_stid for r in recs), 'ITS STID<SIDC, both in sad_ids')
    ok(all(r[2] in fm for r in recs), 'ITS ARCDs resolve in FMCDT')
    print('== ARCSR')
    m = mw.parse_arcsr(rd('ARCSR001.IDX'))
    ok(mw.build_arcsr(m, ZONE) == rd('ARCSR001.IDX'), 'ARCSR001 rebuilds identically')
    ok(all(a_ in fm for _, L in m for a_, _ in L), 'ARCSR ARCDs resolve in FMCDT')
    org = vmin['ZNARCSRC.IDX']
    ok(all(mw.mesh_number(*p6_decode(r), org) == s for s, L in m for _, r in L),
       'ARCSR points inside their mesh (origin %s from INDEXDAT)' % (org,))
    print('== FWY')
    sr, dt = rd('FWYSR001.IDX'), rd('FWYDT001.IDX')
    fwys, mrecs = mw.parse_fwy(sr, dt)
    s2, d2 = mw.build_fwy(fwys, ZONE, dctr.FrameFile(sr).d.word(80))
    ok(s2 == sr and d2 == dt, 'FWYSR/FWYDT rebuild identically (%d freeways)' % len(fwys))
    ok(dctr.FrameFile(sr).d.word(80) == pos['FWYDT'], 'FWYSR PINR word @80 == FWYDT position %d' % pos['FWYDT'])
    its = [i[2] for _, g in fwys for _, _, L in g for i in L]
    ok(all(i['ARCD'] in fm for i in its), 'FWY ramp ARCDs resolve in FMCDT (%d)' % len(its))
    lkstat('FWYDT', [i.get('LKID') for i in its])
    print('== POI')
    poi.IDX = idx
    poi.MESH_LAT0, poi.MESH_LON0 = vmin['ARSSR001.IDX']
    stt, er = poi.verify(ZONE, poig=pos['POIDT'])
    print('  verify stats', dict(stt))
    ok(not er, 'poi.verify: no errors %s' % (dict(er) or ''))
    psr = read_frame(rd('POISR001.IDX'))['recs']
    ser = [r['poi_serial'] for r in psr]
    ok(pos['POIDT'] in ser and set(ser) <= {0, pos['POIDT']},
       'POISR default POI serials == POIDT position %d (%s)' % (pos['POIDT'], ser))
    pd = list(poi.PoiData(ZONE))
    ok(all(p['ARCD'] in fm for p in pd), 'POIDT ARCDs resolve in FMCDT (%d POIs)' % len(pd))
    lkstat('POIDT', [p.get('LKID') for p in pd])
    mi = poi.MeshIndex(rd('ARSSR001.IDX'))
    gs = Counter(rr['POIG'] for mm in mi.meshes for _, rr in mi.pois(mm))
    ok(set(gs) == {pos['POIDT']}, 'ARSSR POIG all == POIDT position %d (%s)' % (pos['POIDT'], dict(gs)))
    print('  ARSSR mesh levels: %s' % dict(Counter(mm['SMEL'] for mm in mi.meshes)))
    th = poi.Trie(rd('POISR001.IDX'), psr[1])
    ca = {r['MXKY'] for r in th.records(th.node(0))}
    ok(ca <= set(fm), 'POISR city ARCDs resolve in FMCDT (%d)' % len(ca))
    used |= ca | {p['ARCD'] for p in pd} | {r[2] for r in recs} | {a_ for _, L in m for a_, _ in L} | {
        i['ARCD'] for i in its}
    _, _, nbad = mw.fmcdt_check(rd('FMCDT001.IDX'), used)
    ok(nbad == 0, 'every ARCD in every file (%d distinct) = 0x1e000000 + an FMCDT record start' % len(used))
    g = list(poi.genre_tree(rd('ARGSR001.IDX')))
    dep = Counter(d for d, _, _ in g)
    ok(dep[0] == 8 and dep[1] == 36, 'ARGSR001 genre menu parses: %d top genres + %d leaves (disc: 8 + 36 = 44)' % (
        dep[0], dep[1]))
    import genre_write
    if os.path.exists(genre_write.CSV):   # local transcription of the factory menu; not distributed
        want = [(d, o['CTGY'], o['CTG2'], o['KBTP'], o.get('VOID')) for d, o in genre_write.load_csv()]
        ok([(d, o['CTGY'], o['CTG2'], o['KBTP'], o.get('VOID')) for d, o, _ in g] == want,
           'ARGSR001 genre codes/KBTP/icons == genre_menu.csv (%s menu)' % (
               'reference' if g[0][2][1] == 'Restaurant' else 'own'))
    else:
        print('  skip ARGSR001 vs genre_menu.csv (no local genre_menu.csv)')
    print('== size')
    tot = os.path.getsize(os.path.join(out, 'INDEXDAT.KWI')) + sum(
        os.path.getsize(os.path.join(idx, f)) for f in os.listdir(idx))
    for fn in sorted(os.listdir(idx)):
        print('  %-14s %12d' % (fn, os.path.getsize(os.path.join(idx, fn))))
    print('  total %d B (%.1f MB; disc IDX+INDEXDAT 2,289,482,062 B)' % (tot, tot / 1e6))
    print('VALIDATE', 'PASS' if not fails else 'FAIL (%d): %s' % (len(fails), fails))
    return len(fails)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('out')
    ap.add_argument('--validate', action='store_true', help='only validate an existing OUT')
    ap.add_argument('--bbox', help='W,S,E,N test subset (INDEXDAT bboxes/origins stay WA)')
    ap.add_argument('--mandurah', action='store_true', help='--bbox ' + MANDURAH)
    ap.add_argument('--slim', action='store_true', help='POI: index full names only (no word rotations)')
    ap.add_argument('--drop-generated', action='store_true', help='POI: skip generated names (PARKING, ...)')
    ap.add_argument('--span', type=float, default=30.0, help='SAD: merge house numbers within SPAN m')
    ap.add_argument('--no-links', action='store_true', help='ignore link_snap outputs: all LKIDs 0')
    ap.add_argument('--no-side', action='store_true', help='SAD: odd=A/even=B instead of the snap side')
    ap.add_argument('--poi-omit-lkid', action='store_true', help='POI: omit LKID when unlinked (default 0)')
    ap.add_argument('--origin', help='LAT,LON new FMNC/FMES volume origin (mesh numbering); default: disc')
    ap.add_argument('--disc', default=PRADO, help='reference disc root (INDEXDAT.KWI, IDX/)')
    ap.add_argument('--opendata', default=os.path.join(PRADO, 'idx_build', 'opendata'))
    ap.add_argument('--links', default=os.path.join(PRADO, 'idx_build', 'links'))
    ap.add_argument('--link-ids', default=os.path.join(PRADO, 'build', 'link_ids.tsv'), help='shared link-ID table (osm_link_ids.py); link_id taken by (way_id, seg)')
    ap.add_argument('--osm-cache', default=os.path.join(PRADO, 'idx_build', 'minor', 'osm_cache.pkl'))
    ap.add_argument('--pbf', default=os.path.join(PRADO, 'western-australia-261124.osm.pbf'))
    ap.add_argument('--own-genre-menu', action='store_true',
                    help='ARGSR001: generate the genre menu from src/index/genre_menu.csv (own English names) '
                         'instead of copying the reference disc file (default)')
    ap.add_argument('--factory-layout', action='store_true',
                    help='keep the disc manifest: INDEXDAT 8 volumes + 34 POI-info records, 9-zone '
                         'ZONESEL/ZN*SRC, WA as zone 001, other zones as empty frame files')
    ap.add_argument('--lkid-split', choices=['postcode-parity'], default=None,
                    help='LKID on some records only (car test): addresses with an odd postcode get no '
                         'link id, even postcodes keep it; POIs: supermarkets omit LKID, fuel and all '
                         'others unchanged. Default off')
    ap.add_argument('--sad-lkid-absent', choices=['zero', 'empty'], default='zero',
                    help='how a SADDT point without link id is written: zero = LKID 0 (default; SADDT '
                         'has no STFG so the field cannot be left out), empty = zero-length VRBL')
    ap.add_argument('--skip-validate', action='store_true')
    a = ap.parse_args()
    if a.mandurah:
        a.bbox = MANDURAH
    if not a.validate:
        build(a)
        if a.skip_validate:
            return 0
    os.makedirs(os.path.join(a.out, 'build'), exist_ok=True)
    with open(os.path.join(a.out, 'build', 'validate.txt'), 'w') as f:
        out, sys.stdout = sys.stdout, Tee(sys.stdout, f)
        try:
            n = validate(a.out, None if a.no_links else a.links, a.disc)
        finally:
            sys.stdout = out
    return 1 if n else 0


class Tee:
    def __init__(self, *fs): self.fs = fs
    def write(self, s): [f.write(s) for f in self.fs]
    def flush(self): [f.flush() for f in self.fs]


if __name__ == '__main__':
    sys.exit(main())
