import os, sys, pathlib  # noqa: E401  kiwi-tools path bootstrap: makes every src/<area>/ importable, sets KIWI_WORK
_REPO = next(p for p in pathlib.Path(__file__).resolve().parents if (p / "pyproject.toml").is_file())
sys.path[:0] = [str(d) for d in sorted((_REPO / "src").iterdir()) if d.is_dir() and str(d) not in sys.path]
os.environ.setdefault("KIWI_WORK", str(_REPO.parent))  # work folder: inputs and outputs live outside the repo
# Run in the osm/ work dir, after coast.py and extract.py
# (needs coast.pkl + features.pkl). Writes wa_land.pkl. Verbatim from the build session.
import pickle
from shapely.geometry import Polygon, LineString, Point
from shapely.ops import unary_union
c=pickle.load(open('coast.pkl','rb')); f=pickle.load(open('features.pkl','rb'))
o=c['open'][0]; pts=list(o.coords)
main=Polygon(pts+[(130.5,pts[-1][1]),(130.5,pts[0][1])])
if not main.is_valid: main=main.buffer(0)
print('main valid',main.is_valid,main.area)
isl=[]
for r in c['closed']:
    p=Polygon(r.coords)
    if not p.is_valid: p=p.buffer(0)
    isl.append(p)
land=unary_union([main]+isl)
state=f['state'][0]['geom']
wa=land.intersection(state)
print('WA land parts',len(wa.geoms) if hasattr(wa,'geoms') else 1)
for name,pt in [('Mandurah town',(115.73,-32.53)),('ocean off Mandurah',(115.68,-32.53)),('Peel inlet',(115.73,-32.6)),('Rottnest',(115.5,-32.0)),('Perth',(115.86,-31.95)),('Indian Ocean',(114,-30))]:
    print(name, wa.contains(Point(pt)))
pickle.dump(wa,open('wa_land.pkl','wb'))
