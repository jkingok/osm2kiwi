#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.13"
# dependencies = []
# ///
"""Trim REGION.KWI to a lat/lon box by nulling route planning frames outside it.

Keeps the Region Management Table at full length, so region numbers, node IDs and
link IDs are UNCHANGED (main-map parcels, /IDX link refs stay valid). Frames that are
dropped get the spec's null location (DSA=FFFFFFFF, size 0; ch.9.2.1.1) — the
factory disc already ships 450 such null records. Kept frames are copied verbatim
(their internal offsets are frame-relative) and repacked contiguously.

Denso layout (see ROUTING.md): table = dummy root, L8 (8 tree roots + 25878
OD-pair "corridor" frames), L6, L4, L2. Each L6 frame's extended data frame
type 2 lists, for every L6 region k, the L8 corridor frame used between them.
A corridor is kept only if BOTH of its L6 endpoints are kept.

usage: region_trim.py IN.KWI OUT.KWI --box N S W E [--keep-tree]
"""
import os, sys, pathlib  # noqa: E401  kiwi-tools path bootstrap: makes every src/<area>/ importable, sets KIWI_WORK
_REPO = next(p for p in pathlib.Path(__file__).resolve().parents if (p / "pyproject.toml").is_file())
sys.path[:0] = [str(d) for d in sorted((_REPO / "src").iterdir()) if d.is_dir() and str(d) not in sys.path]
os.environ.setdefault("KIWI_WORK", str(_REPO.parent))  # work folder: inputs and outputs live outside the repo
import argparse, struct, sys, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from kiwi_route import Region, u2

def inter(r, box):
    n, s, w, e = box
    return r['top'] is not None and not (r['bot'] > n or r['top'] < s or r['right'] < w or r['left'] > e)

def corridor_matrix(R):
    """L6 index -> list of L8 corridor region numbers (ext data type 2)."""
    li6 = [i for i, L in enumerate(R.levels) if L['level'] == 6][0]
    M = {}
    for i, r in enumerate(R.by_level(li6)):
        F = R.frame(r)
        for o, s in F.ext:
            if o and F.b[o+14] == 2:
                b = F.b[o+16:o+s]; n = u2(b, 2)
                M[i] = [u2(b, 4+2*k) for k in range(n)]
    return li6, M

def plan(R, box, keep_tree=False, corridors=True):
    li8 = [i for i, L in enumerate(R.levels) if L['level'] == 8][0]
    li6, M = corridor_matrix(R)
    n_roots = sum(1 for r in R.by_level(li8) if r['low0'] != 0xffff)
    keep = set()
    for r in R.regions:
        if r['off'] is None: continue
        corridor = r['li'] == li8 and r['num'] >= n_roots
        if corridor: continue
        if keep_tree or inter(r, box): keep.add(r['tbl_index'])
    kept6 = [i for i, r in enumerate(R.by_level(li6)) if inter(r, box)]
    l8 = R.by_level(li8)
    for i in (kept6 if corridors else []):
        for k in kept6:
            c = M[i][k]
            if c != 0xffff and l8[c]['off'] is not None: keep.add(l8[c]['tbl_index'])
    return keep

def cut_dangling(R, r, data, keep):
    """Set the spec Link Delete Flag (adj-node bit 15, 10.7.1.1) on boundary links whose
    target region was dropped, so the router never follows them into a null region."""
    from kiwi_route import RPFrame
    F = RPFrame(data, R.levels[r['li']]); N = F.nodes()
    if N is None: return data, 0
    lvl_regions = {x['num']: x for x in R.regions if x['li'] == r['li']}
    lo = F.basic[0]['link'][0]; b = bytearray(data); n = 0
    base = R.levels[r['li']]['link_size']
    for nd in N['recs']:
        if not nd['boundary']: continue
        rsz = base + 2
        for k in range(nd['nlinks']):
            p = lo + nd['link_off'] * 2 + rsz * k
            reg = u2(b, p + 6)
            if reg != 0xffff and lvl_regions[reg]['tbl_index'] not in keep:
                b[p] |= 0x80; n += 1
    return bytes(b), n

def write(R, keep, out, cut=True):
    f = R.f
    f.seek(0); head = bytearray(f.read(R.tbl_off))
    f.seek(R.tbl_off); tbl = bytearray(f.read(len(R.regions) * 24))
    pos = (R.tbl_off + len(tbl) + 31) // 32 * 32
    order = sorted(keep, key=lambda t: R.regions[t]['off'])
    with open(out, 'wb') as o:
        o.write(head); o.write(b'\0' * len(tbl)); o.write(b'\0' * (pos - R.tbl_off - len(tbl)))
        for t in range(len(R.regions)):
            r = R.regions[t]; rs = R.levels[r['li']]['rec_size']
            if r['off'] is not None and t not in keep:
                struct.pack_into('>IH', tbl, t*24 + 18, 0xffffffff, 0)
        for t in order:
            r = R.regions[t]
            assert pos % 32 == 0 and r['size'] % 32 == 0
            sa, ls = pos // 2048, (pos % 2048) // 32
            struct.pack_into('>IH', tbl, t*24 + 18, (sa << 8) | ls, r['size'] // 32)
            f.seek(r['off']); data = f.read(r['size'])
            if cut:
                data, n = cut_dangling(R, r, data, keep); write.cut += n
            o.write(data); pos += r['size']
        o.seek(R.tbl_off); o.write(tbl)
    return pos
write.cut = 0

if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('inp'); ap.add_argument('out')
    ap.add_argument('--box', nargs=4, type=float, metavar=('N', 'S', 'W', 'E'), required=True)
    ap.add_argument('--keep-tree', action='store_true', help='keep every tree frame; trim corridors only')
    ap.add_argument('--dry-run', action='store_true')
    ap.add_argument('--no-corridors', action='store_true', help='drop all Denso OD corridor frames (A/B test)')
    ap.add_argument('--keep-dangling', action='store_true', help='do not flag links into dropped regions as deleted')
    a = ap.parse_args()
    R = Region(a.inp)
    keep = plan(R, a.box, a.keep_tree, not a.no_corridors)
    by = {}
    for t in keep:
        L = R.levels[R.regions[t]['li']]['level']; by.setdefault(L, [0, 0]); by[L][0] += 1; by[L][1] += R.regions[t]['size']
    for L, (n, s) in sorted(by.items(), reverse=True): print(f'level {L}: keep {n} frames, {s/1e6:.1f} MB')
    total = sum(R.regions[t]['size'] for t in keep) + R.tbl_off + len(R.regions) * 24
    print(f'estimated size {total/1e6:.1f} MB (was {os.path.getsize(a.inp)/1e6:.1f} MB)')
    if not a.dry_run: print('wrote', write(R, keep, a.out, not a.keep_dangling), 'bytes ->', a.out, f'({write.cut} dangling boundary links flagged deleted)')
