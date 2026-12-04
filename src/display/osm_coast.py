#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.13"
# dependencies = ["osmium==4.3.2", "shapely==2.2.0"]
# ///
"""osm_coast.py - OSM natural=coastline -> WA land polygon (wa_land.pkl).
Usage: osm_coast.py WA.osm.pbf features.pkl"""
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

# --- assemble WA land polygon (run after the merge above) -------------------------------
# The mainland coastline in the Geofabrik WA extract is one open line (land on the left,
# counter-clockwise) from the NT side (~129.05E,-14.9) to the SA side (~129.17E,-31.7):
# close it east of 129E, union with island rings, then clip to the OSM WA state relation
# (which itself extends 3 nm offshore, so it cannot be used as land directly).
if __name__ == '__main__' and len(sys.argv) > 2:
    from shapely.geometry import Polygon
    from shapely.ops import unary_union
    feats = pickle.load(open(sys.argv[2], 'rb'))      # features.pkl from osm_extract_display.py
    o = max(opn, key=lambda g: g.length); pts = list(o.coords)
    main = Polygon(pts + [(130.5, pts[-1][1]), (130.5, pts[0][1])]).buffer(0)
    isl = [Polygon(r.coords).buffer(0) for r in closed]
    wa = unary_union([main] + isl).intersection(feats['state'][0]['geom'])
    pickle.dump(wa, open('wa_land.pkl', 'wb'))
    print('wa_land.pkl written')
