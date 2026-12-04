#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.13"
# dependencies = []
# ///
"""genre_write.py - build the ARGSR001.IDX "nearby POI genre" menu (DFSR frame, one SRAG
record) from the repo-owned table genre_menu.csv.

  python3 src/index/genre_write.py OUT.IDX [--csv src/index/genre_menu.csv]
  python3 src/index/genre_write.py --proof [--disc-idx $KIWI_WORK/IDX]

File = DFSR frame (16 B header + one 82-word SRAG record, label + 2 address descriptors)
     + DCTF definition (parent JPTB SFTO SFBO SELN | DCSF | option BFRL NFRL KYCH KBTP STFG
       NXKD NXFN NXST DSRA CTGY CTG2 VOID NAME.MC)
     + category data: root node (7-word parent + chained options), then one child node per
       top option, in order.  SFTO/SFBO/NXST are word offsets from the category-data top.
The file has no DCTR text header (no title/date/copyright field exists in it).

genre_menu.csv columns: depth, ctgy_hex, ctg2_hex, kbtp, stfg, icon_hex, short_name, long_name
  depth 0 = top genre (has a child node), 1 = leaf of the preceding top genre.
  ctgy/ctg2 = POI category-code range (functional: matches POI record CTGY codes).
  icon_hex  = VOID pictograph id in the head unit's graphics bank (blank = none).
  stfg      = presence bits of NXKD NXFN NXST DSRA CTGY CTG2 VOID NAME (checked).
  NAME MC list: slot 0 = short menu name (<= 9 chars), slots 1-8 = long English name.
--proof re-encodes the reference disc's own decoded values in memory and must give the
reference file byte-identical (nothing from it is written anywhere).
"""
import os, sys, pathlib  # noqa: E401  kiwi-tools path bootstrap: makes every src/<area>/ importable, sets KIWI_WORK
_REPO = next(p for p in pathlib.Path(__file__).resolve().parents if (p / "pyproject.toml").is_file())
sys.path[:0] = [str(d) for d in sorted((_REPO / "src").iterdir()) if d.is_dir() and str(d) not in sys.path]
os.environ.setdefault("KIWI_WORK", str(_REPO.parent))  # work folder: inputs and outputs live outside the repo
import argparse, csv, os, struct, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from dctr_poi import (split_options, encode_fields, decode_fields, read_frame, read_dctf,  # noqa: E402
                      pack_dctf, pack_mc1, mc_strings)
from poi_write import D, Frame, Blob, layout, frame_items, NLANG  # noqa: E402

CSV = os.path.join(HERE, 'genre_menu.csv')
DEF_ARGSR = D("JPTB.VRBL.UB+UW.G2CT SFTO.OFST.LG.1 SFBO.OFST.LG.1 SELN.NORM.UL.1 DCSF.REAL..13 "
              "BFRL.FDRL.UB.1 NFRL.FDRL.UB.1 KYCH.NORM.UB.1 KBTP.NORM.UB.1 STFG.NORM.UB.1 "
              "NXKD.NORM.UH.1 NXFN.NORM.UH.1 NXST.OFST.LG.1 DSRA.ACTN.SG.1 CTGY.NORM.UW.1 "
              "CTG2.NORM.UW.1 VOID.NORM.UL.1 NAME.VRBL.MC+UB")
PAR_W = 7                      # parent record words (JPTB count + SFTO + SFBO + SELN)
FLAGGED = ['NXKD', 'NXFN', 'NXST', 'DSRA', 'CTGY', 'CTG2', 'VOID', 'NAME']
LABEL = 'Q-POI'                # SRAG record label (record type name, kept as the format's)
MAXSHORT = 9


def pack_mc(strings):
    """MC list as ARGSR stores it: pack_mc1 layout, but the block (size byte included) is
    padded to an ODD byte count, the size byte counting the pad, so every string list ends
    like it starts (length bytes at odd positions).  POISR lists are not padded."""
    b = pack_mc1(strings)
    if not len(b) & 1:
        b = bytes([b[0] + 1]) + b[1:] + b'\0'
    return b


def stfg_of(o):
    return sum(1 << i for i, k in enumerate(FLAGGED) if k in o)


def load_csv(path=CSV):
    rows = []
    with open(path, newline='') as f:
        for r in csv.DictReader(f):
            d = int(r['depth'])
            o = dict(KYCH=0, KBTP=int(r['kbtp']), DSRA='SDME',
                     CTGY=int(r['ctgy_hex'], 16), CTG2=int(r['ctg2_hex'], 16))
            if r['icon_hex'].strip():
                o['VOID'] = int(r['icon_hex'], 16)
            if d == 0:
                o.update(NXKD=1, NXFN=0, NXST=0)
            s, l = r['short_name'], r['long_name']
            assert len(s) <= MAXSHORT and s == s.upper(), s
            o['NAME'] = pack_mc([s] + [l] * (NLANG - 1))
            assert stfg_of(o) == int(r['stfg'], 16), (r, hex(stfg_of(o)))
            rows.append((d, o))
    return rows


