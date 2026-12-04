#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.13"
# dependencies = []
# ///
"""Street-address search (SAD) decoder: ZNSADSRC.IDX, SADSRnnn.IDX, SADDTnnn.IDX.

usage:
  python3 sad.py zones   [IDXDIR]
  python3 sad.py info    SADSR.IDX
  python3 sad.py street  SADSR.IDX NAME [SADDT.IDX]   # e.g. 'MANDJOOGOORDAP DRIVE'
  python3 sad.py city    SADSR.IDX NAME
  python3 sad.py check   SADSR.IDX [SADDT.IDX]       # structural validation
See SAD_FORMAT.md.
"""
import os, sys, pathlib  # noqa: E401  kiwi-tools path bootstrap: makes every src/<area>/ importable, sets KIWI_WORK
_REPO = next(p for p in pathlib.Path(__file__).resolve().parents if (p / "pyproject.toml").is_file())
sys.path[:0] = [str(d) for d in sorted((_REPO / "src").iterdir()) if d.is_dir() and str(d) not in sys.path]
os.environ.setdefault("KIWI_WORK", str(_REPO.parent))  # work folder: inputs and outputs live outside the repo
import sys, os, mmap, struct
from dctr_sad import (parse_dctf, split_category, decode_record, iter_records,
                      decode_category, fnme, mlstring, p6_decode)

SRSZ_FIELDS = [  # (name, offset)  sec 11.A.2.2.1.2
    ('exp_size', 4), ('exp_off', 8), ('catdef_size', 12), ('catdef_addr', 16),
    ('catdata_size', 20), ('catdata_addr', 24), ('parent_size', 32), ('option_size', 36),
    ('first_size', 40), ('first_count', 44), ('first_off', 48),
    ('matchdef_size', 56), ('matchdef_addr', 60), ('matchdata_size', 64),
    ('matchdata_addr', 68), ('match_rec_size', 72), ('match_count', 76),
    ('default_poi', 80), ('next_size', 84), ('next_addr', 88)]


def openmm(path):
    f = open(path, 'rb')
    return mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ)


def parse_dfsr(buf, off=0):
    """Search-frame management header (DFSR/DFSA, sec 11.A.2.2.1.1.1) and
    its detailed search info records.  Addresses resolved to byte offsets."""
    sig = bytes(buf[off:off + 4]).decode()
    g, rsz, roff = struct.unpack('>III', buf[off + 4:off + 16])
    recs = []
    for i in range(g):
        top = off + 2 * roff + i * 2 * rsz
        r = {'sig': bytes(buf[top:top + 4]).decode(), 'kbd': bytes(buf[top + 28:top + 32]).decode(),
             'top': top}
        for name, o in SRSZ_FIELDS:
            r[name] = struct.unpack('>I', buf[top + o:top + o + 4])[0]
        for k in ('catdef', 'catdata', 'matchdef', 'matchdata', 'next'):
            r[k + '_off'], r[k + '_file'] = fnme(buf, top, r[k + '_addr'])
        try:
            r['label'] = mlstring(buf, top + 92)[0]
        except Exception:
            r['label'] = '?'
        recs.append(r)
    return sig, recs


class Search:
    """One SRSZ search: category tree (optional) + matching data."""

    def __init__(self, buf, r):
        self.buf, self.r = buf, r
        self.cat_parent = self.cat_opt = None
        if r['catdef_off']:
            f, _ = parse_dctf(buf, r['catdef_off'])
            self.cat_parent, self.cat_opt = split_category(f)
        self.match_f = parse_dctf(buf, r['matchdef_off'])[0] if r['matchdef_off'] else None

    def category(self, off_sws):
        """category table at SWS offset from category data frame top."""
        return decode_category(self.cat_parent, self.cat_opt, self.buf,
                               self.r['catdata_off'] + 2 * off_sws)

    def lookup_prefix(self, key):
        """walk the keyboard tree; returns parent record for the prefix."""
        par, opts, _ = self.category(self.r['first_off'])
        for ch in key:
            nxt = [o for o in opts if o['KYCH'] == ord(ch)]
            if not nxt:
                return par if not opts else None   # leaf reached: caller filters
            par, opts, _ = self.category(nxt[0]['NEXT'])
        return par

    def matches(self, start_sws=0, count=None):
        return iter_records(self.match_f, self.buf, self.r['matchdata_off'] + 2 * start_sws,
                            self.r['matchdata_off'] + 2 * self.r['matchdata_size'], count)


def find(search, key):
    """all match records whose KYCH starts with key (via category tree)."""
    par = search.lookup_prefix(key)
    if not par:
        return []
    return [rec for _, rec in search.matches(par['FNST'], par['FNCT'])
            if rec.get('KYCH', '').startswith(key)]


def zones(idxdir):
    buf = openmm(os.path.join(idxdir, 'ZNSADSRC.IDX'))
    sig, recs = parse_dfsr(buf)
    for r in recs:
        print(sig, r['sig'], r['label'], {k: r[k] for k in ('match_count', 'first_count')})
        if r['catdef_off']:
            f, _ = parse_dctf(buf, r['catdef_off'])
            p, o = split_category(f)
            par, opts, _ = decode_category(p, o, buf, r['catdata_off'] + 2 * r['first_off'])
            print(' parent', par)
            for x in opts:
                print('  ', x)


def info(path):
    buf = openmm(path)
    sig, recs = parse_dfsr(buf)
    print(path, sig, len(buf))
    for r in recs:
        print(' ', r['sig'], r['label'], 'kbd', r['kbd'], 'matches', r['match_count'],
              'cat@%s match@%s next@%s' % (hex(r['catdata_off'] or 0), hex(r['matchdata_off'] or 0),
                                           hex(r['next_off'] or 0)))
    return buf, recs


