#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.13"
# dependencies = ["numpy==2.5.3", "osmium==4.3.2", "shapely==2.2.0"]
# ///
"""au_extra_links.py LINK_IDS.tsv OUT.pkl - non-routable display links (IDs from 3,000,001) computed once,
so osm_l0_roads_au.py need not hold features.pkl and the routable network in memory together."""
import os, sys, pathlib  # noqa: E401  kiwi-tools path bootstrap: makes every src/<area>/ importable, sets KIWI_WORK
_REPO = next(p for p in pathlib.Path(__file__).resolve().parents if (p / "pyproject.toml").is_file())
sys.path[:0] = [str(d) for d in sorted((_REPO / "src").iterdir()) if d.is_dir() and str(d) not in sys.path]
os.environ.setdefault("KIWI_WORK", str(_REPO.parent))  # work folder: inputs and outputs live outside the repo
import sys, pickle
import osm_l0_roads_au as L
ways = {int(l.split('\t')[1]) for l in list(open(sys.argv[1]))[1:]}
F = pickle.load(open('features.pkl', 'rb'))
ex = L.extra_links(F, ways, L.EXTRA_ID0)
print('extra links', len(ex), 'ids', ex[0]['id'], ex[-1]['id'])
pickle.dump(ex, open(sys.argv[2], 'wb'))
