#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.13"
# dependencies = []
# ///
"""POI index decoder for Denso/KIWI DCTR files (POIDT*, POISR*, ARGSR001, ARSSR001, ZNPOISRC).

Usage (paths default to $KIWI_WORK/IDX):
  poi.py genres                      ARGSR001 nearby-genre menu (codes + names)
  poi.py categories [zone]           POISR SRHG category tree of a zone
  poi.py near LAT LON [RAD_KM] [zone]  POIDT records near a point
  poi.py summary [zone]              POISR frame layout / sizes
  poi.py name PREFIX [zone]          name search through the SRMX keyword trie
  poi.py mesh LAT LON                ARSSR mesh lookup (nearby search)
  poi.py zones                       ZNPOISRC zone -> POISR file table
  poi.py verify [zone] [maxroots]    structural consistency walk of POISR/POIDT/ARSSR
See POI_FORMAT.md for the format notes.
"""
import os, sys, pathlib  # noqa: E401  kiwi-tools path bootstrap: makes every src/<area>/ importable, sets KIWI_WORK
_REPO = next(p for p in pathlib.Path(__file__).resolve().parents if (p / "pyproject.toml").is_file())
sys.path[:0] = [str(d) for d in sorted((_REPO / "src").iterdir()) if d.is_dir() and str(d) not in sys.path]
os.environ.setdefault("KIWI_WORK", str(_REPO.parent))  # work folder: inputs and outputs live outside the repo
import os, sys, struct, collections
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from dctr_poi import (read_frame, read_dctf, split_options, decode_fields, p6_decode,
                      mc_strings)

IDX = os.environ.get('KIWI_IDX', os.path.join(os.environ['KIWI_WORK'], 'IDX'))
LANG_EN, LANG_ABBR = 1, 0     # MC language slots: 0 = upper-case abbreviation, 1 = English
NLANG = 9
MESH_LAT0, MESH_LON0 = -50.0, 106.25   # search-mesh origin (fitted, see POI_FORMAT.md)
MESH_PER_DEG = 112.5                    # 32" basic search mesh


def load(name):
    with open(os.path.join(IDX, name), 'rb') as f:
        return f.read()


def fn(path):  # 'IDX\\POIDT001.IDX' -> 'POIDT001.IDX'
    return path.split('\\')[-1]


# ------------------------------------------------------------------ POIDT
class PoiData:
    def __init__(self, zone=1):
        self.name = 'POIDT%03d.IDX' % zone
        self.b = load(self.name)
        self.hdr = read_frame(self.b)['recs'][0]
        self.defs = read_dctf(self.b, self.hdr['def'][0])[1]
        self.base = self.hdr['data'][0]

    def record(self, woff):
        """POI by word offset relative to the data frame (= POISR NXST / ARSSR POIO)."""
        return decode_fields(self.defs, self.b, self.base + 2 * woff)[0]

    def __iter__(self):
        p = self.base
        for i in range(self.hdr['count']):
            rec, e = decode_fields(self.defs, self.b, p)
            rec['_woff'] = (p - self.base) // 2
            yield rec
            p += 2 * rec['NFRL'] if rec['NFRL'] else (e - p + 1) & ~1


def poi_summary(rec):
    la, lo = p6_decode(rec['RLXY'])
    tel = ''.join('%x' % d for d in rec.get('TELE', []))
    return '%-40s %9.5f %10.5f ctg=%s arcd=%08x tel=%s addr=%s lkid=%s' % (
        rec['NAME'][:40], la, lo, ','.join('%04x' % c for c in rec.get('CTGY', [])),
        rec['ARCD'], tel, rec.get('ADNM', ''), rec.get('LKID', b'').hex())


# ------------------------------------------------------------------ menus
def genre_tree(b=None):
    """ARGSR001 (SRAG nearby-genre menu).  Yields (depth, option dict, names[])."""
    b = b or load('ARGSR001.IDX')
    r = read_frame(b)['recs'][0]
    par, opt = split_options(read_dctf(b, r['catdef'][0])[1])
    cd = r['catdata'][0]

    def node(off, depth):
        p, _ = decode_fields(par, b, off)
        q = cd + 2 * p['SFTO']           # SFTO/SFBO/NXST are word offsets from category-data top
        for i in range(p['SELN']):
            o, _ = decode_fields(opt, b, q)
            yield depth, o, mc_strings(o['NAME'], 0, 1, NLANG)
            if o.get('NXKD') == 1:
                yield from node(cd + 2 * o['NXST'], depth + 1)
            q += 2 * o['NFRL']
    yield from node(cd, 0)


