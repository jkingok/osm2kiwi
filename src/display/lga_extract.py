#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.13"
# dependencies = ["osmium==4.3.2", "shapely==2.2.0"]
# ///
"""lga_extract.py PBF OUT.pkl - WA LGAs (admin_level=6) as (name, polygon)."""
import os, sys, pathlib  # noqa: E401  kiwi-tools path bootstrap: makes every src/<area>/ importable, sets KIWI_WORK
_REPO = next(p for p in pathlib.Path(__file__).resolve().parents if (p / "pyproject.toml").is_file())
sys.path[:0] = [str(d) for d in sorted((_REPO / "src").iterdir()) if d.is_dir() and str(d) not in sys.path]
os.environ.setdefault("KIWI_WORK", str(_REPO.parent))  # work folder: inputs and outputs live outside the repo
import sys, pickle, osmium
from shapely import wkb
F = osmium.geom.WKBFactory()
class H(osmium.SimpleHandler):
    def __init__(s): super().__init__(); s.out = []
    def area(s, a):
        t = a.tags
        if t.get('boundary') != 'administrative' or t.get('admin_level') != '6' or 'name' not in t: return
        try: g = wkb.loads(F.create_multipolygon(a), hex=True)
        except Exception: return
        s.out.append((t['name'], g))
h = H(); h.apply_file(sys.argv[1], locations=True, idx='flex_mem')
print(len(h.out)); pickle.dump(h.out, open(sys.argv[2], 'wb'))
