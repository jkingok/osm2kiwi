#!/usr/bin/env python3
"""region_lookup.py REGION.KWI OUT.tsv - parcel-region lookup from our OSM REGION
(skips corridor regions: level 8 with low0 == 0xFFFF). Verbatim from the routing recipe (step 3)."""
import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
from kiwi_route import Region
R = Region(sys.argv[1])
out = 'level_code\tregion\tnorth\tsouth\twest\teast\tparent_region\thas_data\n'
for r in R.regions[1:]:
    if r['level'] == 8 and r['low0'] == 0xffff: continue
    out += f"{r['level']}\t{r['num']}\t{r['top']:.6f}\t{r['bot']:.6f}\t{r['left']:.6f}\t{r['right']:.6f}\t{r['up']}\t{int(r['off'] is not None)}\n"
open(sys.argv[2], 'w').write(out)
