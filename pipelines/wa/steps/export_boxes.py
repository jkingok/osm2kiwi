#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.13"
# dependencies = []
# ///
"""export_boxes.py FACTORY_ALLDATA OUTDIR - parcel box lists for the OSM content builders.
Writes OUTDIR/wa_boxes_L1-6.json and OUTDIR/wa_boxes_L0.json (grid geometry only: level,
key = factory parcel file offset, anchor, unit, box). Verbatim from the display recipe (M1)."""
import os, sys, pathlib  # noqa: E401  kiwi-tools path bootstrap: makes every src/<area>/ importable, sets KIWI_WORK
_REPO = next(p for p in pathlib.Path(__file__).resolve().parents if (p / "pyproject.toml").is_file())
sys.path[:0] = [str(d) for d in sorted((_REPO / "src").iterdir()) if d.is_dir() and str(d) not in sys.path]
os.environ.setdefault("KIWI_WORK", str(_REPO.parent))  # work folder: inputs and outputs live outside the repo
import json, sys, os
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
from kiwi_levels import Alldata, parcel_geometry
WA = (112.5, -35.5, 129.0, -13.5)
A = Alldata(sys.argv[1]); out = sys.argv[2]
ps = parcel_geometry(A, range(1, 7), WA)
geo = [dict(level=p['level'], key=p['off'], anchor=p['anchor'], unit=p['unit'], box=p['box']) for p in ps]
json.dump(geo, open(os.path.join(out, 'wa_boxes_L1-6.json'), 'w'))
ps = parcel_geometry(A, [0], WA)
geo = [dict(level=0, key=p['off'], anchor=p['anchor'], unit=p['unit'], box=p['box']) for p in ps]
json.dump(geo, open(os.path.join(out, 'wa_boxes_L0.json'), 'w'))
