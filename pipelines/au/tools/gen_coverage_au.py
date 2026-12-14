#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.13"
# dependencies = ["numpy==2.5.3"]
# ///
"""gen_coverage_wa.py - WA coverage splash bitmaps for every COVERAGE/*.BMP, watermarked with the file's path.

Deterministic (no clock, no randomness, no system fonts: a 5x7 bitmap font is embedded below),
stdlib + numpy only. Inputs:
  * REF.iso      - the factory disc, or a disc parameters folder (src/disc/disc_params.py) that holds its
                   COVERAGE pictures: ONLY each BMP's header + palette are reused, so every output has
                   exactly the factory file's size, dimensions, bit depth, palette and trailing bytes;
                   all pixels are newly drawn.
  * LEVELS.json.gz - our OSM display content for levels 3-6 (build/display/lv3456.json.gz) and
  * BOXES.json   - its parcel boxes (build/display/wa_boxes_L1-6.json). Level-3 parcels are drawn:
                   state land 0x0132, sea/lake/river 0x0121-0x0123, roads display class 3 and 5.
Page 1 (AUC*) = all of WA. Page 2 (NZC*) = Perth-Peel inset. Day/night style from the path
(_D / _N) or, for root files, the factory image's brightness; colours are picked from the
colours the factory image itself uses, so day/night palettes stay valid.

  python3 gen_coverage_wa.py REF.iso LEVELS.json.gz BOXES.json OUTDIR [--tag "WA OSM 261127"]
        [--credits --version R26_V02 --date 2026-11-29]   page 2 (NZC*) = credits page instead of the Perth inset
        [--mrwa]                                            credits also name Main Roads WA (its data was merged in)
        [--watermark]                                       old behaviour: print the file path on every page
"""
import os, sys, pathlib  # noqa: E401  kiwi-tools path bootstrap: makes every src/<area>/ importable, sets KIWI_WORK
_REPO = next(p for p in pathlib.Path(__file__).resolve().parents if (p / "pyproject.toml").is_file())
sys.path[:0] = [str(d) for d in sorted((_REPO / "src").iterdir()) if d.is_dir() and str(d) not in sys.path]
os.environ.setdefault("KIWI_WORK", str(_REPO.parent))  # work folder: inputs and outputs live outside the repo
import sys, os, json, gzip, struct, math
import numpy as np
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..', 'kiwi-tools'))
from iso_read import ISO

FONT = {  # 5x7, rows top->bottom, 5 bits each (MSB = left)
 'A':"01110 10001 10001 11111 10001 10001 10001", 'B':"11110 10001 10001 11110 10001 10001 11110",
 'C':"01110 10001 10000 10000 10000 10001 01110", 'D':"11110 10001 10001 10001 10001 10001 11110",
 'E':"11111 10000 10000 11110 10000 10000 11111", 'F':"11111 10000 10000 11110 10000 10000 10000",
 'G':"01110 10001 10000 10111 10001 10001 01111", 'H':"10001 10001 10001 11111 10001 10001 10001",
 'I':"01110 00100 00100 00100 00100 00100 01110", 'J':"00111 00010 00010 00010 00010 10010 01100",
 'K':"10001 10010 10100 11000 10100 10010 10001", 'L':"10000 10000 10000 10000 10000 10000 11111",
 'M':"10001 11011 10101 10101 10001 10001 10001", 'N':"10001 10001 11001 10101 10011 10001 10001",
 'O':"01110 10001 10001 10001 10001 10001 01110", 'P':"11110 10001 10001 11110 10000 10000 10000",
 'Q':"01110 10001 10001 10001 10101 10010 01101", 'R':"11110 10001 10001 11110 10100 10010 10001",
 'S':"01111 10000 10000 01110 00001 00001 11110", 'T':"11111 00100 00100 00100 00100 00100 00100",
 'U':"10001 10001 10001 10001 10001 10001 01110", 'V':"10001 10001 10001 10001 10001 01010 00100",
 'W':"10001 10001 10001 10101 10101 10101 01010", 'X':"10001 10001 01010 00100 01010 10001 10001",
 'Y':"10001 10001 01010 00100 00100 00100 00100", 'Z':"11111 00001 00010 00100 01000 10000 11111",
 '0':"01110 10001 10011 10101 11001 10001 01110", '1':"00100 01100 00100 00100 00100 00100 01110",
 '2':"01110 10001 00001 00010 00100 01000 11111", '3':"11111 00010 00100 00010 00001 10001 01110",
 '4':"00010 00110 01010 10010 11111 00010 00010", '5':"11111 10000 11110 00001 00001 10001 01110",
 '6':"00110 01000 10000 11110 10001 10001 01110", '7':"11111 00001 00010 00100 01000 01000 01000",
 '8':"01110 10001 10001 01110 10001 10001 01110", '9':"01110 10001 10001 01111 00001 00010 01100",
 '_':"00000 00000 00000 00000 00000 00000 11111", '/':"00001 00001 00010 00100 01000 10000 10000",
 '.':"00000 00000 00000 00000 00000 01100 01100", '-':"00000 00000 00000 11111 00000 00000 00000",
 ' ':"00000 00000 00000 00000 00000 00000 00000", ':':"00000 01100 01100 00000 01100 01100 00000",
 '(':"00010 00100 01000 01000 01000 00100 00010", ')':"01000 00100 00010 00010 00010 00100 01000",
}
FONT[','] = "00000 00000 00000 00000 01100 00100 01000"
GLYPH = {c: np.array([[int(b) for b in row] for row in s.split()], bool) for c, s in FONT.items()}

