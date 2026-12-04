#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.13"
# dependencies = []
# ///
"""export_boxes_au.py FACTORY_ALLDATA OUTDIR [--bbox W,S,E,N] - parcel box lists for the national content builders.
Writes OUTDIR/au_boxes_L1-6.json and OUTDIR/au_boxes_L0.json (grid geometry only: level, key = factory parcel
file offset, anchor, unit, box). Default bbox = all of Australia as on the factory disc (112.0,-44.5,154.0,-9.0)."""
import os, sys, pathlib  # noqa: E401  kiwi-tools path bootstrap: makes every src/<area>/ importable, sets KIWI_WORK
_REPO = next(p for p in pathlib.Path(__file__).resolve().parents if (p / "pyproject.toml").is_file())
sys.path[:0] = [str(d) for d in sorted((_REPO / "src").iterdir()) if d.is_dir() and str(d) not in sys.path]
os.environ.setdefault("KIWI_WORK", str(_REPO.parent))  # work folder: inputs and outputs live outside the repo
import argparse, json
from kiwi_levels import Alldata, parcel_geometry

ap = argparse.ArgumentParser(); ap.add_argument('alldata'); ap.add_argument('out')
ap.add_argument('--bbox', default='112.0,-44.5,154.0,-9.0')
a = ap.parse_args()
W, S, E, N = (float(x) for x in a.bbox.split(','))
A = Alldata(a.alldata); os.makedirs(a.out, exist_ok=True)
for name, levels in (('au_boxes_L1-6.json', range(1, 7)), ('au_boxes_L0.json', [0])):
    ps = parcel_geometry(A, levels, (W, S, E, N))
    geo = [dict(level=p['level'], key=p['off'], anchor=p['anchor'], unit=p['unit'], box=p['box']) for p in ps]
    json.dump(geo, open(os.path.join(a.out, name), 'w'))
    print(name, len(geo))
