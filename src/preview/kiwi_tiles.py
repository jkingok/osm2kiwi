#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.13"
# dependencies = ["pillow>=11.0"]
# ///
"""kiwi_tiles.py ALLDATA OUTDIR [--levels 2-6] [--bbox w,s,e,n] [--px 512]
Render every parcel of an ALLDATA to its own transparent PNG (exactly the parcel box, --px pixels per basic slot width, so integrated parcels get 2x/4x pixels) plus
OUTDIR/tiles.json for the nav mock: {"source", "levels": {"L": [{key, box, png, slots, divided,
bytes, frames, road_mls, bg_recs, names, flags}]}}. Same decoding as kiwi_preview.py; data stays local.
Levels 1-6 also get <key>_c.png (png_coarse): labels carrying the coarse scale flag 0x4000; png holds
the fine-flag (0x8000) labels. Car: 400 m L1 fine, 800 m L1 coarse, 1.6 km L2 fine, 3.2 km L2 coarse, ...
Flags: empty (no road/bg/name data), over_factory_max:<metric> (factory per-level frame maxima)."""
import os, sys, pathlib  # noqa: E401  kiwi-tools path bootstrap: makes every src/<area>/ importable, sets KIWI_WORK
_REPO = next(p for p in pathlib.Path(__file__).resolve().parents if (p / "pyproject.toml").is_file())
sys.path[:0] = [str(d) for d in sorted((_REPO / "src").iterdir()) if d.is_dir() and str(d) not in sys.path]
os.environ.setdefault("KIWI_WORK", str(_REPO.parent))  # work folder: inputs and outputs live outside the repo
import sys, os, json, hashlib, argparse
from PIL import Image, ImageDraw
from kiwi_levels import Alldata, parcel_geometry
from kiwi_preview import frames, background, roads, names, COL, RCOL
FMAX = {0: (122976, 111678, 20020, 15774), 1: (130176, 122198, 42442, 4858), 2: (130880, 129134, 104564, 3354),
        3: (130720, 119036, 92708, 2296), 4: (119264, 78600, 102452, 1746), 5: (39072, 38862, 38862, 154), 6: (7968, 7584, 7584, 238)}

def levels_arg(s):
    a, _, b = s.partition('-'); return list(range(int(a), int(b or a) + 1))

def tile(A, P, W, flag=None):
    b = P['box']; lon0, lat0, lon1, lat1 = b
    W = max(1, round(W * (lon1 - lon0) / (P['unit'][0] * 4096)))   # fixed px per degree within a level: 1x1 = W, 4x4 = 4W, 2x2 sub = W/2
    H = max(1, round(W * (lat1 - lat0) / (lon1 - lon0) * 1.18))
    im = Image.new('RGBA', (W, H), (0, 0, 0, 0)); dr = ImageDraw.Draw(im)
    px = lambda lon, lat: ((lon - lon0) / (lon1 - lon0) * W, (lat1 - lat) / (lat1 - lat0) * H)
    d = A.read(P['off'], P['size']); fr = frames(d)
    (ax, ay), (ux, uy) = P['anchor'], P['unit']
    tr = lambda pts: [px(ax + x * ux, ay + y * uy) for x, y in pts]
    layers, labels = [], []; nbg = nml = 0
    if fr[1]:
        for s, typ, shape, pts in background(d, fr[1]):
            layers.append((0 if typ == 0x0132 else 1 if shape == 8 else 2, typ, shape, tr(pts))); nbg += 1
    if fr[0]:
        for code, pts in roads(d, fr[0]):
            layers.append((3 + (15 - code) / 100, code, 'road', tr(pts))); nml += 1
    if fr[2]:
        for code, a1, x, y, t, ang in names(d, fr[2]):
            if flag is None or a1 & flag: labels.append((code, a1, px(ax + x * ux, ay + y * uy), t))
    for z, typ, shape, pts in sorted(layers, key=lambda l: l[0]):
        if len(pts) < 2: continue
        if shape == 'road': dr.line(pts, fill=RCOL.get(typ, (0, 0, 0)), width=2 if typ <= 5 else 1)
        elif shape == 8 and len(pts) >= 3: dr.polygon(pts, fill=COL.get(typ, (180, 180, 180)))
        else: dr.line(pts, fill=COL.get(typ, (100, 100, 100)), width=1)
    for code, a1, (x, y), t in labels:
        if code == 14:
            dr.ellipse([x - 2, y - 2, x + 2, y + 2], fill=(0, 0, 0)); dr.text((x + 4, y - 6), t, fill=(0, 0, 0))
        else: dr.text((x, y), t.title(), fill=(120, 30, 30))
    fs = [f[1] if f else 0 for f in fr[:3]]
    return im, dict(frames=dict(road=fs[0], bg=fs[1], name=fs[2]), road_mls=nml, bg_recs=nbg, names=len(labels))

