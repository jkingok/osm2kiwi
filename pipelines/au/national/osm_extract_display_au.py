#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.13"
# dependencies = ["osmium==4.3.2", "shapely==2.2.0"]
# ///
"""Extract OSM features for KIWI display levels (open data only).
Out: features.json  {roads:[...], areas:[...], ferries:[...]} in lon/lat (WGS84)."""
import os, sys, pathlib  # noqa: E401  kiwi-tools path bootstrap: makes every src/<area>/ importable, sets KIWI_WORK
_REPO = next(p for p in pathlib.Path(__file__).resolve().parents if (p / "pyproject.toml").is_file())
sys.path[:0] = [str(d) for d in sorted((_REPO / "src").iterdir()) if d.is_dir() and str(d) not in sys.path]
os.environ.setdefault("KIWI_WORK", str(_REPO.parent))  # work folder: inputs and outputs live outside the repo
import osmium, json, sys
from shapely import wkb as swkb
from shapely.geometry import mapping
CODE = {'motorway':3,'trunk':3,'primary':5,'secondary':6,'tertiary':7,
        'unclassified':8,'residential':8,'living_street':8,'road':8,
        'service':11,'track':13}
AU_STATES={'Western Australia','Northern Territory','South Australia','Queensland','New South Wales','Australian Capital Territory','Victoria','Tasmania'}
fab = osmium.geom.WKBFactory()
roads=[]; areas=[]; ferries=[]; state=[]
class H(osmium.SimpleHandler):
    def way(self, w):
        t = w.tags
        hw = t.get('highway')
        if hw:
            base = hw[:-5] if hw.endswith('_link') else hw
            code = CODE.get(base)
            if code is None: return
            if t.get('access') in ('private','no') and code<11: pass
            try: coords=[(round(n.lon,7),round(n.lat,7)) for n in w.nodes]
            except osmium.InvalidLocationError: return
            roads.append(dict(id=w.id, code=code, link=hw.endswith('_link'), hw=hw,
                              name=t.get('name',''), ref=t.get('ref',''),
                              nodes=[n.ref for n in w.nodes], c=coords))
        elif t.get('route')=='ferry':
            try: coords=[(round(n.lon,7),round(n.lat,7)) for n in w.nodes]
            except osmium.InvalidLocationError: return
            ferries.append(dict(id=w.id, name=t.get('name',''), c=coords))
    def area(self, a):
        t=a.tags; kind=None
        if t.get('natural')=='water' or t.get('landuse') in ('reservoir','basin') or t.get('waterway')=='riverbank':
            kind='water'
            if t.get('water') in ('river','canal','stream'): kind='river'
            if t.get('intermittent')=='yes' or t.get('seasonal')=='yes' or t.get('salt')=='yes': kind='lake' if kind=='water' else kind
        elif t.get('natural')=='wetland': kind='wetland'
        elif t.get('leisure') in ('park','nature_reserve','golf_course') or t.get('landuse') in ('forest','recreation_ground') or t.get('natural')=='wood' or t.get('boundary') in ('national_park','protected_area'):
            kind='park'
        elif t.get('boundary')=='administrative' and t.get('admin_level')=='4' and t.get('name') in AU_STATES:
            kind='state'
        if not kind: return
        try: g=swkb.loads(fab.create_multipolygon(a), hex=True)
        except Exception: return
        if not g.is_valid: g=g.buffer(0)
        rec=dict(id=a.orig_id(), from_way=a.from_way(), kind=kind, name=t.get('name',''), geom=g)
        (state if kind=='state' else areas).append(rec)
H().apply_file(sys.argv[1], locations=True, idx='flex_mem')
import pickle
pickle.dump(dict(roads=roads, ferries=ferries, areas=areas, state=state), open('features.pkl','wb'))
print('roads',len(roads),'ferries',len(ferries),'areas',len(areas),'state',len(state))
from collections import Counter
print(Counter(r['code'] for r in roads)); print(Counter(a['kind'] for a in areas))