def category_tree(b, rec):
    """POISR SRHG category tree.  Yields (depth, option, names)."""
    par, opt = split_options(read_dctf(b, rec['catdef'][0])[1])
    cd = rec['catdata'][0]

    def node(off, depth):
        p, _ = decode_fields(par, b, off)
        q = cd + 2 * p['SFTO']
        for i in range(p['SELN']):
            o, _ = decode_fields(opt, b, q)
            yield depth, o, mc_strings(o['NAME'], 0, 1, NLANG)
            kd = o.get('NXKD')
            if kd and (kd[0] if isinstance(kd, list) else kd) == 1:
                st = o['NXST'][0] if isinstance(o['NXST'], list) else o['NXST']
                yield from node(cd + 2 * st, depth + 1)
            q += 2 * o['NFRL']
    yield from node(cd, 0)


# ------------------------------------------------------------------ keyword trie (SRMX/SRHA)
class Trie:
    """Character trie (category data) over sorted matching records."""

    def __init__(self, b, rec):
        self.b, self.r = b, rec
        self.par, self.opt = split_options(read_dctf(b, rec['catdef'][0])[1])
        self.md = read_dctf(b, rec['matdef'][0])[1]
        self.cd, self.mat = rec['catdata'][0], rec['mat'][0]

    def node(self, woff):
        off = self.cd + 2 * woff
        p, _ = decode_fields(self.par, self.b, off)
        opts = []
        q = off + 2 * self.r['parent_size']
        for i in range(p['SELN']):
            o, _ = decode_fields(self.opt, self.b, q)
            opts.append(o)
            q += 2 * self.r['option_size']
        p['options'] = opts
        return p

    def find(self, prefix, root=0):
        n = self.node(root)
        for ch in prefix.upper():
            nxt = [o for o in n['options'] if o['KYCH'] == ord(ch)]
            if not nxt:
                break
            n = self.node(nxt[0]['NEXT'])
        return n

    def records(self, node):
        p = self.mat + 2 * node['FNST']
        for i in range(node['FNCT']):
            rec, _ = decode_fields(self.md, self.b, p)
            yield rec
            p += 2 * rec['NFRL']


def poisr(zone=1):
    b = load('POISR%03d.IDX' % zone)
    return b, read_frame(b)


# ------------------------------------------------------------------ mesh search (ARSSR001)
def mesh_number(lat, lon, level=5):
    """Search-mesh number: Morton interleave (lat index in even bits, lon in odd bits)
    of 32" meshes counted from (MESH_LAT0, MESH_LON0); low 2*level bits cleared."""
    y = int((lat - MESH_LAT0) * MESH_PER_DEG)
    x = int((lon - MESH_LON0) * MESH_PER_DEG)
    n = 0
    for i in range(16):
        n |= ((y >> i) & 1) << (2 * i) | ((x >> i) & 1) << (2 * i + 1)
    return n & ~((1 << (2 * level)) - 1)


def mesh_bbox(smen, level):
    y = x = 0
    for i in range(16):
        y |= ((smen >> (2 * i)) & 1) << i
        x |= ((smen >> (2 * i + 1)) & 1) << i
    span = (1 << level) / MESH_PER_DEG
    la, lo = MESH_LAT0 + y / MESH_PER_DEG, MESH_LON0 + x / MESH_PER_DEG
    return la, lo, la + span, lo + span


class MeshIndex:
    def __init__(self, b=None):
        self.b = b = b or load('ARSSR001.IDX')
        self.top = read_frame(b)['recs'][0]
        self.md = read_dctf(b, self.top['matdef'][0])[1]
        self.ar = read_frame(b, self.top['next'][0])['recs'][0]
        self.apar, self.aopt = split_options(read_dctf(b, self.ar['catdef'][0])[1])
        self.amd = read_dctf(b, self.ar['matdef'][0])[1]
        self.meshes = []
        p = self.top['mat'][0]
        for i in range(self.top['mat_count']):
            self.meshes.append(decode_fields(self.md, b, p)[0])
            p += 2 * self.top['mat_recsize']

    def lookup(self, lat, lon):
        for lvl in range(6):
            n = mesh_number(lat, lon, lvl)
            for m in self.meshes:
                if m['SMEN'] == n and m['SMEL'] == lvl:
                    return m
        return None

    def pois(self, m):
        b, ar = self.b, self.ar
        off = ar['catdata'][0] + 2 * m['NXST']
        pr, _ = decode_fields(self.apar, b, off)
        q = off + 2 * ar['parent_size']
        for i in range(pr['SELN']):
            o, _ = decode_fields(self.aopt, b, q)
            q += 2 * ar['option_size']
            pp = ar['mat'][0] + 2 * o['FNST']
            for j in range(o['FNCT']):
                rr, _ = decode_fields(self.amd, b, pp)
                pp += 2 * ar['mat_recsize']
                yield o, rr


