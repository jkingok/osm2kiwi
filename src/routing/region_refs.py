#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.13"
# dependencies = []
# ///
"""region_refs.py IN.KWI OUT.KWI --tiles tile_regions.tsv --lookup region_lookup.tsv
Rewrite only the route-planning region references (spec 7.1.1 (12)-(13), header fields 13-14)
of every main-map parcel in a disc ALLDATA, for a re-cut REGION.KWI. Frames are copied byte
for byte; only the header region list (and so the frame offsets after it) changes.

  level 0: a parcel with a road frame names exactly one level-2 region, the one its tile was
           assigned to (osm_region.py --tile-atoms --tile-regions-out). A parcel without a road
           frame keeps no region unless it had one and its tile has a region (factory: both kinds).
  level 1-6: the regions of the parcel's route level overlapping its box, as kiwi_build_levels.py
           does (factory upper levels list several).
Rewritten parcels are appended to a copy of IN and every slot is repointed; then run
kiwi_compact.py OUT DISC.KWI --keep-min-off <size of IN> to lay out the disc file.
Self-check: re-assembling each parcel with its OLD region list must give its original bytes."""
import os, sys, pathlib  # noqa: E401  kiwi-tools path bootstrap: makes every src/<area>/ importable, sets KIWI_WORK
_REPO = next(p for p in pathlib.Path(__file__).resolve().parents if (p / "pyproject.toml").is_file())
sys.path[:0] = [str(d) for d in sorted((_REPO / "src").iterdir()) if d.is_dir() and str(d) not in sys.path]
os.environ.setdefault("KIWI_WORK", str(_REPO.parent))  # work folder: inputs and outputs live outside the repo
import sys, os, struct, argparse, collections
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from kiwi_levels import Alldata, U2, U4, parcel_geometry
from kiwi_build_levels import parcel, load_regions, regions_for

P4 = lambda v: struct.pack('>I', v)
P2 = lambda v: struct.pack('>H', v)


def dsa_of(off):
    assert off % 32 == 0
    return ((off // 2048) << 8) | ((off % 2048) // 32)


def split(d):
    """-> (old region list [(code, n)], [road, bg, name] frame bytes or b'')."""
    nreg = U2(d, 34)
    regs = [(U2(d, 36 + 4 * i) >> 10, U2(d, 38 + 4 * i)) for i in range(nreg)]
    fm = 36 + 4 * nreg
    assert U2(d, 0) * 2 == fm + 36, 'header size'
    frames = []
    for k in range(6):
        o, s = U4(d, fm + 6 * k), U2(d, fm + 6 * k + 4) * 2
        if k >= 3:
            assert o == 0xffffffff, 'unexpected frame %d' % k
            continue
        frames.append(b'' if o == 0xffffffff else bytes(d[o * 2:o * 2 + s]))
    return regs, frames


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('inp'); ap.add_argument('out')
    ap.add_argument('--tiles', required=True); ap.add_argument('--lookup', required=True)
    ap.add_argument('--atoms', help='l0_atoms.pkl: give a road-less level-0 parcel that had a region the region of the nearest tile')
    a = ap.parse_args()
    tiles = {int(x): int(y) for x, y in (l.split('\t') for l in open(a.tiles).read().split('\n')[1:] if l.strip())}
    R = load_regions(a.lookup)
    near = None
    if a.atoms:
        sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'kiwi-tools'))
        import region_tiles
        T = region_tiles.Atoms(a.atoms); idx = {x['off']: i for i, x in enumerate(T.atoms)}
        al = {idx[o]: r for o, r in tiles.items() if o in idx}
        near = lambda off: region_tiles.nearest_leaf(T, al, idx[off]) if off in idx else None
    A = Alldata(a.inp)
    geo = parcel_geometry(A, range(7))
    if not os.path.exists(a.out) or os.path.getsize(a.out) != os.path.getsize(a.inp):
        sys.exit('copy IN to OUT first (cp -c %s %s)' % (a.inp, a.out))
    f = open(a.out, 'r+b'); f.seek(0, 2); end = f.tell(); end += -end % 2048
    st = collections.Counter(); repoint = []
    for g in sorted(geo, key=lambda g: g['off']):
        d = A.read(g['off'], g['size'])
        old, (road, bg, name) = split(d)
        same = parcel(d, road, bg, name, old)
        if same != bytes(d[:len(same)]) or any(d[len(same):]):
            st['self-check FAILED'] += 1; continue
        lv = g['level']
        if lv == 0:
            t = tiles.get(g['off'])
            if road:
                new = [(2, t)] if t is not None else old[:1]
                if t is None: st['L0 road parcel without tile region (kept first old)'] += 1
            else:
                if old and t is None and near: t = near(g['off']); st['L0 road-less parcel: nearest tile region'] += 1
                new = [(2, t)] if (old and t is not None) else []
        else:
            new = regions_for(R, lv, g['box'])
        st['L%d parcels' % lv] += 1
        if new != old: st['L%d changed' % lv] += 1
        if lv == 0: st['L0 nreg %d -> %d' % (min(len(old), 3), len(new))] += 1
        pb = parcel(d, road, bg, name, new)
        f.seek(end); f.write(pb)
        for e in g['slots']: repoint.append((e, end, len(pb)))
        end += len(pb)
    for e, off, size in repoint:
        f.seek(e); f.write(P4(dsa_of(off)) + P2(size // 32))
    f.truncate(end + (-end % 2048)); f.close()
    for k in sorted(st): print('%-55s %d' % (k, st[k]))
    print('appended parcels end at', end, '; slots repointed', len(repoint))
    if st['self-check FAILED']: sys.exit('self-check failed')


if __name__ == '__main__':
    main()