class SADFile:
    """High level view of one zone (SADSRnnn + SADDTnnn)."""

    def __init__(self, srpath, dtpath=None):
        self.buf = openmm(srpath)
        self.sig, recs = parse_dfsr(self.buf)
        self.searches = {r['sig']: Search(self.buf, r) for r in recs}
        self.street = self.searches.get('SRMX')
        self.city = self.searches.get('SRHA')
        # address-range search (next level of SRMX): DFSR 'SRT1'
        n = self.street.r['next_off']
        self.range = Search(self.buf, parse_dfsr(self.buf, n)[1][0]) if n else None
        self.dt = None
        if dtpath:
            self.dtbuf = openmm(dtpath)
            self.dt = parse_pinr(self.dtbuf)

    def ranges(self, rec):
        """address-range records (SRT1) of a street match record."""
        return [r for _, r in self.range.matches(rec['NXST'], rec['NXCT'])]

    def same_name(self, rec):
        """FGFZ&0x80 group header with RP*: list of same-named streets in
        different areas (DFSR at NXST, NXKD=0).  -> list of records"""
        off = 2 * rec['NXST']
        sig, recs = parse_dfsr(self.buf, off)
        s = Search(self.buf, recs[0])
        return [r for _, r in s.matches(0, s.r['match_count'])]

    def points(self, rng):
        """SADDT records referenced by a range record (POIO/POIC)."""
        if not self.dt:
            return []
        return [r for _, r in iter_records(self.dt['fields'], self.dtbuf,
                                           self.dt['data_off'] + 2 * rng['POIO'], count=rng['POIC'])]


def parse_pinr(buf):
    """POI information frame (PINR, sec 11.A.2.1.3 / 11.4)."""
    g, rsz, roff = struct.unpack('>III', buf[4:16])
    top = 2 * roff
    d = {'sig': bytes(buf[top:top + 4]).decode()}
    vals = struct.unpack('>IIIIIIIII', buf[top + 4:top + 40])
    d['raw'] = vals
    # [exp size][exp off][def size][def addr][data size][data addr][rec max][count]...
    d['def_off'], _ = fnme(buf, top, vals[3])
    d['data_size'] = vals[4]
    d['data_off'], _ = fnme(buf, top, vals[5])
    d['rec_max'], d['count'] = vals[6], vals[7]
    d['fields'] = parse_dctf(buf, d['def_off'])[0]
    return d


def fmt_dt(r):
    out = dict(r)
    if 'RLXY' in r:
        out['RLXY'] = '%.6f,%.6f' % p6_decode(r['RLXY'])
    if 'STAD' in r:
        out['STAD'] = r['STAD'].hex()
    return out


def check(srpath, dtpath=None, max_cities=None):
    """Structural validation: every keyboard-tree node's FNST/FNCT slice holds
    keys with the node's prefix; every match -> ranges -> points chain
    resolves; per-city trees resolve.  Prints a summary, returns error count."""
    z = SADFile(srpath, dtpath)
    err = [0]
    nodes = [0]

    def walk(s, off, prefix):
        par, opts, _ = s.category(off)
        nodes[0] += 1
        recs = [r for _, r in s.matches(par['FNST'], par['FNCT'])]
        if len(recs) != par['FNCT'] or any(not r['KYCH'].startswith(prefix) for r in recs):
            err[0] += 1
        for o in opts:
            walk(s, o['NEXT'], prefix + chr(o['KYCH']))
    walk(z.street, z.street.r['first_off'], '')
    walk(z.city, z.city.r['first_off'], '')
    sig, rr = parse_dfsr(z.buf, z.city.r['next_off'])
    pcs = Search(z.buf, rr[0])
    cities = [r for _, r in z.city.matches(0)]
    for c in cities[:max_cities]:
        walk(pcs, c['NXST'], '')
        par, _, _ = pcs.category(c['NXST'])
        for _, r in pcs.matches(par['FNST'], par['FNCT']):
            for rg in (z.ranges(r) if 'NXCT' in r else []):
                if rg['ARCD'][0] != c['MXKY']:
                    err[0] += 1
    npts = 0
    for _, r in z.street.matches(0):
        if 'NXCT' not in r:          # RP group header (same-name list), see same_name()
            continue
        rgs = z.ranges(r)
        if len(rgs) != r['NXCT']:
            err[0] += 1
        for rg in rgs:
            pts = z.points(rg) if z.dt else []
            npts += len(pts)
            if z.dt and len(pts) != rg['POIC']:
                err[0] += 1
    print('check %s: tree nodes %d, cities %d, points reached %d, errors %d' % (
        os.path.basename(srpath), nodes[0], len(cities), npts, err[0]))
    return err[0]


if __name__ == '__main__':
    cmd = sys.argv[1]
    if cmd == 'zones':
        zones(sys.argv[2] if len(sys.argv) > 2 else '.')
    elif cmd == 'info':
        info(sys.argv[2])
    elif cmd == 'street':
        z = SADFile(sys.argv[2], sys.argv[4] if len(sys.argv) > 4 else None)
        for rec in find(z.street, sys.argv[3]):
            print('MATCH', rec)
            if rec.get('FGFZ', 0) & 0x80 and 'RPNS' in rec:
                for s in z.same_name(rec):
                    print('  SAME', s)
            elif 'NXCT' in rec:
                for rg in z.ranges(rec):
                    print('  RANGE', rg)
                    for p in z.points(rg):
                        print('     PT', fmt_dt(p))
    elif cmd == 'check':
        check(sys.argv[2], sys.argv[3] if len(sys.argv) > 3 else None)
    elif cmd == 'city':
        z = SADFile(sys.argv[2])
        for rec in find(z.city, sys.argv[3]):
            print('CITY', rec)