def main():
    ap = argparse.ArgumentParser(); ap.add_argument('alldata'); ap.add_argument('outdir')
    ap.add_argument('--levels', default='2-6', type=levels_arg); ap.add_argument('--bbox'); ap.add_argument('--px', type=int, default=512)
    ap.add_argument('--id', default='TILES'); ap.add_argument('--base', default='')
    a = ap.parse_args(); A = Alldata(a.alldata)
    bbox = tuple(float(x) for x in a.bbox.split(',')) if a.bbox else None
    idx_path = os.path.join(a.outdir, 'tiles.json')
    idx = json.load(open(idx_path)) if os.path.exists(idx_path) else {}
    h = hashlib.sha256(); f = open(a.alldata, 'rb'); h.update(f.read(1 << 20)); f.seek(0, 2); h.update(str(f.tell()).encode())
    idx.update(id=a.id, base=a.base, source=os.path.abspath(a.alldata), source_fingerprint=h.hexdigest()[:16]); idx.setdefault('levels', {})
    for L in a.levels:
        os.makedirs(os.path.join(a.outdir, 'L%d' % L), exist_ok=True)
        ents = {e['key']: e for e in idx['levels'].get(str(L), [])}
        for P in parcel_geometry(A, [L], bbox):
            try:
                im, st = tile(A, P, a.px)
            except Exception as ex:
                ents[P['off']] = dict(key=P['off'], box=[round(x, 6) for x in P['box']], divided=P['divided'], bytes=P['size'],
                                      flags=['decode_error'], err=('%s: %s' % (type(ex).__name__, ex))[:120]); continue
            png = 'L%d/%d.png' % (L, P['off']); extra = {}
            if L >= 1:     # finer scale (flag 0x8000) -> png, coarser scale (0x4000) -> png_coarse
                im, st = tile(A, P, a.px, 0x8000); imc, stc = tile(A, P, a.px, 0x4000)
                pc = 'L%d/%d_c.png' % (L, P['off']); imc.save(os.path.join(a.outdir, pc))
                extra = dict(png_coarse=pc, names_fine=st['names'], names_coarse=stc['names'])
            im.save(os.path.join(a.outdir, png))
            flags = [] if any(st['frames'].values()) else ['empty']
            for m, v, lim in zip(('parcel', 'road', 'bg', 'name'), (P['size'], *st['frames'].values()), FMAX[L]):
                if v > lim: flags.append('over_factory_max:' + m)
            ents[P['off']] = dict(key=P['off'], box=[round(x, 6) for x in P['box']], png=png, divided=P['divided'], bytes=P['size'], flags=flags, **st, **extra)
        idx['levels'][str(L)] = sorted(ents.values(), key=lambda e: (e['box'][1], e['box'][0]))
        print('L%d %d tiles' % (L, len(ents)))
    json.dump(idx, open(idx_path, 'w'), indent=0)
    with open(os.path.join(a.outdir, 'tiles.js'), 'w') as f:
        f.write('window.KIWI_TILESETS = window.KIWI_TILESETS || []; window.KIWI_TILESETS.push(' + json.dumps(idx) + ');\n')

if __name__ == '__main__':
    main()
