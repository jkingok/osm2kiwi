#!/usr/bin/env python3
"""link_route_levels.py PBF OUT.tsv - top route level of every REGION link range.
Verbatim from the routing recipe (step 4)."""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
pbf, out = sys.argv[1], sys.argv[2]
sys.argv = ['x']
import osm_region as O
LV, ll, n = O.build(pbf)
with open(out, 'w') as f:
    f.write('link_id_from\tlink_id_to\ttop_level_code\n')
    for l in sorted(LV[0]['links'], key=lambda l: l['A']):
        f.write(f"{l['A']}\t{l['B']}\t{O.LEVEL_CODES[l['top']]}\n")
