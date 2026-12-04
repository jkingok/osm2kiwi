#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.13"
# dependencies = ["shapely==2.2.0"]
# ///
"""l5_roads.py - put the major roads back into level-5 parcels that lost them (Disc 5 / R26_V04).

Disc 4 car (IMG_1769, 100 km scale = L5): NSW/Vic showed no roads at all, only white land and city
names, while WA and Tasmania had red highway lines. Cause: L5 has no road frame; highways are 0x0210
background lines in slot 15, and budget_au.py caps L5 at 70 graphics records, never dropping 0x0132
(land + state-border lines). The L5 parcel 138-154 E, 39.3-28.7 S carries 68 border-line pieces
(NSW/Vic/SA/Qld/ACT borders) + land + sea = 70, so every road line was dropped as "smallest optional".
SA (122-138 E) kept 4 of its roads because 57 lake polygons took the room.

Fix (display only): border lines are line-merged into a few records; highways are rebuilt from the
same parcels' L4 code-3 roads (identical class: L4 ROADS {3} = L5 BGLINE_ROADS {3}), clipped,
moved to the L5 grid, line-merged and simplified; then the record / byte / point budget is refilled
in priority order: land, sea, borders > highways (longest first) > other water/parks (largest first).
Only parcels with fewer than --min-roads 0x0210 lines are rewritten.

  python3 l5_roads.py FACTORY_ALLDATA safe_lv3456.json.gz OUT_l5.json.gz
OUT holds the rewritten L5 records only (append with kiwi_build_levels.py, same --names as L5 had)."""
import os, sys, pathlib  # noqa: E401  kiwi-tools path bootstrap: makes every src/<area>/ importable, sets KIWI_WORK
_REPO = next(p for p in pathlib.Path(__file__).resolve().parents if (p / "pyproject.toml").is_file())
sys.path[:0] = [str(d) for d in sorted((_REPO / "src").iterdir()) if d.is_dir() and str(d) not in sys.path]
os.environ.setdefault("KIWI_WORK", str(_REPO.parent))  # work folder: inputs and outputs live outside the repo
import argparse, gzip, json, sys
from shapely.geometry import LineString, box as sbox
from shapely.ops import linemerge, unary_union
from shapely import affinity
from kiwi_levels import Alldata, parcel_geometry
import kiwi_build_levels as K

REC_MAX, BGPT_MAX = 70, 15000
BYTE_CAP = int(38862 * 0.9)            # preburn FMAX_BG L5 x 0.9 (bgcap.py)
EPS = 6.0
dec = lambda v: (v >> 13) * 4096 + (v & 0x1fff)


def parts(g):
    if g.is_empty: return []
    if hasattr(g, 'geoms'): return [x for q in g.geoms for x in parts(q)]
    return [g]


def subslots(P):
    (ax, ay), (ux, uy) = P['anchor'], P['unit']
    x0, y0, x1, y1 = P['box']
    nx = max(1, round((x1 - x0) / (ux * 4096))); ny = max(1, round((y1 - y0) / (uy * 4096)))
    lx0 = round((x0 - ax) / ux); ly0 = round((y0 - ay) / uy)
    if nx == 1 and ny == 1: return [(0, 0, None)]
    return [(i, j, sbox(lx0 + i * 4096, ly0 + j * 4096, lx0 + (i + 1) * 4096, ly0 + (j + 1) * 4096))
            for j in range(ny) for i in range(nx)]


def enc_line(g, sub):
    out = []
    for ix, iy, sb in sub:
        for q in parts(g if sb is None else g.intersection(sb)):
            if q.geom_type != 'LineString' or q.length < 2: continue
            pts = []
            for x, y in q.coords:
                lx = min(max(int(round(x - ix * 4096)), 0), 4096); ly = min(max(int(round(y - iy * 4096)), 0), 4096)
                p = [(ix << 13) | lx, (iy << 13) | ly]
                if not pts or p != pts[-1]: pts.append(p)
            if len(pts) >= 2: out.append(pts)
    return out


def to_ll(pts, P):
    (ax, ay), (ux, uy) = P['anchor'], P['unit']
    return [(ax + dec(x) * ux, ay + dec(y) * uy) for x, y in pts]


def to_grid(g, P):
    (ax, ay), (ux, uy) = P['anchor'], P['unit']
    return affinity.affine_transform(g, [1 / ux, 0, 0, 1 / uy, -ax / ux, -ay / uy])


