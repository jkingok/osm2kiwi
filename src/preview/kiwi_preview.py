#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.13"
# dependencies = ["pillow>=11.0"]
# ///
"""kiwi_preview.py - render one level of an ALLDATA to PNG by walking the hierarchy and
decoding road MultiLinks (abs points + int8 delta runs) and background records.
Independent read-back of what kiwi_build_levels.py wrote (or of any disc parcel)."""
import os, sys, pathlib  # noqa: E401  kiwi-tools path bootstrap: makes every src/<area>/ importable, sets KIWI_WORK
_REPO = next(p for p in pathlib.Path(__file__).resolve().parents if (p / "pyproject.toml").is_file())
sys.path[:0] = [str(d) for d in sorted((_REPO / "src").iterdir()) if d.is_dir() and str(d) not in sys.path]
os.environ.setdefault("KIWI_WORK", str(_REPO.parent))  # work folder: inputs and outputs live outside the repo
import struct, sys
from PIL import Image, ImageDraw
from kiwi_levels import Alldata, parcel_geometry, U2, U4

def dec(v): return (v >> 13) * 4096 + (v & 0x1fff)

def frames(d):
    nreg = U2(d, 34); fm = 36 + 4 * nreg; out = []
    for k in range(3):
        a = U4(d, fm + 6 * k); out.append(None if a == 0xffffffff else (a * 2, U2(d, fm + 6 * k + 4) * 2))
    return out

def roads(d, fr):
    o, sz = fr; out = []
    if d[o + 4] != 16: return out          # 16 display-class records (header 72 or 84 B)
    for i in range(16):
        off, cnt = U2(d, o + 8 + 4 * i), U2(d, o + 10 + 4 * i) & 0xfff
        if off == 0xffff or not cnt: continue
        p = o + off * 2 + 2
        for _ in range(cnt):
            mg = U4(d, p); size = ((mg >> 16) & 0xfff) * 2; hs = (mg & 0xff) * 2; shp = U2(d, p + 6) * 2
            q = p + hs; e = q + shp; pts = []
            while q + 6 <= e:
                n = U2(d, q) & 0xff; x, y = dec(U2(d, q + 2)), dec(U2(d, q + 4)); q += 6
                pts.append((x, y))
                for k in range(n):
                    dx, dy = struct.unpack_from('>bb', d, q); q += 2; x += dx; y += dy; pts.append((x, y))
            out.append((15 - i, pts)); p += size
    return out

def background(d, fr):
    o, sz = fr; out = []
    for s in range(32):
        eo, es = U2(d, o + 2 + 4 * s), U2(d, o + 4 + 4 * s)
        if eo == 0xffff or not es: continue
        u = o + eo * 2; nt = U2(d, u)
        for t in range(nt):
            to, tc = U2(d, u + 2 + 4 * t), U2(d, u + 4 + 4 * t); g = u + to * 2
            for _ in range(tc & 0xfff):
                rs = U2(d, g) * 2; sc = U2(d, g + 2); typ = U2(d, g + 4); fl = U2(d, g + 6)
                q = g + 8 + (2 if fl & 0x1000 else 0) + (2 if fl & 0x800 else 0)
                x, y = dec(U2(d, q)), dec(U2(d, q + 2)); q += 4; m = 1 << (fl & 7); pts = [(x, y)]
                for k in range(sc & 0x7ff):
                    dx, dy = struct.unpack_from('>bb', d, q); q += 2; x += dx * m; y += dy * m; pts.append((x, y))
                out.append((s, typ, tc >> 12, pts)); g += rs
    return out

