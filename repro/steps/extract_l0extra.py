#!/usr/bin/env python3
"""Extra level-0/1 features: buildings (areas), railways and waterway lines. -> l0extra.pkl"""
import osmium, sys, pickle
from shapely import wkb as swkb
from shapely.geometry import LineString
fab = osmium.geom.WKBFactory()
bld = []; rail = []; ww = []
class H(osmium.SimpleHandler):
    def way(self, w):
        t = w.tags
        if t.get('railway') in ('rail', 'light_rail', 'narrow_gauge') and t.get('service') is None:
            try: rail.append(LineString([(n.lon, n.lat) for n in w.nodes]))
            except Exception: pass
        elif t.get('waterway') in ('river', 'stream', 'canal', 'drain'):
            try: ww.append((t.get('waterway'), LineString([(n.lon, n.lat) for n in w.nodes])))
            except Exception: pass
    def area(self, a):
        if a.tags.get('building') and a.tags.get('building') != 'no':
            try:
                g = swkb.loads(fab.create_multipolygon(a), hex=True)
                bld.append(g if g.is_valid else g.buffer(0))
            except Exception: pass
H().apply_file(sys.argv[1], locations=True, idx='flex_mem')
pickle.dump(dict(buildings=bld, rail=rail, waterways=ww), open('l0extra.pkl', 'wb'))
print('buildings', len(bld), 'rail', len(rail), 'waterways', len(ww))