def text(canvas, x, y, s, scale, color):
    for ch in s.upper():
        g = GLYPH.get(ch, GLYPH[' '])
        g = np.kron(g, np.ones((scale, scale), bool))
        h, w = g.shape; H, W = canvas.shape[:2]
        if x + w > W: break
        canvas[y:y + h, x:x + w][g] = color
        x += 6 * scale

def fill_poly(mask, rings):
    """Even-odd scanline fill of rings (lists of (x,y) pixel floats) into a bool mask."""
    H, W = mask.shape; edges = []
    for r in rings:
        for (x0, y0), (x1, y1) in zip(r, r[1:] + r[:1]):
            if y0 != y1: edges.append((x0, y0, x1, y1))
    if not edges: return
    e = np.array(edges, float)
    ylo = max(0, int(math.floor(min(e[:, 1].min(), e[:, 3].min()))))
    yhi = min(H - 1, int(math.ceil(max(e[:, 1].max(), e[:, 3].max()))))
    for yy in range(ylo, yhi + 1):
        yc = yy + 0.5
        sel = ((e[:, 1] <= yc) & (e[:, 3] > yc)) | ((e[:, 3] <= yc) & (e[:, 1] > yc))
        if not sel.any(): continue
        s = e[sel]; xs = np.sort(s[:, 0] + (yc - s[:, 1]) * (s[:, 2] - s[:, 0]) / (s[:, 3] - s[:, 1]))
        for a, b in zip(xs[0::2], xs[1::2]):
            ia, ib = max(0, int(math.ceil(a - 0.5))), min(W - 1, int(math.floor(b - 0.5)))
            if ib >= ia: mask[yy, ia:ib + 1] ^= True

def draw_line(mask, pts, width=1):
    H, W = mask.shape
    for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
        n = int(max(abs(x1 - x0), abs(y1 - y0)) * 2) + 1
        xs = np.rint(np.linspace(x0, x1, n)).astype(int); ys = np.rint(np.linspace(y0, y1, n)).astype(int)
        for dx in range(width):
            for dy in range(width):
                ok = (xs + dx >= 0) & (xs + dx < W) & (ys + dy >= 0) & (ys + dy < H)
                mask[ys[ok] + dy, xs[ok] + dx] = True

def load_geo(levels, boxes):
    d = json.load(gzip.open(levels)); bk = {(e["level"], e["key"]): e for e in json.load(open(boxes))}
    land, water, roads = [], [], []
    for x in d:
        if x["level"] != 3: continue
        e = bk[(3, x["key"])]; ax, ay = e["anchor"]; ux, uy = e["unit"]
        g = lambda p: (ax + ((p[0] >> 13) * 4096 + (p[0] & 0x1fff)) * ux, ay + ((p[1] >> 13) * 4096 + (p[1] & 0x1fff)) * uy)
        for slot, typ, shape, rings in x["bg"]:
            rr = [[g(p) for p in r] for r in rings]
            if typ == 0x0132 and shape == 8: land.append(rr)
            elif typ in (0x0121, 0x0122, 0x0123) and shape == 8: water.append(rr)
        for code, _, pts in x["roads"]:
            if code in (3, 5): roads.append((code, [g(p) for p in pts]))
    return land, water, roads