def _node(par, opt, ents, base):
    """Node at catdata word offset base -> bytes; option chain BFRL/NFRL in words."""
    blobs = [encode_fields(opt, dict(e, BFRL=0, NFRL=0)) for e in ents]
    sz = [len(b) // 2 for b in blobs]
    body, p, offs = bytearray(), base + PAR_W, []
    for i, e in enumerate(ents):
        offs.append(p)
        b = encode_fields(opt, dict(e, BFRL=sz[i - 1] if i else 0, NFRL=sz[i] if i < len(ents) - 1 else 0))
        body += b
        p += len(b) // 2
    head = encode_fields(par, dict(JPTB=[], SFTO=base + PAR_W, SFBO=offs[-1], SELN=len(ents)))
    assert len(head) == 2 * PAR_W
    return head + bytes(body), max(sz)


def build(rows, label=LABEL, defs=DEF_ARGSR):
    """rows: [(depth, option dict)] in menu order -> ARGSR001.IDX bytes."""
    par, opt = split_options(defs)
    tops, kids = [], []
    for d, o in rows:
        if d == 0:
            tops.append(dict(o)); kids.append([])
        else:
            kids[-1].append(dict(o))
    rsz = len(_node(par, opt, tops, 0)[0]) // 2
    p = rsz
    for t, k in zip(tops, kids):
        t['NXST'] = p
        p += len(_node(par, opt, k, 0)[0]) // 2
    data, mo = _node(par, opt, tops, 0)
    data = bytearray(data)
    for k in kids:
        b, m = _node(par, opt, k, len(data) // 2)
        data += b
        mo = max(mo, m)
    rec = dict(decl='SRAG', label=label,
               f=dict(kbd='KBGN', parent_size=PAR_W, option_size=mo, first_size=rsz,
                      first_nopt=len(tops), first_off=0, first_kbd='KBGN', poi_serial=0),
               parts=dict(catdef=Blob(pack_dctf(defs)), catdata=Blob(data)))
    fr = Frame('DFSR', [rec], 'IDX\\ARGSR001.IDX')
    return layout(frame_items([fr]))


def decode(b):
    """Reference/our file -> (rows, label, defs) for the proof and the validator."""
    r = read_frame(b)['recs'][0]
    defs = read_dctf(b, r['catdef'][0])[1]
    par, opt = split_options(defs)
    cd = r['catdata'][0]
    rows = []

    def node(off, depth):
        p, _ = decode_fields(par, b, off)
        q = cd + 2 * p['SFTO']
        for i in range(p['SELN']):
            o, _ = decode_fields(opt, b, q)
            names = mc_strings(o['NAME'], 0, 1, NLANG)
            rows.append((depth, {k: v for k, v in o.items() if not k.startswith('_') and k not in (
                'BFRL', 'NFRL', 'STFG')}, names))
            if o.get('NXKD') == 1:
                node(cd + 2 * o['NXST'], depth + 1)
            q += 2 * o['NFRL']
    node(cd, 0)
    return rows, r['label'][0], defs


def proof(disc_idx):
    ref = open(os.path.join(disc_idx, 'ARGSR001.IDX'), 'rb').read()
    rows, label, defs = decode(ref)
    out = build([(d, o) for d, o, _ in rows], label, defs)
    same_def = pack_dctf(defs) == pack_dctf(DEF_ARGSR)
    out2 = build([(d, dict(o, NAME=pack_mc(n))) for d, o, n in rows], label)
    print('proof: reference %d B, rebuilt %d B, identical=%s; DEF_ARGSR == reference DCTF: %s; '
          'names re-packed with pack_mc identical=%s' % (len(ref), len(out), out == ref, same_def, out2 == ref))
    return out == ref and out2 == ref and same_def


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('out', nargs='?')
    ap.add_argument('--csv', default=CSV)
    ap.add_argument('--proof', action='store_true')
    ap.add_argument('--disc-idx', default=os.path.join(os.environ['KIWI_WORK'], 'IDX'))
    a = ap.parse_args()
    if a.proof:
        sys.exit(0 if proof(a.disc_idx) else 1)
    b = build(load_csv(a.csv))
    with open(a.out, 'wb') as f:
        f.write(b)
    print('%s: %d B' % (a.out, len(b)))


if __name__ == '__main__':
    main()