def merged(lines, tol=8):
    """Line-merge after snapping endpoints that lie within tol grid units of each other (pieces
    were cut at L4 parcel / chunk edges and rounded separately, so their ends rarely coincide)."""
    lines = [list(l.coords) for l in lines if l.length > 0]
    reps = []
    def rep(p):
        for q in reps:
            if abs(q[0] - p[0]) <= tol and abs(q[1] - p[1]) <= tol: return q
        reps.append(p); return p
    snapped = []
    for c in lines:
        c = [rep(c[0])] + c[1:-1] + [rep(c[-1])]
        if len(c) >= 2 and LineString(c).length > 0: snapped.append(LineString(c))
    m = linemerge(snapped)
    return [g for g in parts(m) if g.geom_type == 'LineString']


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('factory'); ap.add_argument('content'); ap.add_argument('out')
    ap.add_argument('--min-roads', type=int, default=10)
    a = ap.parse_args()
    A = Alldata(a.factory)
    geo = {p['off']: p for p in parcel_geometry(A, [4, 5], (90, -50, 218, 36))}
    C = json.load(gzip.open(a.content, 'rt'))
    l4 = [(geo[r['key']], r) for r in C if r['level'] == 4 and r['key'] in geo]
    out = []
    for r in C:
        if r['level'] != 5: continue
        P = dict(geo[r['key']]); P['level'] = 5
        have = sum(len(ps) for s, t, sh, ps in r['bg'] if t == 0x0210)
        if have >= a.min_roads: continue
        B = sbox(*P['box'])
        # highways from L4 code-3 roads
        ll = [LineString(to_ll(pts, Q)) for Q, q in l4 if sbox(*Q['box']).intersects(B)
              for code, wid, pts in q['roads'] if code == 3 and len(pts) >= 2]
        if not ll: continue
        if not any(t in (0x0132,) and s == 16 for s, t, sh, ps in r['bg']): continue   # open ocean
        clipped = [g for l in ll for g in parts(l.intersection(B)) if g.geom_type == 'LineString']
        sub = subslots(P)
        roads = [g.simplify(EPS) for g in merged([to_grid(g, P) for g in clipped])]
        roads = sorted((pts for g in roads for pts in enc_line(g, sub)),
                       key=lambda p: -sum(abs(p[i + 1][0] - p[i][0]) + abs(p[i + 1][1] - p[i][1]) for i in range(len(p) - 1)))
        # existing background, by role
        keep, border, opt = [], [], []
        for s, t, sh, ps in r['bg']:
            if t == 0x0210: continue
            if s == 6 and t == 0x0132 and sh == 4: border += ps
            elif t in (0x0132, 0x0121): keep.append([s, t, sh, ps])
            else: opt += [(len(p), [s, t, sh, p]) for p in ps]
        if border:
            bl = merged([LineString([(dec(x), dec(y)) for x, y in p]) for p in border if len(p) >= 2])
            nb = [pts for g in bl for pts in enc_line(g, sub)]
            if len(nb) < len(border): border = nb
        entries = [(s, t, sh, p) for s, t, sh, ps in keep for p in ps] + [(6, 0x0132, 4, p) for p in border]
        cost = lambda t, sh, p: len(K.gfx_record(p, t, sh == 8)) + 4
        nrec = len(entries); nbytes = 130 + sum(cost(t, sh, p) for s, t, sh, p in entries); npts = sum(len(p) for *_, p in entries)
        added = []
        for p in roads:
            c = cost(0x0210, 4, p)
            if nrec + 1 > REC_MAX or nbytes + c > BYTE_CAP or npts + len(p) > BGPT_MAX: break
            added.append(p); nrec += 1; nbytes += c; npts += len(p)
        kept_opt = []
        for n, (s, t, sh, p) in sorted(opt, key=lambda x: -x[0]):
            c = cost(t, sh, p)
            if nrec + 1 > REC_MAX or nbytes + c > BYTE_CAP or npts + len(p) > BGPT_MAX: continue
            kept_opt.append([s, t, sh, p]); nrec += 1; nbytes += c; npts += len(p)
        bg = keep + ([[6, 0x0132, 4, border]] if border else []) + ([[15, 0x0210, 4, added]] if added else [])
        groups = {}
        for s, t, sh, p in kept_opt: groups.setdefault((s, t, sh), []).append(p)
        bg += [[s, t, sh, ps] for (s, t, sh), ps in groups.items()]
        if not added: continue
        nr = dict(r); nr['bg'] = bg; out.append(nr)
        print('L5 %s: roads %d -> %d (of %d), border records %d, optional %d -> %d, records %d, bytes %d, points %d'
              % ([round(x, 1) for x in P['box']], have, len(added), len(roads), len(border), len(opt), len(kept_opt), nrec, nbytes, npts))
    json.dump(out, gzip.open(a.out, 'wt'), separators=(',', ':'))
    print('wrote', a.out, len(out), 'L5 parcels')


if __name__ == '__main__':
    main()
