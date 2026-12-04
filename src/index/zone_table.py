#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.13"
# dependencies = []
# ///
"""zone_table.py - the index manifest (INDEXDAT.KWI) and the zone layer (ZONESEL.IDX,
ZN{SAD,ITS,FWY,POI,ARC}SRC.IDX) written from a repo-owned table, zone_table.json, so the
build no longer reads those files from a disc.

The table holds every value the writers need, decoded where there is a meaning
(zone codes, state names, file names, bounding boxes, titles) and as hex where it
is format structure (detail records, DCTF field definitions).  It contains no map data:
state/zone names and codes, search-function titles, IDX file names and zone boxes.

  python3 src/index/zone_table.py extract DISC_DIR [zone_table.json]   # one-off transcription
  python3 src/index/zone_table.py proof DISC_DIR [zone_table.json]      # table -> files == disc, byte for byte
  python3 src/index/zone_table.py build OUTDIR [--zones 1-7] [zone_table.json]

`--zones` keeps only those zones: POI-info records of other zones are dropped from INDEXDAT
(later records move up, so search files must be built with the new positions) and their
entries are dropped from ZONESEL and every ZN*SRC list.  The default zone (DESL) is kept if
it survives, else the first kept zone.
"""
import os, sys, pathlib  # noqa: E401  kiwi-tools path bootstrap: makes every src/<area>/ importable, sets KIWI_WORK
_REPO = next(p for p in pathlib.Path(__file__).resolve().parents if (p / "pyproject.toml").is_file())
sys.path[:0] = [str(d) for d in sorted((_REPO / "src").iterdir()) if d.is_dir() and str(d) not in sys.path]
os.environ.setdefault("KIWI_WORK", str(_REPO.parent))  # work folder: inputs and outputs live outside the repo
import json, os, sys
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import dctr      # noqa: E402
import zones     # noqa: E402

TABLE = os.path.join(HERE, 'zone_table.json')
NAMES = ['ZONESEL'] + zones.ZN