# ------------------------------------------------------------------ verification
def verify(zone=1, maxroots=10 ** 9, poig=None):
    """Walk every search structure and check the invariants the writer relies on.
    poig: POIG of this zone's POIDT in ARSSR (1-based INDEXDAT POI-info index; disc 25 + zone)."""
    poig = 25 + zone if poig is None else poig
    b, fr = poisr(zone)
    dt = PoiData(zone)
    err = collections.Counter()
    stats = collections.Counter()

    def check_trie(t, root, prefix='', ctg=None, arcd=None):
        n = t.node(root)
        if n['SELN']:
            tot, last = 0, n['FNST']
            for o in n['options']:
                c = t.node(o['NEXT'])
                tot += c['FNCT']
                if c['FNCT'] and c['FNST'] < last:
                    err['trie children not in key order'] += 1
                last = c['FNST']
                if 7 + 4 * c['SELN'] != o['NTSZ']:
                    err['NTSZ != child node size'] += 1
                check_trie(t, o['NEXT'], prefix + chr(o['KYCH']), ctg, arcd)
            if tot != n['FNCT']:
                # keys that end at this node stay only in the parent range (they sort first)
                k = 0
                for rec in t.records(dict(n, FNCT=n['FNCT'] - tot)):
                    k += rec['KYCH'].rstrip(' ') == prefix.rstrip(' ')
                if tot + k != n['FNCT']:
                    err['FNCT != sum(children) + keys ending at node'] += 1
                else:
                    stats['keys ending at an inner node'] += k
            return
        stats['leaves'] += 1
        rows = 0
        for rec in t.records(n):
            stats['records'] += 1
            if not rec['KYCH'].startswith(prefix.rstrip(' ')):
                err['key outside prefix'] += 1
            if rec.get('RPAT') not in (8, 0x48):
                rows += 1
            if 'NXST' in rec and 'MXSG' not in rec:
                p = dt.record(rec['NXST'])
                nm = rec.get('NAME', rec['KYCH']).split('\\')[0]
                if p['NAME'] != nm:
                    err['NXST->POIDT name mismatch'] += 1
                if ctg and not (ctg[0] <= p['CTGY'][0] <= ctg[1]):
                    err['POI outside category scope'] += 1
                if arcd and p['ARCD'] != arcd:
                    err['POI outside city scope'] += 1
        if abs(rows - n['FNLT']) > 1:
            err['FNLT != list rows'] += 1

    recs = fr['recs']
    check_trie(Trie(b, recs[0]), 0)
    A = read_frame(b, recs[1]['next'][0])
    B = read_frame(b, recs[2]['next'][0])
    C = read_frame(b, A['recs'][1]['next'][0])
    tA, tB, tC = Trie(b, A['recs'][0]), Trie(b, B['recs'][0]), Trie(b, C['recs'][0])
    th = Trie(b, recs[1])
    n_city = 0
    for rec in th.records(th.node(0)):
        if rec['FGFZ'] & 0x80 and n_city < maxroots:
            n_city += 1
            check_trie(tA, rec['NXST'][0], arcd=rec['MXKY'])
    stats['cities checked'] = n_city
    # top genre tree -> B tries (per category) and B city lists -> C
    tb2 = Trie(b, B['recs'][1])
    ncat = 0
    for d, o, nm in category_tree(b, recs[2]):
        if o['NXKD'][0] == 4 and ncat < maxroots:
            ncat += 1
            check_trie(tB, o['NXST'][0], ctg=(o['MXKY'], o['MXK2']))
            cl = tb2.node(o['NXST'][1])
            for k, crec in enumerate(tb2.records(cl)):
                if crec['FGFZ'] & 0x80 and k < 20:
                    check_trie(tC, crec['NXST'], ctg=(o['MXKY'], o['MXK2']), arcd=crec['MXKY'])
    stats['categories checked'] = ncat
    # mesh search
    try:
        mi = MeshIndex()
        for m in mi.meshes[:maxroots]:
            for o, rr in mi.pois(m):
                if rr['POIG'] != poig:
                    continue
                stats['mesh refs'] += 1
                p = dt.record(rr['POIO'])
                if p['RLXY'] != rr['RLXY']:
                    err['mesh ref RLXY != POIDT'] += 1
                if mesh_number(*p6_decode(p['RLXY']), level=m['SMEL']) != m['SMEN']:
                    err['POI not inside its mesh'] += 1
    except FileNotFoundError:
        pass
    return stats, err


