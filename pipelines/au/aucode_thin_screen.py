#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.13"
# dependencies = []
# ///
"""thin_screen.py NAMES_IN NAMES_OUT BOXES - give each zoom step about as many labels per car screen as
the factory (measured with screen_count.py on the factory ALLDATA: 5-6 per 800x480 screen at every step,
up to 8-12 at 26/51 km). Per level, every place label is a candidate for both scale flags: fine (0x8000)
labels are picked greedily by rank (city > town > suburb > hamlet, then ABS 2021 Census population) with a
minimum spacing of K x the fine step's scale distance; coarse (0x4000) with K x the coarse step's.
Road-name labels keep their own flags, at twice the place spacing (the factory shows almost none in cities), and never on top of a place label."""
import os, sys, pathlib  # noqa: E401  kiwi-tools path bootstrap: makes every src/<area>/ importable, sets KIWI_WORK
_REPO = next(p for p in pathlib.Path(__file__).resolve().parents if (p / "pyproject.toml").is_file())
sys.path[:0] = [str(d) for d in sorted((_REPO / "src").iterdir()) if d.is_dir() and str(d) not in sys.path]
os.environ.setdefault("KIWI_WORK", str(_REPO.parent))  # work folder: inputs and outputs live outside the repo
import sys, json, gzip, pickle, collections, math
K = float(__import__('os').environ.get('LABEL_K', '2.5'))
STEP = {1: (0.4, 0.8), 2: (1.6, 3.2), 3: (6.4, 13.0), 4: (26.0, 51.0), 5: (102.0, 204.0)}   # km per scale bar
N = json.load(gzip.open(sys.argv[1], 'rt'))
BOX = {b['key']: b for b in json.load(open(sys.argv[3]))}
ABS = pickle.load(open('place_rank_au.pkl', 'rb'))
byname = collections.defaultdict(list)
for p in pickle.load(open('places.pkl', 'rb')):
    pop = ABS[p['id']][1] if p['id'] in ABS else (p['pop'] or 0)
    byname[p['name'].upper()].append((p['lon'], p['lat'], p['rank'], pop))
def score(t, lon, lat):
    c = byname.get(t.upper())
    if not c: return (5, 0)
    lo, la, r, pop = min(c, key=lambda q: (q[0] - lon) ** 2 + (q[1] - lat) ** 2)
    return (r, -pop)
lab = collections.defaultdict(list)
for key, recs in N.items():
    b = BOX[int(key)]; L = b['level']
    if L not in STEP: continue
    (ax, ay), (ux, uy) = b['anchor'], b['unit']
    for i, (code, a1, x, y, t, ang) in enumerate(recs):
        lon, lat = ax + x * ux, ay + y * uy
        xy = (lon * 111.32 * math.cos(math.radians(lat)), lat * 110.57)
        lab[L].append((score(t, lon, lat) if code == 14 else (9, -len(t)), key, i, xy, a1, code))
def greedy(items, D, block=None):
    g = collections.defaultdict(list); kept = []
    near = lambda G, x, y, d: any((x - a) ** 2 + (y - b) ** 2 < d * d for dx in (-1, 0, 1) for dy in (-1, 0, 1)
                                  for a, b in G[(int(x // D) + dx, int(y // D) + dy)])
    for it in sorted(items):
        x, y = it[3]
        if near(g, x, y, D) or (block is not None and near(block, x, y, D / 2)): continue
        g[(int(x // D), int(y // D))].append((x, y)); kept.append(it)
    return kept, g
keep = collections.defaultdict(int); st = {}
for L, items in sorted(lab.items()):
    places = [it for it in items if it[5] == 14]
    for bit, km in zip((0x8000, 0x4000), STEP[L]):
        D = K * km
        kp, g = greedy(places, D)
        for it in kp: keep[(it[1], it[2])] |= bit
        kr, _ = greedy([it for it in items if it[5] != 14 and it[4] & bit], 2 * D, g)
        for it in kr: keep[(it[1], it[2])] |= bit
        st['L%d %s' % (L, 'fine' if bit == 0x8000 else 'coarse')] = (len(kp), len(kr))
out = {}
for key, recs in N.items():
    if BOX[int(key)]['level'] not in STEP: out[key] = recs; continue
    out[key] = [[code, (a1 & ~0xc000) | keep[(key, i)], x, y, t, ang]
                for i, (code, a1, x, y, t, ang) in enumerate(recs) if keep[(key, i)]]
print('K', K, 'kept (places, roads) per level/flag', st)
json.dump(out, gzip.open(sys.argv[2], 'wt'), separators=(',', ':'))
