#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.13"
# dependencies = []
# ///
"""kiwi_build_levels.py - encode OSM per-parcel content (osm_levels.py output) into KIWI
Main Map Data Frames for any level and splice them into an ALLDATA copy by relocation.

Encoding (validated against the R24 disc, spec ch.7):
  header   : original Main Map Distribution Header fields 1-14 kept (PID, location code,
             divided/integrated id, real-length, region refs = geographic/structural facts),
             frame mgmt rebuilt [road, background, name, ext x3] (6 x [offset u4 SWS][size u2 SWS]),
             adjacent-parcel info dropped (div/int id bit13 = 1 'no information').
  road     : Road Distribution Header (16 display classes, slot i = display class code 15-i),
             MultiLink = 14-B header + shape [flag=n][x][y] + n x (int8 dx, int8 dy) runs,
             one 8-B node record per absolute point (crossing refs invalid).
  bg       : 32 element slots; element unit = [n types][type unit hdrs][graphics records];
             record = [size][scale<<11|n][type][flags=mult n][x][y] + n x (int8 dx,dy)<<m.
  name     : null frame (names are a later step).
Coordinates are already parcel-grid encoded by osm_levels.py (integrated parcels carry the
basic-parcel index in bits 15-13)."""
import os, sys, pathlib  # noqa: E401  kiwi-tools path bootstrap: makes every src/<area>/ importable, sets KIWI_WORK
_REPO = next(p for p in pathlib.Path(__file__).resolve().parents if (p / "pyproject.toml").is_file())
sys.path[:0] = [str(d) for d in sorted((_REPO / "src").iterdir()) if d.is_dir() and str(d) not in sys.path]
os.environ.setdefault("KIWI_WORK", str(_REPO.parent))  # work folder: inputs and outputs live outside the repo
import struct, sys, json, gzip, os
from kiwi_levels import Alldata, parcel_geometry, pid_ll, U2, U4, dsa

P2 = lambda v: struct.pack('>H', v & 0xffff)
P4 = lambda v: struct.pack('>I', v & 0xffffffff)
NODE_START, NODE_MID, NODE_END = 0x41ffffff, 0x01ffffff, 0x81ffffff

def same_cell(a, b):
    return (a[0] >> 13) == (b[0] >> 13) and (a[1] >> 13) == (b[1] >> 13)

def shape_runs(pts):
    """Split a polyline into runs: absolute point + up to 255 int8 deltas."""
    runs = []; i = 0; n = len(pts)
    while i < n:
        start = pts[i]; deltas = []; j = i + 1; cur = start
        while j < n - 1 and len(deltas) < 255:      # last point always absolute (end node)
            dx = pts[j][0] - cur[0]; dy = pts[j][1] - cur[1]
            if not (-128 <= dx <= 127 and -128 <= dy <= 127) or not same_cell(cur, pts[j]): break
            deltas.append((dx, dy)); cur = pts[j]; j += 1
        runs.append((start, deltas))
        if j == n - 1 and i != n - 1:
            runs.append((pts[-1], [])); break
        if j == i + 1 and i == n - 1: break
        i = j
    return runs