# ---------------------------------------------------------------- generic (de)serialisation
def enc(v):
    if isinstance(v, (bytes, bytearray)):
        return {'hex': bytes(v).hex()}
    if isinstance(v, dctr.CharList):
        return {'charlist': [s.hex() for s in v.strings],
                'text': [s.rstrip(b'\0').decode('latin1') for s in v.strings]}
    if isinstance(v, dctr.Fnme):
        return {'fnme': v.name, 'offset': v.offset, 'len': getattr(v, 'len', None)}
    if isinstance(v, dctr.MgmtRecord):
        return {'mgmt': {k: enc(x) for k, x in v.__dict__.items()}}
    if isinstance(v, dctr.ExtTable):
        return {'ext': {'sig': enc(v.sig), 'rsv': enc(v.rsv), 'recs': enc(v.recs)}}
    if isinstance(v, dict):
        return {k: enc(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return {'tuple': [enc(x) for x in v]} if isinstance(v, tuple) else [enc(x) for x in v]
    return v


def dec(v):
    if isinstance(v, list):
        return [dec(x) for x in v]
    if not isinstance(v, dict):
        return v
    if set(v) == {'hex'}:
        return bytes.fromhex(v['hex'])
    if 'charlist' in v:
        cl = dctr.CharList([bytes.fromhex(s) for s in v['charlist']])
        cl.size = len(cl.build())
        return cl
    if 'fnme' in v:
        f = dctr.Fnme(v['offset'], v['fnme'])
        if v.get('len') is not None: f.len = v['len']
        return f
    if 'mgmt' in v:
        return dctr.MgmtRecord(**{k: dec(x) for k, x in v['mgmt'].items()})
    if 'ext' in v:
        e = v['ext']; return dctr.ExtTable(dec(e['sig']), dec(e['recs']), dec(e['rsv']))
    if 'tuple' in v:
        return tuple(dec(x) for x in v['tuple'])
    return {k: dec(x) for k, x in v.items() if not k.startswith('_')}


# ---------------------------------------------------------------- zone files
def zone_entry(zf):
    zs = []
    for z in zf.zones:
        e = enc(z)
        for k in ('NAME', 'TPNM'):           # readable copy (ignored on load)
            if k in z:
                e['_' + k.lower()] = [s.decode('latin1') for s in dctr.mc_decode(z[k])]
        zs.append(e)
    return {'sig': enc(zf.ff.sig), 'rsize': zf.ff.rsize,
            'detail': enc(zf.ff.d.build()), 'dctf': enc(zf.dctf.build()),
            'parent': enc(zf.parent), 'zones': zs}


class TableZoneFile(zones.ZoneFile):
    """zones.ZoneFile rebuilt from a table entry instead of file bytes."""

    def __init__(self, e):
        class FF: pass
        self.ff = FF()
        self.ff.sig = dec(e['sig']); self.ff.rsize = e['rsize']
        raw = dec(e['detail']); self.ff.d = dctr.Detail(raw, len(raw))
        self.dctf = dctr.Dctf.parse(dec(e['dctf']), 0)
        self.parent_f, self.child_f = self.dctf.split()
        self.parent = dec(e['parent'])
        self.zones = [dec(z) for z in e['zones']]


# ---------------------------------------------------------------- INDEXDAT
def indexdat_entry(x):
    d = {k: enc(v) for k, v in x.__dict__.items()}
    return d


def table_indexdat(d):
    x = dctr.IndexDat()
    for k, v in d.items():
        setattr(x, k, dec(v))
    return x


def zone_of(filename):
    n = filename[-7:-4]
    return int(n) if n.isdigit() else None


# ---------------------------------------------------------------- API
def load(path=TABLE):
    return json.load(open(path))


def build(t, keep=None):
    """-> {file name relative to disc root: bytes}.  keep: set of zone numbers or None (all)."""
    x = table_indexdat(t['indexdat'])
    out = {}
    if keep is not None:
        x.drop_pois(lambda p: zone_of(p.filename) is not None and zone_of(p.filename) not in keep)
    for n in NAMES:
        zf = TableZoneFile(t['zones'][n])
        if keep is not None:
            zf.keep(keep)
        out['IDX/%s.IDX' % n] = zf.build()
    out['INDEXDAT.KWI'] = x.build()
    return out, x


def indexdat(t, keep=None):
    """IndexDat object from the table (POI-info records of zones not in keep dropped)."""
    return build(t, keep)[1]


def zone_file(t, name, keep=None):
    zf = TableZoneFile(t['zones'][name])
    if keep is not None:
        zf.keep(keep)
    return zf


def parse_zones(s):
    if not s:
        return None
    out = set()
    for part in s.split(','):
        a, _, b = part.partition('-')
        out.update(range(int(a), int(b or a) + 1))
    return out


def main(argv):
    cmd = argv[0]
    if cmd == 'extract':
        disc = argv[1]; path = argv[2] if len(argv) > 2 else TABLE
        x = dctr.IndexDat.parse(open(os.path.join(disc, 'INDEXDAT.KWI'), 'rb').read())
        t = {'about': 'Index manifest + zone layer for the AU Denso KIWI disc (DCTR 2.30). '
                      'Format structure and menu values only (zone codes, state names, titles, '
                      'IDX file names, zone boxes); no map data. Built by src/index/zone_table.py.',
             'indexdat': indexdat_entry(x),
             'zones': {n: zone_entry(zones.ZoneFile(open(os.path.join(disc, 'IDX', n + '.IDX'), 'rb').read()))
                       for n in NAMES}}
        json.dump(t, open(path, 'w'), indent=1, sort_keys=True)
        print('wrote', path)
    elif cmd == 'proof':
        disc = argv[1]; t = load(argv[2] if len(argv) > 2 else TABLE)
        files, _ = build(t)
        bad = 0
        for rel, b in sorted(files.items()):
            ref = open(os.path.join(disc, rel), 'rb').read()
            same = b == ref; bad += not same
            print('%-22s %s (%d B)' % (rel, 'IDENTICAL' if same else 'DIFFERS', len(b)))
        print('PROOF', 'PASS' if not bad else 'FAIL')
        return 1 if bad else 0
    elif cmd == 'build':
        out = argv[1]; rest = argv[2:]; keep = None; path = TABLE
        if '--zones' in rest:
            i = rest.index('--zones'); keep = parse_zones(rest[i + 1]); del rest[i:i + 2]
        if rest: path = rest[0]
        files, x = build(load(path), keep)
        for rel, b in files.items():
            p = os.path.join(out, rel); os.makedirs(os.path.dirname(p) or '.', exist_ok=True)
            open(p, 'wb').write(b)
        print('built', len(files), 'files,', len(x.pois), 'POI-info records')
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
