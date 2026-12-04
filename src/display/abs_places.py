"""abs_places.py - PLACE_RANK from ABS 2021 Census G01 (CC BY 4.0) + LGA label points.
Score = persons/km2 x min(1, persons/1000) (density, damped for near-empty localities).
Writes place_rank_abs.pkl {OSM place name: (score, pop, km2)} and lga_places.pkl."""
import os, sys, pathlib  # noqa: E401  kiwi-tools path bootstrap: makes every src/<area>/ importable, sets KIWI_WORK
_REPO = next(p for p in pathlib.Path(__file__).resolve().parents if (p / "pyproject.toml").is_file())
sys.path[:0] = [str(d) for d in sorted((_REPO / "src").iterdir()) if d.is_dir() and str(d) not in sys.path]
os.environ.setdefault("KIWI_WORK", str(_REPO.parent))  # work folder: inputs and outputs live outside the repo
import pickle, re, collections
A = pickle.load(open('abs_rank.pkl', 'rb'))
places = pickle.load(open('places.pkl', 'rb'))
score = lambda p, a, d: d * min(1.0, p / 1000.0)
rank, miss = {}, []
for p in places:
    v = A['SAL'].get(p['name'].upper().strip())
    if v: rank[p['name']] = (score(*v[:3]), v[0], v[1])
    elif p['place'] in ('suburb', 'locality', 'town', 'village'): miss.append(p['name'])
print('matched', len(rank), 'unmatched', len(miss), miss[:25])
towns = {p['name'].upper() for p in places if p['rank'] <= 1}   # the town label already names it
lga, lmiss, dup = [], [], []
for name, g in pickle.load(open('lga.pkl', 'rb')):
    short = re.sub(r'^(City|Shire|Town) of (the )?', '', name).strip()
    v = A['LGA'].get(short.upper()) or A['LGA'].get(short.upper().replace('-', ' '))
    if not v: lmiss.append(name); continue
    if short.upper() in towns: dup.append(short); continue
    pt = g.representative_point()
    lga.append({'id': -len(lga) - 1, 'place': 'lga', 'rank': 1, 'name': short, 'pop': v[0],
                'km2': v[1], 'lon': pt.x, 'lat': pt.y})
    rank[short] = max(rank.get(short, (0,)), (score(*v[:3]), v[0], v[1]))
print('lga', len(lga), 'unmatched', lmiss, 'same name as a town (skipped)', len(dup), dup[:12])
pickle.dump(rank, open('place_rank_abs.pkl', 'wb')); pickle.dump(lga, open('lga_places.pkl', 'wb'))