def names(d, fr):
    """Name frame -> [(code, attr1, x, y, text, angle|None)]."""
    o, sz = fr; out = []
    for i in range(16):
        off, cnt = U2(d, o + 2 + 4 * i), U2(d, o + 4 + 4 * i)
        if off == 0xffff or not cnt: continue
        p = o + off * 2
        for _ in range(cnt):
            s = U2(d, p) * 2; a1 = U2(d, p + 2); lin = (a1 >> 8) & 0xf == 5
            x, y = dec(U2(d, p + 8)), dec(U2(d, p + 10))
            h = 16 if lin else 14
            t = d[p + h: p + s].rstrip(b'\0').decode('latin-1')
            out.append((15 - i, a1, x, y, t, (U2(d, p + 12) & 0x1ff) if lin else None)); p += s
    return out

COL = {0x7300: (170, 215, 160), 0x0121: (150, 190, 235), 0x0122: (120, 170, 230), 0x0123: (110, 160, 220),
       0x0132: (245, 240, 225), 0x0210: (200, 80, 60), 0x7018: (230, 210, 120)}
RCOL = {3: (200, 40, 40), 4: (210, 80, 40), 5: (230, 140, 30), 6: (220, 190, 40), 7: (120, 120, 120),
        8: (150, 150, 150), 11: (180, 180, 180), 13: (200, 200, 200), 15: (40, 80, 200)}

def render(path, level, bbox, out, W=1400):
    A = Alldata(path)
    lon0, lat0, lon1, lat1 = bbox
    H = int(W * (lat1 - lat0) / (lon1 - lon0) * 1.18)
    im = Image.new('RGB', (W, H), (200, 220, 245)); dr = ImageDraw.Draw(im)
    px = lambda lon, lat: ((lon - lon0) / (lon1 - lon0) * W, (lat1 - lat) / (lat1 - lat0) * H)
    n = 0; nr = 0
    geos = parcel_geometry(A, [level], bbox)
    layers = []; labels = []; nn = 0
    for P in geos:
        d = A.read(P['off'], P['size']); fr = frames(d)
        (ax, ay), (ux, uy) = P['anchor'], P['unit']
        tr = lambda pts: [px(ax + x * ux, ay + y * uy) for x, y in pts]
        if fr[1]:
            for s, typ, shape, pts in background(d, fr[1]):
                layers.append((0 if typ == 0x0132 else 1 if shape == 8 else 2, typ, shape, tr(pts)))
        if fr[0]:
            for code, pts in roads(d, fr[0]):
                layers.append((3 + (15 - code) / 100, code, 'road', tr(pts))); nr += 1
        if fr[2]:
            for code, a1, x, y, t, ang in names(d, fr[2]):
                labels.append((code, a1, px(ax + x * ux, ay + y * uy), t)); nn += 1
        dr.rectangle([*px(P['box'][0], P['box'][3]), *px(P['box'][2], P['box'][1])], outline=(255, 255, 255))
        n += 1
    for z, typ, shape, pts in sorted(layers, key=lambda l: l[0]):
        if len(pts) < 2: continue
        if shape == 'road': dr.line(pts, fill=RCOL.get(typ, (0, 0, 0)), width=2 if typ <= 5 else 1)
        elif shape == 8 and len(pts) >= 3: dr.polygon(pts, fill=COL.get(typ, (180, 180, 180)))
        else: dr.line(pts, fill=COL.get(typ, (100, 100, 100)), width=1)
    for code, a1, (x, y), t in labels:
        if code == 14:
            dr.ellipse([x - 2, y - 2, x + 2, y + 2], fill=(0, 0, 0))
            dr.text((x + 4, y - 6), t, fill=(0, 0, 0) if a1 & 0x4000 else (80, 80, 80))
        else:
            dr.text((x, y), t.title(), fill=(120, 30, 30))
    dr.text((8, 8), 'L%d  %d parcels  %d MultiLinks  %d names  %s' % (level, n, nr, nn, path.split('/')[-1]), fill=(0, 0, 0))
    im.save(out); print(out, n, 'parcels', nr, 'multilinks')

if __name__ == '__main__':
    render(sys.argv[1], int(sys.argv[2]), tuple(float(x) for x in sys.argv[3].split(',')), sys.argv[4])
