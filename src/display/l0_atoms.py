#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.13"
# dependencies = []
# ///
"""l0_atoms.py ALLDATA.KWI OUT.pkl - the level-0 parcels ("tiles") of a disc ALLDATA as atoms
for tile-aligned REGION regions (osm_region.py --tile-atoms): list of dict(off, box, road,
nreg), one per unique parcel (integrated parcels once, divided sub-parcels each), box =
(lon0, lat0, lon1, lat1) of the parcel (an integrated parcel's box is the union of its slots)."""
import os, sys, pathlib  # noqa: E401  kiwi-tools path bootstrap: makes every src/<area>/ importable, sets KIWI_WORK
_REPO = next(p for p in pathlib.Path(__file__).resolve().parents if (p / "pyproject.toml").is_file())
sys.path[:0] = [str(d) for d in sorted((_REPO / "src").iterdir()) if d.is_dir() and str(d) not in sys.path]
os.environ.setdefault("KIWI_WORK", str(_REPO.parent))  # work folder: inputs and outputs live outside the repo
import sys, pickle, os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from kiwi_levels import Alldata, U2, U4

def main(src, out):
    A = Alldata(src); by = {}
    for p in A.parcels({0}):
        b = A.slot_box(p); o = p['off']
        if o in by:
            x = by[o]['box']; by[o]['box'] = (min(x[0], b[0]), min(x[1], b[1]), max(x[2], b[2]), max(x[3], b[3]))
            by[o]['slots'].append(b); continue
        h = A.read(o, 64); nreg = U2(h, 34)
        fm = 36 + 4 * nreg; ro = U4(A.read(o + fm, 4), 0)
        by[o] = dict(off=o, box=b, slots=[b], road=ro != 0xffffffff, nreg=nreg)
    atoms = sorted(by.values(), key=lambda a: a['off'])
    pickle.dump(atoms, open(out, 'wb'))
    print('%d L0 parcels, %d with a road frame' % (len(atoms), sum(a['road'] for a in atoms)))

if __name__ == '__main__':
    main(*sys.argv[1:3])
