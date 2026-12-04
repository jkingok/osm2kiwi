#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.13"
# dependencies = ["openpyxl>=3.1", "shapely==2.2.0"]
# ///
"""abs_au.py SAL_CSV LGA_CSV GEOG_XLSX -> place_rank_au.pkl {place id: (score, pop, km2)}
ABS 2021 Census G01 (CC BY 4.0), national. SAL names carry a state suffix when duplicated
("Richmond (Vic.)"); the OSM place's state comes from a coarse lon/lat classifier."""
import os, sys, pathlib  # noqa: E401  kiwi-tools path bootstrap: makes every src/<area>/ importable, sets KIWI_WORK
_REPO = next(p for p in pathlib.Path(__file__).resolve().parents if (p / "pyproject.toml").is_file())
sys.path[:0] = [str(d) for d in sorted((_REPO / "src").iterdir()) if d.is_dir() and str(d) not in sys.path]
os.environ.setdefault("KIWI_WORK", str(_REPO.parent))  # work folder: inputs and outputs live outside the repo
import csv, openpyxl, pickle, re, sys, collections
from shapely.geometry import Point, Polygon
geo = {}
wb = openpyxl.load_workbook(sys.argv[3], read_only=True)
for r in wb['2021_ASGS_Non_ABS_Structures'].iter_rows(min_row=2, values_only=True):
    if r[0] in ('SAL', 'LGA'): geo[str(r[1])] = (r[0], r[3], float(r[4] or 0))
ST = {'1': 'NSW', '2': 'VIC', '3': 'QLD', '4': 'SA', '5': 'WA', '6': 'TAS', '7': 'NT', '8': 'ACT', '9': 'OT'}
def base(n): return re.sub(r'\s*\([^)]*\)\s*$', '', n).upper().strip()
sal = collections.defaultdict(list)
for r in csv.DictReader(open(sys.argv[1])):
    c = r['SAL_CODE_2021']; k, name, km2 = geo[c[3:]] if c[3:] in geo else geo[c]
    sal[base(name)].append((ST[c[3]], int(r['Tot_P_P']), km2, name))
VIC = Polygon([(141, -34), (141, -39.3), (150.2, -39.3), (149.98, -37.5), (148.2, -36.8), (147, -36.0),
               (144.5, -35.9), (143.3, -35.2), (142.3, -34.5)])
def state(lon, lat):
    if lon < 129: return 'WA'
    if lat < -39.4: return 'TAS'
    if 148.76 < lon < 149.40 and -35.92 < lat < -35.12: return 'ACT'
    if lon < 138: return 'NT' if lat > -26 else 'SA'
    if lon < 141: return 'QLD' if lat > -26 else 'SA'
    if VIC.contains(Point(lon, lat)): return 'VIC'
    if lat > (-29.0 if lon < 151.5 else -28.2): return 'QLD'
    return 'NSW'
score = lambda p, a: (p / a if a else 0) * min(1.0, p / 1000.0)
places = pickle.load(open('places.pkl', 'rb'))
out, st = {}, collections.Counter()
for p in places:
    c = sal.get(p['name'].upper().strip())
    if not c: st['unmatched %s' % p['place']] += 1; continue
    s = state(p['lon'], p['lat']); m = [x for x in c if x[0] == s]
    if not m: st['state miss'] += 1; continue
    _, pop, km2, nm = m[0]
    out[p['id']] = (score(pop, km2), pop, km2); st['matched'] += 1
print(dict(st))
pickle.dump(out, open('place_rank_au.pkl', 'wb'))
for nm in ('Richmond', 'Fitzroy', 'Parramatta', 'Footscray', 'Scarborough'):
    print(nm, [(p['lon'], p['lat'], out.get(p['id'])) for p in places if p['name'] == nm][:4])
