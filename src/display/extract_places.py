#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.13"
# dependencies = ["osmium==4.3.2"]
# ///
"""OSM place nodes (city/town/village/suburb/locality/hamlet) for KIWI name frames."""
import os, sys, pathlib  # noqa: E401  kiwi-tools path bootstrap: makes every src/<area>/ importable, sets KIWI_WORK
_REPO = next(p for p in pathlib.Path(__file__).resolve().parents if (p / "pyproject.toml").is_file())
sys.path[:0] = [str(d) for d in sorted((_REPO / "src").iterdir()) if d.is_dir() and str(d) not in sys.path]
os.environ.setdefault("KIWI_WORK", str(_REPO.parent))  # work folder: inputs and outputs live outside the repo
import osmium, pickle, sys
RANK = {'city':0,'town':1,'suburb':2,'village':2,'hamlet':3,'locality':3,'island':3,'neighbourhood':4}
out=[]
class H(osmium.SimpleHandler):
    def node(self, n):
        p = n.tags.get('place')
        if p in RANK and n.tags.get('name'):
            pop = n.tags.get('population','')
            try: pop = int(pop.replace(',',''))
            except ValueError: pop = 0
            out.append(dict(id=n.id, place=p, rank=RANK[p], name=n.tags['name'], pop=pop,
                            lon=n.location.lon, lat=n.location.lat))
H().apply_file(sys.argv[1])
pickle.dump(out, open('places.pkl','wb'))
from collections import Counter
print(len(out), Counter(o['place'] for o in out))