def multilinks(pts, maxbytes=8000, attr=None):
    """Encode one polyline as 1+ MultiLink records (split if it would exceed the 12-bit size)."""
    out = []; runs = shape_runs(pts)
    chunk = []; size = 14
    def flush(chunk):
        shape = b''.join(P2(len(d)) + P2(p[0]) + P2(p[1]) + b''.join(struct.pack('>bb', *q) for q in d)
                         for p, d in chunk)
        nn = len(chunk)
        nodes = b''
        for k in range(nn):
            t = NODE_START if k == 0 else NODE_END if k == nn - 1 else NODE_MID
            nodes += P4(t) + P2(0x0001) + P2(0)
        body = shape + nodes
        hs = 14 if attr is None else 16
        total = hs + len(body)
        hdr = P4(((total // 2) << 16) | (hs // 2)) + P2(nn) + P2(len(shape) // 2) + P2(0) + P2(0) + P2(0)
        if attr is not None: hdr += P2(attr)
        return hdr + body
    for r in runs:
        rb = 6 + 2 * len(r[1]) + 8
        if chunk and size + rb > maxbytes:
            out.append(flush(chunk)); last = chunk[-1]
            # continue from the last absolute point so the line stays connected
            chunk = [(last[0], [])] if not last[1] else []
            size = 14 + 14 * len(chunk)
        chunk.append(r); size += rb
    if len(chunk) >= 2 or (chunk and chunk[0][1]): out.append(flush(chunk))
    return out

# MultiLink attribute road class (spec 32.2) per display class code, as the factory L1-L4
# MultiLinks carry it (no link IDs above level 0 yet)
ROAD_CLASS_OF_CODE = {3: 0, 4: 1, 5: 3, 6: 6, 7: 6, 8: 6, 11: 7, 12: 8, 13: 9, 15: 10}
# Level of Route Planning Data per main-map level (factory: L0/L1 -> 2, L2 -> 4, L3 -> 6, L4+ -> 8)
RP_CODE = {0: 2, 1: 2, 2: 4, 3: 6, 4: 8, 5: 8, 6: 8}

def load_regions(path):
    rows = [r.rstrip('\n').split('\t') for r in open(path)][1:]
    return [(int(r[0]), int(r[1]), float(r[2]), float(r[3]), float(r[4]), float(r[5])) for r in rows]

def regions_for(R, level, box):
    """Route-planning regions (spec 7.1.1 (12)) of the parcel's route level overlapping its box."""
    code = RP_CODE[level]
    return [(code, n) for c, n, N, S, W, E in R if c == code and not (box[2] < W or box[0] > E or box[3] < S or box[1] > N)]

def road_frame(roads, scale_flag, rp=0x8000):
    """Frame size is a u2 SWS field (< 128 KiB). If a dense parcel overflows, drop the least
    important display class (highest code) until it fits, and report it."""
    roads = [r for r in roads if len(r[2]) >= 2]
    while True:
        try:
            return _road_frame(roads, scale_flag, rp)
        except OverflowError:
            worst = max(c for c, _, _ in roads if c != 15)
            print('  road frame overflow: dropping display class code', worst)
            roads = [r for r in roads if r[0] != worst]

def _road_frame(roads, scale_flag, rp):
    by = {}
    for code, wid, pts in roads:
        if len(pts) < 2: continue
        by.setdefault(15 - code, []).extend(multilinks(pts, attr=ROAD_CLASS_OF_CODE.get(code, 6) << 12))
    if not by: return b''
    hdr = bytearray(P2(42) + P2(0xffff) + bytes([16, 3]) + P2(rp))
    recs = [(0xffff, 0)] * 16; data = bytearray()
    for slot in sorted(by):
        mls = by[slot][:4095]
        recs[slot] = ((84 + len(data)) // 2, len(mls))
        data += P2(scale_flag) + b''.join(mls)
    for o, c in recs: hdr += P2(o) + P2(c)
    for _ in range(3): hdr += P2(0xffff) + P2(0)
    assert len(hdr) == 84
    if 84 + len(data) >= 131072: raise OverflowError
    return bytes(hdr + data)

def gfx_record(pts, typecode, closed):
    pts = [p for k, p in enumerate(pts) if k == 0 or p != pts[k - 1]]
    while len(pts) - 1 > 2047: pts = pts[::2] + ([pts[-1]] if closed else [])
    if len(pts) < 2: return None
    for n in range(7):
        s = 1 << n; ok = True; deltas = []; px, py = pts[0]
        for x, y in pts[1:]:
            dx = round((x - px) / s); dy = round((y - py) / s)
            if not (-128 <= dx <= 127 and -128 <= dy <= 127): ok = False; break
            deltas.append((dx, dy)); px += dx * s; py += dy * s
        if ok: break
    else:
        return None
    body = P2(pts[0][0]) + P2(pts[0][1]) + b''.join(struct.pack('>bb', *d) for d in deltas)
    rest = P2((0b11111 << 11) | len(deltas)) + P2(typecode) + P2(n) + body
    if len(rest) % 2: rest += b'\0'
    return P2((2 + len(rest)) // 2) + rest

BG_MAX = 130000    # element offsets are u2 SWS from the frame top: keep the frame < 128 KiB

# Whole-parcel byte caps = 90% of the factory disc's largest parcel per level (factory 2900:
# L0 122,976 L1 130,176 L2 130,880 L3 130,720 L4 119,264 L5 39,072 L6 7,968). Disc 1 had
# parcels up to 237 KB and crashed the head unit on zoom-out. The background frame gets what
# the road and name frames leave (minus header/padding slack).
PARCEL_CAP = {0: 110000, 1: 117000, 2: 117000, 3: 117000, 4: 107000, 5: 35000, 6: 7168}

def bg_frame(elements, max_bytes=None):
    """elements: [[slot, type, shape, [pts,...]], ...] (several types per slot allowed).
    If the frame would overflow the 16-bit SWS offsets, the smallest optional records
    (parks, inland water; never land/sea) are dropped first."""
    enc = [(slot, typ, shape, [r for r in (gfx_record(p, typ, shape == 8) for p in polys) if r])
           for slot, typ, shape, polys in elements]
    total = 130 + sum(len(r) + 4 for _, _, _, rs in enc for r in rs)
    cap = BG_MAX if max_bytes is None else min(BG_MAX, max_bytes)
    if total > cap:
        opt = sorted((len(r), i, j) for i, (_, typ, _, rs) in enumerate(enc)
                     if typ not in (0x0132, 0x0121) for j, r in enumerate(rs))
        drop = set()
        for ln, i, j in opt:
            if total <= cap: break
            drop.add((i, j)); total -= ln
        enc = [(s, t, sh, [r for j, r in enumerate(rs) if (i, j) not in drop]) for i, (s, t, sh, rs) in enumerate(enc)]
    slots = {}
    for slot, typ, shape, recs in enc:
        for k in range(0, len(recs), 4095):
            slots.setdefault(slot, []).append((typ, shape, recs[k:k + 4095]))
    if not slots: return b''
    units = {}
    for slot, tlist in slots.items():
        nt = len(tlist); hdr_sws = 1 + 2 * nt
        hdr = bytearray(P2(nt)); body = bytearray()
        for typ, shape, recs in tlist:
            hdr += P2(hdr_sws + len(body) // 2) + P2((shape << 12) | len(recs))
            body += b''.join(recs)
        units[slot] = bytes(hdr + body)
    out = bytearray(P2(65)); body = bytearray(); off = 130
    for s in range(32):
        if s in units:
            out += P2((off + len(body)) // 2) + P2(len(units[s]) // 2); body += units[s]
        else:
            out += P2(0xffff) + P2(0)
    assert len(out) + len(body) < 131072 + 130, 'background frame exceeds SWS offset range'
    return bytes(out + body)

NAME_ATTR2 = {14: 0x0134, 2: 0x0213}   # disc values: place (barycentric) / road name (linear C)

def name_frame(names):
    """Name frame (spec 7.4): [33 SWS][16 x (offset D from frame top, count)], slot i = name
    class code 15-i, then the records. names: [[code, attr1, x, y, text, angle|None], ...].
    Place:  [size][attr1][attr2][0000][x][y][len] text   (14-byte head)
    Road:   [size][attr1][attr2][0000][x][y][0x1600|deg][len] text   (16-byte head)
    Text is Latin-1 uppercase, NUL-padded to a whole word (no terminator when even)."""
    by = {}
    for code, a1, x, y, txt, ang in names:
        t = txt.encode('latin-1', 'replace')[:120]
        if not t: continue
        t += b'\0' * (len(t) % 2)
        head = P2(a1) + P2(NAME_ATTR2.get(code, 0x0134)) + P2(0) + P2(x) + P2(y)
        if ang is not None: head += P2(0x1600 | (ang % 360))
        rec = head + P2(len(t) // 2) + t
        by.setdefault(code, []).append(P2((len(rec) + 2) // 2) + rec)
    if not by: return b''
    out = bytearray(P2(33)); body = bytearray(); off = 66
    for i in range(16):
        rs = by.get(15 - i)
        if rs:
            if off + len(body) >= 131072: break
            out += P2((off + len(body)) // 2) + P2(len(rs)); body += b''.join(rs)
        else:
            out += P2(0xffff) + P2(0)
    while len(out) < 66: out += P2(0xffff) + P2(0)
    fr = bytes(out + body)
    return fr + b'\0' * (-len(fr) % 32)

def parcel(orig, road, bg, name=b'', regions=None):
    """Assemble a parcel from an original header (fields 1-12) + route-planning region refs
    (fields 13-14: ours if given, else the original ones) + new frames."""
    nreg = U2(orig, 34); fm = 36 + 4 * nreg
    h = bytearray(orig[:fm])
    if regions is not None:
        h = h[:34] + P2(len(regions)) + b''.join(P2((c & 0x3f) << 10) + P2(n) for c, n in regions)
        fm = len(h)
    hsize = fm + 36
    h[0:2] = P2(hsize // 2)
    di = U2(h, 12) | 0x2000; h[12:14] = P2(di)          # no adjacent-parcel information
    h[28:32] = P4(0xffffffff); h[32:34] = P2(0)          # no route guidance frame
    frames = []; cur = hsize; body = bytearray()
    for fr in (road, bg, name):
        if fr:
            frames.append((cur // 2, len(fr) // 2)); body += fr; cur += len(fr)
        else:
            frames.append(None)
    for f in frames + [None, None, None]:
        h += (P4(f[0]) + P2(f[1])) if f else (P4(0xffffffff) + P2(0))
    out = bytes(h) + bytes(body)
    return out + b'\0' * (-len(out) % 32)

def main():
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument('base'); ap.add_argument('out'); ap.add_argument('content', nargs='+')
    ap.add_argument('--bbox', default='112.5,-35.5,129.0,-13.5')
    ap.add_argument('--regions', default=os.path.join(os.environ['KIWI_WORK'], 'build', 'routing', 'region_lookup.tsv'),
                    help='routing region_lookup.tsv (parcel header region refs); read at build time')
    ap.add_argument('--l0-roads', help='osm_l0_roads.py output(s) merged: routable road frames by key (L0, optionally L1-L4)')
    ap.add_argument('--append', action='store_true',
                    help='out is an earlier build of the same base: add more parcels to it')
    ap.add_argument('--names', action='append', default=[], help='osm_names.py output (by key)')
    ap.add_argument('--l0-from', help='ALLDATA whose rebuilt level-0 parcels to transplant')
    ap.add_argument('--l0-bbox', default='115.75,-32.5417,115.84375,-32.3958')
    ap.add_argument('--l0-min-off', type=int, default=591670304,
                    help='only transplant parcels stored past this offset (= ones the clean-room '
                         'build relocated; earlier bytes are KFE/TomTom output). Default = ALLDATA2 size')
    a = ap.parse_args()
    A = Alldata(a.base)
    bbox = tuple(float(x) for x in a.bbox.split(','))
    content = []
    for c in a.content: content += json.load(gzip.open(c, 'rt'))
    names = {}
    for n in a.names: names.update(json.load(gzip.open(n, 'rt')))
    R = load_regions(a.regions)
    l0roads = json.load(gzip.open(a.l0_roads, 'rt')) if a.l0_roads else {}
    import base64
    levels = sorted({r['level'] for r in content})
    geo = {p['off']: p for p in parcel_geometry(A, levels, bbox)}
    scale = {A.ordinal[L['num']]: ((1 << len(L['scales'])) - 1) << (16 - len(L['scales'])) for L in A.levels}
    if not a.append and (not os.path.exists(a.out) or os.path.getsize(a.out) != os.path.getsize(a.base)):
        sys.exit('copy base to out first (cp %s %s)' % (a.base, a.out))
    f = open(a.out, 'r+b'); f.seek(0, 2); end = f.tell()
    end += -end % 2048; stats = {}
    repoint = []      # (entry_offset, new_off, new_size)
    for r in content:
        g = geo.get(r['key'])
        if g is None: print('skip (no slot)', r['key']); continue
        orig = A.read(r['key'], 512)
        lv = r['level']; regs = regions_for(R, lv, g['box'])
        pre = l0roads.get(str(r['key'])) if l0roads else None
        if lv == 0 and l0roads or pre and pre['road']:
            # routable frames from osm_l0_roads.py (L0, and L1-L4 where a parcel fits with link IDs)
            rd = base64.b64decode(pre['road']) if pre else b''
            if pre: regs = [(pre.get('rp', 2), n) for n in pre['regions']]
        else:
            rd = road_frame(r['roads'], scale[lv], rp=RP_CODE[lv] << 10) if lv <= 4 else b''
        nm0 = name_frame(names.get(str(r['key']), []))
        if lv == 0 and l0roads:
            nm0 = base64.b64decode(pre['name']) if pre and pre.get('name') else b''
        bg = bg_frame(r['bg'], PARCEL_CAP[lv] - len(rd) - len(nm0) - 600)
        nm = name_frame(names.get(str(r['key']), []))
        if lv == 0 and l0roads:
            # osm_l0_roads writes the L0 name frame itself: its road frame's street address
            # records point into it (labels + hidden "A=SUBURB" / "1=ROAD" records)
            pre = l0roads.get(str(r['key']))
            nm = base64.b64decode(pre['name']) if pre and pre.get('name') else b''
        pb = parcel(orig, rd, bg, nm, regs)
        f.seek(end); f.write(pb)
        for e in g['slots']: repoint.append((e, end, len(pb)))
        s = stats.setdefault(r['level'], [0, 0, 0]); s[0] += 1; s[1] += len(pb); s[2] += len(r['roads']); s.append(len(names.get(str(r['key']), [])))
        end += len(pb)
    if a.l0_from:
        B = Alldata(a.l0_from); bb = tuple(float(x) for x in a.l0_bbox.split(','))
        # match by LL PID + divided/integrated id (the KFE-made ALLDATA2 family rewrites the
        # coverage edges, so its slot geometry differs; the PID mesh does not)
        src = {}
        for p in B.parcels({0}):
            if p['off'] < a.l0_min_off: continue
            h = B.read(p['off'], 14); ll = pid_ll(h[2:10])
            src[(round(ll[0], 5), round(ll[1], 5), U2(h, 12))] = p
        for p in parcel_geometry(A, [0], bb):
            h = A.read(p['off'], 14); ll = pid_ll(h[2:10])
            k = (round(ll[0], 5), round(ll[1], 5), U2(h, 12))
            q = src.get(k)
            if not q: continue
            d = B.read(q['off'], q['size']); nreg = U2(d, 34); fm = 36 + 4 * nreg
            fr = []
            for k2 in range(3):
                o = fm + 6 * k2; ad = U4(d, o)
                fr.append(b'' if ad == 0xffffffff else d[ad * 2: ad * 2 + U2(d, o + 4) * 2])
            pb = parcel(A.read(p['off'], 512), *fr)
            f.seek(end); f.write(pb)
            for e in p['slots']: repoint.append((e, end, len(pb)))
            s = stats.setdefault(0, [0, 0, 0]); s[0] += 1; s[1] += len(pb)
            end += len(pb)
    for e, off, size in repoint:
        f.seek(e); f.write(P4(((off // 2048) << 8) | ((off % 2048) // 32)) + P2(size // 32))
    f.seek(end); f.write(b'\0' * (-end % 2048)); f.close()
    for lv in sorted(stats):
        n, b, nr = stats[lv][:3]; print('L%d: %d parcels, %d KB, %d roads, %d names' % (lv, n, b // 1024, nr, sum(stats[lv][3:])))
    print('slots repointed', len(repoint), 'file size', end + (-end % 2048))

if __name__ == '__main__':
    main()
