#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.13"
# dependencies = []
# ///
"""Verify a REGION.KWI by decoding it with kiwi_route only (no builder state)."""
import os, sys, pathlib  # noqa: E401  kiwi-tools path bootstrap: makes every src/<area>/ importable, sets KIWI_WORK
_REPO = next(p for p in pathlib.Path(__file__).resolve().parents if (p / "pyproject.toml").is_file())
sys.path[:0] = [str(d) for d in sorted((_REPO / "src").iterdir()) if d.is_dir() and str(d) not in sys.path]
os.environ.setdefault("KIWI_WORK", str(_REPO.parent))  # work folder: inputs and outputs live outside the repo
import sys, heapq, collections
from kiwi_route import Region, linkcosts, upnodes, u2
from kiwi_route_write import decode, encode
R = Region(sys.argv[1])
print('levels', [(L['level'], L['n_regions']) for L in R.levels], 'regions', R.n_regions)
ok = True
# tree checks
for r in R.regions[1:]:
    if r['nlow']:
        kids = [x for x in R.regions if x['li'] == r['li'] + 1 and r['low0'] <= x['num'] < r['low0'] + r['nlow']]
        for c in kids:
            if c['up'] != r['num']: ok = False; print('bad parent', r['level'], r['num'], c['num'])
G = {}; P = {}; FR = {}; rt = n = 0
lvl0 = {L['level']: i for i, L in enumerate(R.levels)}
def is_corridor(r): return r['level'] == 8 and r['low0'] == 0xffff and lvl0.get(6) is not None
CORS = [r for r in R.regions if r['off'] is not None and is_corridor(r)]
for r in R.regions:
    if r['off'] is None: continue
    R.f.seek(r['off']); b = R.f.read(r['size']); n += 1
    if is_corridor(r):
        rt += encode(decode(b, R.levels[r['li']])) == b; continue
    rt += encode(decode(b, R.levels[r['li']])) == b
    F = R.frame(r); N = F.nodes(); Lk = F.links(N); C = F.coords()['pts']; LC = linkcosts(F)['recs']
    FR[(r['li'], r['num'])] = (F, N, Lk, C)
    for i, ls in enumerate(Lk):
        key = (r['li'], F.region, i); P[key] = C[i]
        for l in ls:
            c = LC[l['cost']]; go = c['rev'] if l['reverse'] else c['fwd']
            G.setdefault(key, []).append(((r['li'], l['region'] if l['region'] is not None else F.region, l['adj']), c['length_m'], go))
print('frames', n, 'encoder round-trip identical', rt)
bad = sum(1 for u, es in G.items() for v, _, _ in es if not any(w == u for w, _, _ in G.get(v, [])))
print('non-reciprocal links', bad)
# up-level correspondence: coordinates equal, n_adj == upper node link count
st = collections.Counter()
for (li, num), (F, N, Lk, C) in FR.items():
    U = upnodes(F)
    if not U: continue
    lb = F.sub('link'); reg = R.by_level(li)[num]
    for i, nd in enumerate(N['recs']):
        if not nd['up_lvl']: continue
        o = nd['link_off'] * 2 + nd['nlinks'] * (6 + 2 * nd['boundary']) + 2 * nd['n_reg'] + 4 * nd['n_blcost']
        k = u2(lb, o); anc = reg
        for j in range(nd['up_lvl']):
            rec = U[k + j]; anc = R.by_level(li - 1 - j)[anc['up']]
            uF, uN, uLk, uC = FR[(li - 1 - j, anc['num'])]
            tol = 1.5 * uF.coords()['grid_w'][1] / 4096
            m = rec['up_node'] < len(uC) and abs(uC[rec['up_node']][0] - C[i][0]) < tol and abs(uC[rec['up_node']][1] - C[i][1]) < tol
            st['coord ok' if m else 'coord BAD'] += 1
            st['n_adj ok' if m and rec['n_adj'] == len(uLk[rec['up_node']]) else 'n_adj BAD'] += 1
            st['seq_end ok' if rec['seq_end'] == (j == nd['up_lvl'] - 1) else 'seq_end BAD'] += 1
print('up-level correspondence', dict(st))
def near(li, lat, lon):
    return min((k for k in P if k[0] == li), key=lambda k: (P[k][0] - lat) ** 2 + (P[k][1] - lon) ** 2)
def route(li, a, b):
    s, t = near(li, *a), near(li, *b); D = {s: 0}; pq = [(0, s)]
    while pq:
        d, u = heapq.heappop(pq)
        if u == t: return d
        if d > D[u]: continue
        for v, L, go in G.get(u, []):
            if go and d + L < D.get(v, 1e18): D[v] = d + L; heapq.heappush(pq, (d + L, v))
lvl = {L['level']: i for i, L in enumerate(R.levels)}
trips = [('Mandurah-Geraldton', (-32.53, 115.72), (-28.78, 114.61)), ('Mandurah-Kalgoorlie', (-32.53, 115.72), (-30.75, 121.47)),
         ('Perth-Broome', (-31.95, 115.86), (-17.96, 122.24)), ('Perth-Albany', (-31.95, 115.86), (-35.02, 117.88))]
for code in sorted(lvl, reverse=True):
    if code < 0: continue
    li = lvl[code]
    print('level', code, ', '.join(f'{nm} {route(li, a, b) / 1000:.0f} km' if route(li, a, b) else f'{nm} none' for nm, a, b in trips))

for code in sorted(lvl, reverse=True):
    if code < 0: continue
    li = lvl[code]; nodes = [k for k in G if k[0] == li]; seen = set(); comps = []
    for s0 in nodes:
        if s0 in seen: continue
        st2 = [s0]; seen.add(s0); c = 0
        while st2:
            u = st2.pop(); c += 1
            for v, _, _ in G[u]:
                if v not in seen: seen.add(v); st2.append(v)
        comps.append(c)
    comps.sort(reverse=True); print('level', code, 'components', len(comps), 'largest share', round(comps[0] / len(nodes), 3), comps[:4])

# corridors: L6 ext type-2 table must be symmetric and point at corridor regions
if CORS:
    cnums = {r['num'] for r in CORS}; Mx = []
    for r in R.by_level(lvl0[6]):
        F = R.frame(r); row = None
        for o, sz in F.ext:
            if o and F.b[o + 14] == 2:
                e = F.b[o + 16:o + sz]; row = [u2(e, 4 + 2 * q) for q in range(u2(e, 2))]
        Mx.append(row)
    sym = all(Mx[i][j] == Mx[j][i] for i in range(len(Mx)) for j in range(len(Mx)))
    valid = all(x in cnums or x == 0xffff for row in Mx for x in row)
    sccs = []
    for r in CORS:
        F = R.frame(r); N = F.nodes(); Lk = F.links(N); LC = linkcosts(F)['recs']
        g = collections.defaultdict(list)
        for i, ls in enumerate(Lk):
            for l in ls:
                c = LC[l['cost']]
                if (c['rev'] if l['reverse'] else c['fwd']): g[i].append(l['adj'])
        reach = {0}; st = [0]
        while st:
            u = st.pop()
            for v in g[u]:
                if v not in reach: reach.add(v); st.append(v)
        sccs.append(len(reach) == N['n_nodes'] and all(l['region'] is None for ls in Lk for l in ls))
    print('corridors', len(CORS), 'table symmetric', sym, 'entries valid', valid, 'all self-contained+reachable', all(sccs),
          'nodes', [R.frame(r).nodes()['n_nodes'] for r in CORS])
