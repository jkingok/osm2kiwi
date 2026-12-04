import os, sys, pathlib  # noqa: E401  kiwi-tools path bootstrap: makes every src/<area>/ importable, sets KIWI_WORK
_REPO = next(p for p in pathlib.Path(__file__).resolve().parents if (p / "pyproject.toml").is_file())
sys.path[:0] = [str(d) for d in sorted((_REPO / "src").iterdir()) if d.is_dir() and str(d) not in sys.path]
os.environ.setdefault("KIWI_WORK", str(_REPO.parent))  # work folder: inputs and outputs live outside the repo
# AU land + interstate borders -> wa_land.pkl (name kept so osm_levels reads it) and au_border.pkl
import pickle
from shapely.geometry import Polygon
from shapely.ops import unary_union
c=pickle.load(open('coast.pkl','rb')); f=pickle.load(open('features.pkl','rb'))
print('closed',len(c['closed']),'open',len(c['open']))
for g in sorted(c['open'],key=lambda g:-g.length)[:5]: print(' open %.2f %s %s'%(g.length,g.coords[0],g.coords[-1]))
polys=[]
for r in c['closed']:
    p=Polygon(r.coords); polys.append(p if p.is_valid else p.buffer(0))
land=unary_union(polys)
states=[s['geom'] for s in f['state']]
print('states',len(states),[s['name'] for s in f['state']])
au=unary_union(states)
land=land.intersection(au)
bl=[]
for i in range(len(states)):
    for j in range(i+1,len(states)):
        x=states[i].boundary.intersection(states[j].boundary)
        if not x.is_empty: bl.append(x)
border=unary_union(bl)
print('land area',land.area,'border len',border.length)
pickle.dump(land,open('wa_land.pkl','wb')); pickle.dump(dict(state=au,border=border),open('au_border.pkl','wb'))
pickle.dump([(s['name'].upper(), s['geom']) for s in f['state']], open('states.pkl','wb'))   # osm_l0_roads: A=SUBURB, STATE NAME