STYLE = {  # wanted RGB; each is snapped to the nearest colour the factory image uses
    "day":   {"sea": (150, 190, 230), "land": (238, 232, 205), "water": (150, 190, 230), "road3": (200, 40, 40),
              "road5": (230, 140, 40), "frame": (60, 60, 60), "banner": (0, 0, 0), "text": (255, 255, 255), "text2": (255, 220, 0)},
    "night": {"sea": (10, 20, 45), "land": (55, 60, 65), "water": (10, 20, 45), "road3": (240, 170, 40),
              "road5": (200, 200, 200), "frame": (150, 150, 150), "banner": (0, 0, 0), "text": (255, 255, 255), "text2": (255, 220, 0)},
}
PAGES = {"AUC": ("AUSTRALIA", (112.5, -44.0, 154.2, -10.0)),
         "NZC": ("PERTH - PEEL", (115.45, -32.95, 116.35, -31.55))}

def parse_bmp(b):
    off = struct.unpack_from("<I", b, 10)[0]; w, h = struct.unpack_from("<ii", b, 18); bpp = struct.unpack_from("<H", b, 28)[0]
    hdr = struct.unpack_from("<I", b, 14)[0]; ncol = struct.unpack_from("<I", b, 46)[0] or (1 << bpp)
    pal = np.frombuffer(b[14 + hdr:14 + hdr + 4 * ncol], np.uint8).reshape(-1, 4)[:, [2, 1, 0]].astype(int)
    stride = ((w * bpp + 31) // 32) * 4
    raw = np.frombuffer(b[off:off + stride * abs(h)], np.uint8).reshape(abs(h), stride)
    if bpp == 8: idx = raw[:, :w]
    else: idx = np.stack([raw >> 4, raw & 15], 2).reshape(abs(h), -1)[:, :w]
    if h > 0: idx = idx[::-1]
    return off, w, abs(h), h > 0, bpp, pal, stride, idx

def encode(b, off, w, h, bottom_up, bpp, stride, idx):
    rows = idx[::-1] if bottom_up else idx
    if bpp == 4:
        rr = rows if w % 2 == 0 else np.pad(rows, ((0, 0), (0, 1)))
        rows = (rr[:, 0::2] << 4 | rr[:, 1::2]).astype(np.uint8)
    out = np.zeros((h, stride), np.uint8); out[:, :rows.shape[1]] = rows
    data = out.tobytes()
    return b[:off] + data + b[off + len(data):]      # header, palette and any trailing bytes kept

CREDITS = [
    ("MAP DATA", "text2"),
    ("(C) OPENSTREETMAP CONTRIBUTORS", "text"),
    ("ODBL - OPENSTREETMAP.ORG/COPYRIGHT", "text"),
    ("", "text"),
    ("ADDRESSES: G-NAF (C) GEOSCAPE AUSTRALIA", "text"),
    ("CC BY 4.0", "text"),
    ("LOCALITIES: ABS CC BY 4.0", "text"),
    ("", "text"),
    ("NOT AN OFFICIAL TOYOTA OR DENSO PRODUCT", "text2"),
]
if "--mrwa" in sys.argv:   # Main Roads WA layers merged into the map (build_all.sh USE_MRWA=1): credit them too
    CREDITS[7:7] = [("ROADS, SPEED, NAMES: MAIN ROADS WA", "text"), ("CC BY 4.0", "text")]

def render_credits(b, version, date):
    """Page 2: credits printed into the bitmap. Top-right quarter kept clear: the head unit overlays its
    'Detailed map coverage' label there."""
    off, w, h, bu, bpp, pal, stride, fidx = parse_bmp(b)
    used = sorted(set(np.unique(fidx).tolist()) & set(range(len(pal))))
    night = pal[np.clip(fidx, 0, len(pal) - 1)].mean() < 100 if fidx.size else False
    st = STYLE["night" if night else "day"]
    want = {"bg": (0, 0, 0) if night else (255, 255, 255), "text": (255, 255, 255) if night else (0, 0, 0),
            "text2": (255, 220, 0) if night else (180, 30, 30), "frame": st["frame"]}
    pick = {k: min(used, key=lambda i: sum((pal[i][c] - v[c]) ** 2 for c in range(3))) for k, v in want.items()}
    img = np.full((h, w), pick["bg"], np.uint8)
    img[0, :] = img[-1, :] = img[:, 0] = img[:, -1] = pick["frame"]
    scale = 2 if w >= 600 else 1; lh = 10 * scale
    y = h // 5 + 4 * scale                       # start below the overlay band
    x = 8 * scale
    for line, col in CREDITS + [("", "text"), ("MAP " + version + "  BUILT " + date, "text2")]:
        if y + 7 * scale >= h - 2: break
        if line: text(img, x, y, line, scale, pick[col])
        y += lh
    return encode(b, off, w, h, bu, bpp, stride, img)

def render(path, b, geo, tag):
    off, w, h, bu, bpp, pal, stride, fidx = parse_bmp(b)
    used = sorted(set(np.unique(fidx).tolist()) & set(range(len(pal))))
    up = path.upper(); name = os.path.basename(up)
    night = ("_N/" in up) or (not ("_D/" in up) and fidx.size and (pal[np.clip(fidx, 0, len(pal) - 1)].mean() < 100))
    st = STYLE["night" if night else "day"]
    pick = {k: min(used, key=lambda i: sum((pal[i][c] - v[c]) ** 2 for c in range(3))) for k, v in st.items()}
    title, (x0, y0, x1, y1) = PAGES["NZC" if name.startswith("NZC") else "AUC"]
    scale = 2 if w >= 600 else 1; bh = 9 * 2 * scale + 6 * scale
    img = np.full((h, w), pick["sea"], np.uint8)
    mh = h - bh; k = math.cos(math.radians((y0 + y1) / 2))
    sx = (w - 8) / ((x1 - x0) * k); sy = (mh - 8) / (y1 - y0); s = min(sx, sy)
    ox = (w - (x1 - x0) * k * s) / 2; oy = (mh - (y1 - y0) * s) / 2
    P = lambda p: (ox + (p[0] - x0) * k * s, oy + (y1 - p[1]) * s)
    land, water, roads = geo
    for poly, key in ((land, "land"), (water, "water")):
        for rings in poly:
            m = np.zeros((h, w), bool); fill_poly(m, [[P(p) for p in r] for r in rings]); img[m] = pick[key]
    for code in (5, 3):
        m = np.zeros((h, w), bool)
        for c, pts in roads:
            if c == code: draw_line(m, [P(p) for p in pts], width=scale)
        img[m] = pick["road%d" % code]
    img[mh:] = pick["banner"]; img[0, :] = img[-1, :] = img[:, 0] = img[:, -1] = pick["frame"]
    if WATERMARK:
        text(img, 4 * scale, mh + 3 * scale, path.upper(), scale, pick["text"])
        text(img, 4 * scale, mh + 3 * scale + 9 * scale, f"{title}  {'NIGHT' if night else 'DAY'}  {w}X{h} {bpp}BPP  {tag}", scale, pick["text2"])
    else:
        text(img, 4 * scale, mh + 3 * scale, title, scale, pick["text"])
        text(img, 4 * scale, mh + 3 * scale + 9 * scale, tag, scale, pick["text2"])
    return encode(b, off, w, h, bu, bpp, stride, img)

WATERMARK = "--watermark" in sys.argv
CREDITS_PAGE = "--credits" in sys.argv
VERSION = sys.argv[sys.argv.index("--version") + 1] if "--version" in sys.argv else "R26"
DATE = sys.argv[sys.argv.index("--date") + 1] if "--date" in sys.argv else "UNDATED"

def coverage_pictures(ref):
    """(disc path, bytes) of each /COVERAGE/ picture: from a factory disc image, or from a disc parameters folder
    (src/disc/disc_params.py), which keeps them under the same paths."""
    if os.path.isdir(ref):
        root = os.path.join(ref, "COVERAGE")
        for d, _, fs in sorted(os.walk(root)):
            for f in sorted(fs):
                if f.upper().endswith(".BMP"):
                    p = os.path.join(d, f)
                    yield "/" + os.path.relpath(p, ref).replace(os.sep, "/"), open(p, "rb").read()
        return
    iso = ISO(ref)
    for path, size, isdir in iso.walk():
        if isdir or not path.upper().startswith("/COVERAGE/") or not path.upper().endswith(".BMP"): continue
        yield path, iso.extract(*iso.find(path))

def main():
    ref, levels, boxes, outdir = sys.argv[1:5]
    tag = sys.argv[sys.argv.index("--tag") + 1] if "--tag" in sys.argv else "OSM WA"
    geo = load_geo(levels, boxes); n = 0
    print(f"geometry: {len(geo[0])} land, {len(geo[1])} water, {len(geo[2])} roads (level 3)")
    for path, b in coverage_pictures(ref):
        # ISO 8.3 names: TOYOTA~1/~2 -> use the long (UDF/Joliet) names for output + watermark
        long = path.replace("TOYOTA~1", "TOYOTA_EGA").replace("TOYOTA~2", "TOYOTA_VGA")
        if CREDITS_PAGE and os.path.basename(long).upper().startswith("NZC"):
            out = render_credits(b, VERSION, DATE)
        else:
            out = render(long.lstrip("/"), b, geo, tag)
        assert len(out) == len(b)
        dst = os.path.join(outdir, long.lstrip("/")); os.makedirs(os.path.dirname(dst), exist_ok=True)
        open(dst, "wb").write(out); n += 1
    print(f"wrote {n} BMPs under {outdir}")
main()