# ------------------------------------------------------------------ CLI
def main(argv):
    if not argv:
        print(__doc__)
        return
    cmd = argv[0]
    if cmd == 'genres':
        for d, o, nm in genre_tree():
            print('  ' * d + '%04x-%04x %-4s %-10s %s' % (
                o.get('CTGY', 0), o.get('CTG2', 0), o.get('DSRA', ''), nm[LANG_ABBR], nm[LANG_EN]))
    elif cmd == 'categories':
        zone = int(argv[1]) if len(argv) > 1 else 1
        b, fr = poisr(zone)
        for d, o, nm in category_tree(b, fr['recs'][2]):
            print('  ' * d + '%04x-%04x ab=%02x %-10s %-22s next=%s size=%s' % (
                o['MXKY'], o['MXK2'], o['MXAB'], nm[LANG_ABBR], nm[LANG_EN], o.get('NXST'), o.get('NXSZ')))
    elif cmd == 'near':
        lat, lon = float(argv[1]), float(argv[2])
        rad = float(argv[3]) if len(argv) > 3 else 1.0
        zone = int(argv[4]) if len(argv) > 4 else 1
        import math
        for rec in PoiData(zone):
            la, lo = p6_decode(rec['RLXY'])
            dk = math.hypot((la - lat) * 111.2, (lo - lon) * 111.2 * math.cos(math.radians(lat)))
            if dk <= rad:
                print('%6.2fkm @%07x %s' % (dk, rec['_woff'], poi_summary(rec)))
    elif cmd == 'name':
        zone = int(argv[2]) if len(argv) > 2 else 1
        b, fr = poisr(zone)
        t = Trie(b, fr['recs'][0])
        n = t.find(argv[1])
        print('node FNCT=%d FNLT=%d SELN=%d' % (n['FNCT'], n['FNLT'], n['SELN']))
        dt = PoiData(zone)
        for i, rec in enumerate(t.records(n)):
            if not rec['KYCH'].startswith(argv[1].upper()):
                continue
            extra = ''
            if 'NXST' in rec:
                extra = '-> ' + poi_summary(dt.record(rec['NXST']))
            print('%-45s fg=%02x rp=%s/%s %s' % (rec['KYCH'][:45], rec['FGFZ'], rec.get('RPLV', ''),
                                                 rec.get('RPAT', ''), extra))
            if i > 60:
                break
    elif cmd == 'summary':
        zone = int(argv[1]) if len(argv) > 1 else 1
        b, fr = poisr(zone)
        size = len(b)

        def show(fr, ind, seen):
            for r in fr['recs']:
                parts = []
                for k in ('catdata', 'mat'):
                    if k in r:
                        parts.append('%s@%.1fMB %.2fMB' % (k, r[k][0] / 1e6, 2 * r[k + '_size'] / 1e6))
                print(ind + '%s %-17s %s matrecs=%d' % (r['decl'], r['label'][LANG_EN] if r['label'] else '',
                                                        ' '.join(parts), r['mat_count']))
                if 'next' in r and r['next'][0] not in seen:
                    seen.add(r['next'][0])
                    print(ind + '  next frame @%.1fMB:' % (r['next'][0] / 1e6))
                    show(read_frame(b, r['next'][0]), ind + '    ', seen)
        show(fr, '', set())
        print('file size %.1f MB' % (size / 1e6))
    elif cmd == 'mesh':
        lat, lon = float(argv[1]), float(argv[2])
        mi = MeshIndex()
        m = mi.lookup(lat, lon)
        print('mesh', m, mesh_bbox(m['SMEN'], m['SMEL']) if m else None)
        dts = {}
        if m:
            for o, rr in mi.pois(m):
                zone = rr['POIG'] - 25           # POI serial 26 = POIDT001 (WA) ...
                if zone not in dts:
                    dts[zone] = PoiData(zone)
                rec = dts[zone].record(rr['POIO'])
                print(' %04x %s' % (rr['CTGY'], poi_summary(rec)))
    elif cmd == 'verify':
        zone = int(argv[1]) if len(argv) > 1 else 1
        mr = int(argv[2]) if len(argv) > 2 else 10 ** 9
        st, er = verify(zone, mr)
        print('stats', dict(st))
        print('errors', dict(er) or 'none')
    elif cmd == 'zones':
        b = load('ZNPOISRC.IDX')
        r = read_frame(b)['recs'][0]
        par, opt = split_options(read_dctf(b, r['catdef'][0])[1])
        cd = r['catdata'][0]
        p, _ = decode_fields(par, b, cd)
        q = cd + 2 * r['parent_size']
        for i in range(p['SELN']):
            o, _ = decode_fields(opt, b, q)
            print('zone %08x %s' % (o['SZCD'], {k: v for k, v in o.items() if k not in ('SZCD',)}))
            q += 2 * r['option_size']


if __name__ == '__main__':
    main(sys.argv[1:])
