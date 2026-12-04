#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.13"
# dependencies = ["osmium==4.3.2", "shapely==2.2.0"]
# ///
import os, sys, pathlib  # noqa: E401  kiwi-tools path bootstrap: makes every src/<area>/ importable, sets KIWI_WORK
_REPO = next(p for p in pathlib.Path(__file__).resolve().parents if (p / "pyproject.toml").is_file())
sys.path[:0] = [str(d) for d in sorted((_REPO / "src").iterdir()) if d.is_dir() and str(d) not in sys.path]
os.environ.setdefault("KIWI_WORK", str(_REPO.parent))  # work folder: inputs and outputs live outside the repo
import osmium, pickle, sys
from shapely.geometry import LineString, Polygon, MultiPolygon, box
from shapely.ops import linemerge, unary_union, polygonize
lines=[]
class H(osmium.SimpleHandler):
    def way(self,w):
        if w.tags.get('natural')=='coastline':
            try: lines.append(LineString([(n.lon,n.lat) for n in w.nodes]))
            except Exception: pass
H().apply_file(sys.argv[1], locations=True, idx='flex_mem')
m=linemerge(lines); geoms=list(m.geoms) if hasattr(m,'geoms') else [m]
closed=[g for g in geoms if g.is_ring]; opn=[g for g in geoms if not g.is_ring]
print('coast ways',len(lines),'merged',len(geoms),'closed',len(closed),'open',len(opn))
for g in sorted(opn,key=lambda g:-g.length)[:6]: print(' open len %.2f deg  start %s end %s'%(g.length,g.coords[0],g.coords[-1]))
pickle.dump(dict(closed=closed,open=opn),open('coast.pkl','wb'))
