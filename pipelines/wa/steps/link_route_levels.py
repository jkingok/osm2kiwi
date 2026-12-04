#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.13"
# dependencies = ["osmium==4.3.2"]
# ///
"""link_route_levels.py PBF OUT.tsv - top route level of every REGION link range.
Verbatim from the routing recipe (step 4)."""
import os, sys, pathlib  # noqa: E401  kiwi-tools path bootstrap: makes every src/<area>/ importable, sets KIWI_WORK
_REPO = next(p for p in pathlib.Path(__file__).resolve().parents if (p / "pyproject.toml").is_file())
sys.path[:0] = [str(d) for d in sorted((_REPO / "src").iterdir()) if d.is_dir() and str(d) not in sys.path]
os.environ.setdefault("KIWI_WORK", str(_REPO.parent))  # work folder: inputs and outputs live outside the repo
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
