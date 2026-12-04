#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.13"
# dependencies = ["shapely==2.2.0"]
# ///
"""road_global.py RAW.json.gz SAFE.json.gz OUT.json.gz BOXES.json
Per-parcel road budget with one NATIONAL keep order: pieces ranked by (road class, length of the
national merged line they belong to), so a road is kept or dropped consistently in every parcel it
crosses. Background and everything else is taken from SAFE (already capped); only 'roads' changes."""
import os, sys, pathlib  # noqa: E401  kiwi-tools path bootstrap: makes every src/<area>/ importable, sets KIWI_WORK
_REPO = next(p for p in pathlib.Path(__file__).resolve().parents if (p / "pyproject.toml").is_file())
sys.path[:0] = [str(d) for d in sorted((_REPO / "src").iterdir()) if d.is_dir() and str(d) not in sys.path]
os.environ.setdefault("KIWI_WORK", str(_REPO.parent))  # work folder: inputs and outputs live outside the repo
import sys, json, gzip, math, collections
from shapely.geometry import LineString, Point
from shapely.ops import linemerge
from shapely.strtree import STRtree
import budget_au as B
raw = {(r['level'], r['key']): r for r in json.load(gzip.open(sys.argv[1], 'rt'))}
safe = json.load(gzip.open(sys.argv[2], 'rt'))
BOX = {(b['level'], b['key']): b for b in json.load(open(sys.argv[4]))}
def ll(r, pts):
    b = BOX[(r['level'], r['key'])]; (ax, ay), (ux, uy) = b['anchor'], b['unit']
    q = ux * 3
    D = lambda v: (v >> 13) * 4096 + (v & 0x1fff)   # integrated parcels: bits 15-13 = basic-parcel index
    return [(round((ax + D(x) * ux) / q) * q, round((ay + D(y) * uy) / q) * q) for x, y in pts]
# 1. per-parcel merged pieces (as budget does), in degrees
pieces = {}
for k, r in raw.items():
    if r['level'] not in B.ROAD_MAX or not r['roads']: continue
    by = {}
    for code, wid, pts in r['roads']: by.setdefault((code, B.cell(pts[0])), []).append(pts)
    pieces[k] = [(code, pts) for (code, _), ls in sorted(by.items()) for pts in B.merge_lines(ls)]
# 2. national lines per (level, code)
natlen = {}; natid = {}
for lv in sorted({k[0] for k in pieces}):
    for code in sorted({c for k, ps in pieces.items() if k[0] == lv for c, _ in ps}):
        segs = [LineString(c) for c in (ll(raw[k], p) for k, ps in pieces.items() if k[0] == lv for cc, p in ps if cc == code and len(p) > 1) if len(set(c)) > 1]
        m = linemerge(segs); gs = list(m.geoms) if hasattr(m, 'geoms') else [m]
        tree = STRtree(gs); lens = [g.length for g in gs]
        for k, ps in pieces.items():
            if k[0] != lv: continue
            for i, (c, p) in enumerate(ps):
                if c != code or len(p) < 2: continue
                cc_ = ll(raw[k], p)
                if len(set(cc_)) < 2: continue
                mid = LineString(cc_).interpolate(0.5, normalized=True)
                j = tree.nearest(mid); natlen[(k, i)] = lens[j]; natid[(k, i)] = (lv, code, int(j))
        print('L%d code %d: %d pieces -> %d national lines' % (lv, code, len(segs), len(gs)), file=sys.stderr)
# 3. budget with the national order. A national line dropped in any parcel it crosses is dropped in
# all of them; pieces that reach the parcel edge rank first within their class (one ban pass; banning only frees budget, so kept lines stay kept): no dead ends at edges.
def on_edge(k, p):   # piece has an end on the parcel boundary: it carries a road into the next parcel
    b = BOX[k]; (ax, ay), (ux, uy) = b['anchor'], b['unit']
    ex = (round((b['box'][0] - ax) / ux), round((b['box'][2] - ax) / ux)); ey = (round((b['box'][1] - ay) / uy), round((b['box'][3] - ay) / uy))
    D = lambda v: (v >> 13) * 4096 + (v & 0x1fff)
    return any(D(x) in ex or D(y) in ey for x, y in (p[0], p[-1]))
def fit(k, lv, banned):
    roads = [[c, 0, p, natlen.get((k, i), 0) + (1e6 if on_edge(k, p) else 0), natid.get((k, i), (k, i))] for i, (c, p) in enumerate(pieces[k])
             if natid.get((k, i), (k, i)) not in banned]
    tol = 4.0
    while sum(len(x[2]) for x in roads) > B.ROADPT_MAX[lv] and tol < 64:
        roads = [[c, w, B.simp(p, tol, False), n, g] for c, w, p, n, g in roads]; tol *= 1.5
    roads.sort(key=lambda x: (x[0], -x[3]))
    dropped = []
    while len(roads) > B.ROAD_MAX[lv] or sum(len(x[2]) for x in roads) > B.ROADPT_MAX[lv]:
        dropped.append(roads.pop()[4])
    return roads, dropped
st = collections.Counter(); banned = set()
for r in safe:
    k = (r['level'], r['key'])
    if k in pieces: banned.update(fit(k, r['level'], set())[1])
print('national lines banned', len(banned), file=sys.stderr)
out = []
for r in safe:
    k = (r['level'], r['key']); lv = r['level']
    if k in pieces:
        roads, dropped = fit(k, lv, banned)
        st['dropped L%d' % lv] += len(pieces[k]) - len(roads); st['extra drops L%d' % lv] += len(dropped)
        r = dict(r); r['roads'] = [[c, w, p] for c, w, p, n, g in roads]
    out.append(r)
print(dict(st), file=sys.stderr)
json.dump(out, gzip.open(sys.argv[3], 'wt'), separators=(',', ':'))
