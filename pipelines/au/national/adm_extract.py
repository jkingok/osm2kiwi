#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.13"
# dependencies = ["osmium==4.3.2", "shapely==2.2.0"]
# ///
"""adm_extract.py PBF OUT.pkl - WA localities (boundary=administrative admin_level=10) as shapely polygons."""
import os, sys, pathlib  # noqa: E401  kiwi-tools path bootstrap: makes every src/<area>/ importable, sets KIWI_WORK
_REPO = next(p for p in pathlib.Path(__file__).resolve().parents if (p / "pyproject.toml").is_file())
sys.path[:0] = [str(d) for d in sorted((_REPO / "src").iterdir()) if d.is_dir() and str(d) not in sys.path]
os.environ.setdefault("KIWI_WORK", str(_REPO.parent))  # work folder: inputs and outputs live outside the repo
import sys, pickle, osmium, collections
from shapely import wkb
from shapely.geometry import shape
F = osmium.geom.WKBFactory()
class H(osmium.SimpleHandler):
    def __init__(s): super().__init__(); s.out = []; s.lv = collections.Counter()
    def area(s, a):
        t = a.tags
        if t.get('boundary') != 'administrative': return
        s.lv[t.get('admin_level')] += 1
        if t.get('admin_level') not in ('9', '10') or 'name' not in t: return
        try: g = wkb.loads(F.create_multipolygon(a), hex=True)
        except Exception: return
        s.out.append((t.get('admin_level'), t['name'], g))
h = H(); h.apply_file(sys.argv[1], locations=True, idx='flex_mem')
print(h.lv, len(h.out))
pickle.dump(h.out, open(sys.argv[2], 'wb'))
