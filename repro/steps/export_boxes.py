#!/usr/bin/env python3
"""export_boxes.py FACTORY_ALLDATA OUTDIR - parcel box lists for the OSM content builders.
Writes OUTDIR/wa_boxes_L1-6.json and OUTDIR/wa_boxes_L0.json (grid geometry only: level,
key = factory parcel file offset, anchor, unit, box). Verbatim from the display recipe (M1)."""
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
