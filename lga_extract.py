"""lga_extract.py PBF OUT.pkl - WA LGAs (admin_level=6) as (name, polygon)."""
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
