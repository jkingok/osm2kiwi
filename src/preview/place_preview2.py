#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.13"
# dependencies = ["pillow>=11.0", "shapely==2.2.0"]
# ///
"""place_preview2.py OLD NEW OUT.png BOXES LEVEL lon0,lat0,lon1,lat1 'title old' 'title new'"""
import os, sys, pathlib  # noqa: E401  kiwi-tools path bootstrap: makes every src/<area>/ importable, sets KIWI_WORK
_REPO = next(p for p in pathlib.Path(__file__).resolve().parents if (p / "pyproject.toml").is_file())
sys.path[:0] = [str(d) for d in sorted((_REPO / "src").iterdir()) if d.is_dir() and str(d) not in sys.path]
os.environ.setdefault("KIWI_WORK", str(_REPO.parent))  # work folder: inputs and outputs live outside the repo
import json, gzip, pickle, sys
from PIL import Image, ImageDraw, ImageFont
import osm_levels as OL
LV = int(sys.argv[5]); lon0, lat0, lon1, lat1 = map(float, sys.argv[6].split(','))
B = {str(b['key']): b for b in json.load(open(sys.argv[4])) if b['level'] == LV}
org = {k: {(i, j): ((sb.bounds[0], sb.bounds[1]) if sb is not None else (0, 0)) for i, j, sb in OL.subslots(b)} for k, b in B.items()}
def geo(k, x, y):
    b = B[k]; (ax, ay), (ux, uy) = b['anchor'], b['unit']; ox, oy = org[k].get((x >> 13, y >> 13), (0, 0))
    return ax + (ox + (x & 0x1fff)) * ux, ay + (oy + (y & 0x1fff)) * uy
LGA = {p['name'].upper() for p in pickle.load(open('lga_places.pkl', 'rb'))}
F = pickle.load(open('features.pkl', 'rb'))
W = 1000; H = int(W * (lat1 - lat0) / (lon1 - lon0) * 1.18)
px = lambda lon, lat: ((lon - lon0) / (lon1 - lon0) * W, (lat1 - lat) / (lat1 - lat0) * H)
RC = {3: ((200, 40, 40), 3), 5: ((215, 110, 40), 2), 6: ((220, 180, 40), 1)}
font = ImageFont.truetype('DejaVuSans.ttf', 12); bold = ImageFont.truetype('DejaVuSans-Bold.ttf', 12); big = ImageFont.truetype('DejaVuSans-Bold.ttf', 18)
roads = [r for r in F['roads'] if r['code'] in RC and any(lon0 < p[0] < lon1 and lat0 < p[1] < lat1 for p in r['c'][::5] + r['c'][-1:])]
panels = []
for f, title, newp in ((sys.argv[1], sys.argv[7], False), (sys.argv[2], sys.argv[8], True)):
    im = Image.new('RGB', (W, H), (245, 243, 236)); d = ImageDraw.Draw(im)
    for r in roads:
        col, w = RC[r['code']]; d.line([px(*p) for p in r['c']], fill=col, width=w)
    N = json.load(gzip.open(f, 'rt')); n = 0
    for k, v in N.items():
        if k not in B: continue
        for code, a1, x, y, t, ang in v:
            if code != 14 or a1 & 0x4000 and not a1 & 0x8000: continue
            lon, lat = geo(k, x, y)
            if not (lon0 < lon < lon1 and lat0 < lat < lat1): continue
            X, Y = px(lon, lat); n += 1; lga = newp and LV == 3 and t in LGA
            d.ellipse((X - 2, Y - 2, X + 2, Y + 2), fill=(0, 0, 0))
            d.text((X + 4, Y - 7), t.title(), fill=(150, 30, 120) if lga else (0, 0, 0), font=bold if lga else font, stroke_width=2, stroke_fill=(255, 255, 255))
    d.rectangle((0, 0, W, 30), fill=(255, 255, 255)); d.text((8, 5), '%s (%d labels in view)' % (title, n), fill=(0, 0, 0), font=big)
    panels.append(im)
out = Image.new('RGB', (W * 2 + 10, H), (255, 255, 255)); out.paste(panels[0], (0, 0)); out.paste(panels[1], (W + 10, 0))
out.save(sys.argv[3]); print(out.size)
