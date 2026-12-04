#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.13"
# dependencies = []
# ///
"""zones.py - Zone selection (ZONESEL.IDX) and per-function zone lists (ZN*SRC.IDX).

ZONESEL.IDX  DFSR/SRSZ  volume DSRC/FSLZ.  Category data frame = parent record
             {VDID, DESL(default zone SZCD), SFTO/SFBO (first/last child, SWS from
             frame top), SELN(count)} + SELN variable-length child records
             {BFRL, NFRL (SWS to prev/next record, 0 = none), SZCD (zone number),
             VDID (region id, WA = 0x0bb9), NAME (MC), TPNM (MC, short name)}.
ZN???SRC.IDX DFSA/SRZN  one per search function (SAD, ITS, FWY, POI, ARC).
             Category data frame = {SELN} + SELN x 26-byte records {SZCD, DCFN(UB),
             NXKD(UH) NXFN(UH), NXST (offset of the zone's search frame, SWS),
             NXFM (CH16 file name 'IDX\\\\FWYSR001.IDX')}.
Usage: zones.py dump | zones.py rt OUTDIR | zones.py wa OUTDIR [zone=1]
"""
import os, sys, pathlib  # noqa: E401  kiwi-tools path bootstrap: makes every src/<area>/ importable, sets KIWI_WORK
_REPO = next(p for p in pathlib.Path(__file__).resolve().parents if (p / "pyproject.toml").is_file())
sys.path[:0] = [str(d) for d in sorted((_REPO / "src").iterdir()) if d.is_dir() and str(d) not in sys.path]
os.environ.setdefault("KIWI_WORK", str(_REPO.parent))  # work folder: inputs and outputs live outside the repo
import sys, os
import dctr

IDX = os.environ.get('KIWI_FACTORY_IDX') or os.path.join(os.environ['KIWI_WORK'], 'IDX')
ZN = ['ZNSADSRC', 'ZNITSSRC', 'ZNFWYSRC', 'ZNPOISRC', 'ZNARCSRC']


class ZoneFile:
    """Shared parse/build for ZONESEL and ZN*SRC (both: header + detail + 1 DCTF +
       category data frame)."""

    def __init__(self, b):
        self.ff = dctr.FrameFile(b)
        o, _ = self.ff.frame(16)
        self.dctf = dctr.Dctf.parse(b, o)
        self.parent_f, self.child_f = self.dctf.split()
        do, dsize = self.ff.frame(24)
        self.parent, p = dctr.decode_record(b, do, self.parent_f)
        self.zones = []
        if 'SFTO' in self.parent:             # linked variable-length records
            p = do + self.parent['SFTO'] * 2
            for _ in range(self.parent['SELN']):
                r, e = dctr.decode_record(b, p, self.child_f)
                self.zones.append(r)
                if not r['NFRL']: break
                p += r['NFRL'] * 2
        else:
            for _ in range(self.parent['SELN']):
                r, p = dctr.decode_record(b, p, self.child_f)
                self.zones.append(r)

    def build(self):
        d = self.ff.d
        recs = []
        for z in self.zones:
            r = dict(z)
            if 'BFRL' in r: r['BFRL'] = r['NFRL'] = 0
            x = dctr.encode_record(r, self.child_f)
            recs.append(x + b'\0' * (len(x) & 1))
        par = dict(self.parent); par['SELN'] = len(recs)
        if 'SFTO' in par:
            plen = len(dctr.encode_record(par, self.parent_f))
            # fill FDRL links
            out = []
            for i, z in enumerate(self.zones):
                r = dict(z)
                r['BFRL'] = len(recs[i - 1]) // 2 if i else 0
                r['NFRL'] = len(recs[i]) // 2 if i < len(recs) - 1 else 0
                x = dctr.encode_record(r, self.child_f); out.append(x + b'\0' * (len(x) & 1))
            recs = out
            par['SFTO'] = plen // 2
            par['SFBO'] = (plen + sum(map(len, recs[:-1]))) // 2
            if par.get('DESL') not in [z['SZCD'] for z in self.zones]:
                par['DESL'] = self.zones[0]['SZCD']
        data = dctr.encode_record(par, self.parent_f) + b''.join(recs)
        d.set(36, max(len(r) for r in recs) // 2)          # option record size
        d.set(40, len(data) // 2)                          # first-level category size
        d.set(44, len(recs))                               # number of option items
        return dctr.build_frame_file(self.ff.sig, d,
                                     [(16, self.dctf.build()), (24, data)], self.ff.rsize)

    def keep(self, szcds):
        self.zones = [z for z in self.zones if z['SZCD'] in szcds]


def load(name):
    with open(os.path.join(IDX, name + '.IDX'), 'rb') as f: return f.read()


def dump():
    z = ZoneFile(load('ZONESEL'))
    print('ZONESEL', z.ff.summary(), z.parent)
    for r in z.zones:
        nm = dctr.mc_decode(r['NAME']); tp = dctr.mc_decode(r['TPNM'])
        print('  SZCD=%d VDID=0x%04x name=%s short=%s' % (r['SZCD'], r['VDID'],
              nm[0].decode('latin1'), tp[0].decode('latin1')))
    for n in ZN:
        z = ZoneFile(load(n))
        print(n, ' '.join('%d:%s+%d' % (r['SZCD'], r['NXFM'].rstrip(b'\0').decode(),
                                         r['NXST']) for r in z.zones))


def main():
    cmd = sys.argv[1] if len(sys.argv) > 1 else 'dump'
    if cmd == 'dump': return dump()
    out = sys.argv[2]; os.makedirs(out, exist_ok=True)
    zone = int(sys.argv[3]) if len(sys.argv) > 3 else 1
    for n in ['ZONESEL'] + ZN:
        b = load(n); z = ZoneFile(b)
        if cmd == 'wa': z.keep({zone})
        o = z.build()
        open(os.path.join(out, n + '.IDX'), 'wb').write(o)
        print(n, len(b), '->', len(o), 'IDENTICAL' if o == b else '')


if __name__ == '__main__':
    main()
