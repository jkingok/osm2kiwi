#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.13"
# dependencies = ["osmium==4.3.2"]
# ///
"""Build a clean-room REGION.KWI (route planning data) from OSM.

FOUR route-planning levels like the factory disc (codes 8/6/4/2):
L2 motorway..tertiary, L4 ..secondary, L6 ..primary, L8 motorway+trunk; regions from one
recursive bisection tree so every region nests in its parent; up-level node/link
correspondence (10.8/10.9) wired; dummy root on top (spec 9.A supplement 3). Link IDs come from the shared table (osm_link_ids.py rules):
a REGION link = a run of consecutive shared-table segments of one way, so it maps to
the main-map link-ID range A..B exactly like the factory disc.

usage: osm_region.py IN.osm.pbf OUT.KWI [--box N S W E]
"""
import os, sys, pathlib  # noqa: E401  kiwi-tools path bootstrap: makes every src/<area>/ importable, sets KIWI_WORK
_REPO = next(p for p in pathlib.Path(__file__).resolve().parents if (p / "pyproject.toml").is_file())
sys.path[:0] = [str(d) for d in sorted((_REPO / "src").iterdir()) if d.is_dir() and str(d) not in sys.path]
os.environ.setdefault("KIWI_WORK", str(_REPO.parent))  # work folder: inputs and outputs live outside the repo
import sys, math, struct, argparse, collections
import osmium
from osm_link_ids import routable, oneway

ROAD_CLASS = {'motorway': 0, 'motorway_link': 0, 'trunk': 3, 'trunk_link': 3,
              'primary': 3, 'primary_link': 3, 'secondary': 6, 'secondary_link': 6,
              'tertiary': 6, 'tertiary_link': 6}
LEVEL2 = set(ROAD_CLASS)
GW_LAT, GW_LON = 1 / 12, 1 / 8          # reference grid = factory L2 grid (5'x7.5')
MAX_NODES, MAX_GRIDS = 5000, 250
PMC = bytes.fromhex('12000000')

def p2(v): return struct.pack('>H', v)
def p4(v): return struct.pack('>I', v)
def sm24(deg):                           # 1/8" sign-magnitude, 3 bytes
    v = int(round(abs(deg) * 28800)); return (((0x800000 if deg < 0 else 0) | v)).to_bytes(3, 'big')

def dist(a, b):
    k = math.cos(math.radians((a[0] + b[0]) / 2))
    return math.hypot((a[0] - b[0]) * 111320, (a[1] - b[1]) * 111320 * k)

def bearing40(pts):
    """Bearing from pts[0] to the point 40 m along the polyline (spec 10.7.1.1 (7))."""
    acc, tgt = 0.0, pts[-1]
    for a, b in zip(pts, pts[1:]):
        d = dist(a, b)
        if acc + d >= 40 and d > 0:
            t = (40 - acc) / d; tgt = (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t); break
        acc += d
    o = pts[0]; k = math.cos(math.radians(o[0]))
    return int(round(math.degrees(math.atan2((tgt[1] - o[1]) * k, tgt[0] - o[0])))) % 360

def enc_len(m):                          # [mult:3][len:12], unit 4^n m, minimal n
    for n in range(8):
        v = int(math.floor(m / 4 ** n + 0.5))
        if v <= 0xffd: return (n << 12) | v
    return (7 << 12) | 0xffd

def lanes_code(tags, ow):
    try: n = int(str(tags.get('lanes', '')).split(';')[0])
    except ValueError: n = 0
    per_dir = n if ow else n // 2
    if per_dir >= 5: return 7
    if per_dir >= 2: return {2: 4, 3: 5, 4: 6}[per_dir]
    return 3 if ow else 2 if tags.get('highway') in ('secondary', 'tertiary') else 4

def build_graph(src):
    """REGION level-2 links: runs of consecutive shared-table segments of one way between
    level-2 junctions, oriented in KIWI link direction (increasing link ID)."""
    from osm_link_ids import assign
    ways, ll, use, segs = assign(src)
    use2 = collections.Counter()
    for w in ways:
        if w[2] in LEVEL2: use2.update(w[1])
    lid = {(s['wi'], s['seg']): (s['link_id'], s['rev']) for s in segs}
    links = []
    for wi, (wid, refs, hw, ow, tags, cuts) in enumerate(ways):
        if hw not in LEVEL2: continue
        segno = {c: k for k, c in enumerate(cuts)}
        stops = [0] + [i for i in range(1, len(refs) - 1) if use2[refs[i]] > 1] + [len(refs) - 1]
        for s0, s1 in zip(stops, stops[1:]):
            if refs[s0] == refs[s1]: continue
            ka, kb = segno[s0], segno[s1] - 1
            ids = [lid[(wi, k)][0] for k in range(ka, kb + 1)]; rev = lid[(wi, ka)][1]
            pts = [ll[r] for r in refs[s0:s1 + 1]]; u, v, o = refs[s0], refs[s1], ow
            kseg = [max(k for k in range(ka, kb + 1) if cuts[k] <= i) for i in range(s0, s1)]
            eids = [lid[(wi, k)][0] for k in kseg]          # link ID of each edge, OSM order
            if rev: pts, u, v, o, eids = pts[::-1], v, u, -ow, eids[::-1]
            links.append(dict(way=wid, u=u, v=v, A=min(ids), B=max(ids), hw=hw, ow=o, tags=tags, pts=pts, edge_ids=eids,
                              length=sum(dist(p, q) for p, q in zip(pts, pts[1:]))))
    return links, ll, len(segs)

# ------------------------------------------------------------------ hierarchy
LEVEL_CODES = [2, 4, 6, 8]                       # rel level 0..3 (factory codes)
LEVEL_HW = [set(ROAD_CLASS),
            {'motorway', 'motorway_link', 'trunk', 'trunk_link', 'primary', 'primary_link', 'secondary', 'secondary_link'},
            {'motorway', 'motorway_link', 'trunk', 'trunk_link', 'primary', 'primary_link'},
            {'motorway', 'motorway_link', 'trunk', 'trunk_link'}]
GRID = [(1 / 12, 1 / 8), (1 / 3, 1 / 2), (4 / 3, 2), (16 / 3, 8)]   # factory reference grids
TOP_HW = {hw: max(k for k in range(4) if hw in LEVEL_HW[k]) for hw in ROAD_CLASS}

def cells(ns, ll, k):
    g = GRID[k]; return len({(math.floor(ll[n][0] / g[0]), math.floor(ll[n][1] / g[1])) for n in ns})

class TNode:
    def __init__(self, ns): self.ns = ns; self.kids = []

def bisect(ns, ll):
    t = TNode(ns)
    if len(ns) <= MAX_NODES and cells(ns, ll, 0) <= MAX_GRIDS: return t
    lats = [ll[n][0] for n in ns]; lons = [ll[n][1] for n in ns]
    ax = 0 if (max(lats) - min(lats)) > (max(lons) - min(lons)) * math.cos(math.radians(lats[0])) else 1
    ns = sorted(ns, key=lambda n: ll[n][ax]); h = len(ns) // 2
    t.kids = [bisect(ns[:h], ll), bisect(ns[h:], ll)]; return t

def contiguous(a, b):
    if a['hw'] != b['hw']: return False
    if a['B'] + 1 == b['A'] or (a['B'] == b['A'] and (a.get('split') or b.get('split'))): return a['v'] == b['u']
    if b['B'] + 1 == a['A'] or (b['B'] == a['A'] and (a.get('split') or b.get('split'))): return b['v'] == a['u']
    return False

def make_level(lower, adj_lower, keep_nodes, k):
    """Level-k links = chains of level-(k-1) links whose road is in LEVEL_HW[k],
    merged through nodes that are not upper nodes. Returns links, adj, node set."""
    sel = [i for i, l in enumerate(lower) if l['hw'] in LEVEL_HW[k]]
    inc = collections.defaultdict(list)
    for i in sel: inc[lower[i]['u']].append(i); inc[lower[i]['v']].append(i)
    nodes = set()
    for n, ls in inc.items():
        if len(ls) != 2 or n in keep_nodes or not contiguous(lower[ls[0]], lower[ls[1]]) or ls[0] == ls[1]:
            nodes.add(n)
    links, used = [], set()
    for i in sel:
        if i in used: continue
        # grow chain both ways from link i
        chain = [i]; used.add(i)
        for end in ('v', 'u'):
            n = lower[i][end]; prev = i
            while n not in nodes:
                nxt = [j for j in inc[n] if j != prev][0]
                if nxt in used: break
                used.add(nxt)
                if end == 'v': chain.append(nxt)
                else: chain.insert(0, nxt)
                n = lower[nxt]['v'] if lower[nxt]['u'] == n else lower[nxt]['u']; prev = nxt
        cl = [lower[j] for j in chain]
        A = min(c['A'] for c in cl); B = max(c['B'] for c in cl)
        rs = sorted((c['A'], c['B']) for c in cl)          # tile split pieces may share one ID
        if rs[0][0] != A or any(not (p[1] <= q[0] <= p[1] + 1) for p, q in zip(rs, rs[1:])) or max(r[1] for r in rs) != B:
            raise ValueError('non-contiguous chain')
        cl_sorted = sorted(chain, key=lambda j: lower[j]['A'])        # way direction
        u = lower[cl_sorted[0]]['u']; v = lower[cl_sorted[-1]]['v']
        if u not in nodes or v not in nodes or u == v: continue        # isolated loop
        pts = []
        for j in cl_sorted: pts += lower[j]['pts'] if not pts else lower[j]['pts'][1:]
        base = lower[cl_sorted[0]]
        links.append(dict(u=u, v=v, A=A, B=B, hw=base['hw'], ow=base['ow'], tags=base['tags'], way=base['way'],
                          pts=pts, length=sum(lower[j]['length'] for j in chain), chain=list(chain),
                          first_u=cl_sorted[0], first_v=cl_sorted[-1]))
    links = largest_scc(links)
    adj = collections.defaultdict(list)
    for i, l in enumerate(links): adj[l['u']].append((l['v'], i)); adj[l['v']].append((l['u'], i))
    for n in adj: adj[n] = adj[n][:15]
    return links, adj, set(adj)

def largest_scc(links):
    """Keep only links inside the largest strongly connected component (directed by
    oneway) so an upper level never strands the router (spec 10.6.2: upper ranks
    should form a complete network without isolated groups)."""
    out, inn = collections.defaultdict(list), collections.defaultdict(list)
    for l in links:
        if l['ow'] >= 0: out[l['u']].append(l['v']); inn[l['v']].append(l['u'])
        if l['ow'] <= 0: out[l['v']].append(l['u']); inn[l['u']].append(l['v'])
    nodes = set(out) | set(inn); seen = set(); order = []
    for s in nodes:
        if s in seen: continue
        seen.add(s); st = [(s, iter(out[s]))]
        while st:
            n, it = st[-1]
            for m in it:
                if m not in seen: seen.add(m); st.append((m, iter(out[m]))); break
            else: order.append(n); st.pop()
    comp = {}; best = None; size = collections.Counter()
    for s in reversed(order):
        if s in comp: continue
        comp[s] = s; st = [s]
        while st:
            n = st.pop(); size[s] += 1
            for m in inn[n]:
                if m not in comp: comp[m] = s; st.append(m)
    best = size.most_common(1)[0][0]
    return [l for l in links if comp.get(l['u']) == best and comp.get(l['v']) == best]

def cut(t, k, ll, nodes_k, lower_regions):
    """Choose level-k regions as tree nodes at/above the level-(k-1) cut."""
    out = []
    def rec(t):
        cnt = [n for n in t.ns if n in nodes_k]
        if id(t) in lower_regions or (len(cnt) <= MAX_NODES and (not cnt or cells(cnt, ll, k) <= MAX_GRIDS)):
            out.append(t); return
        for c in t.kids: rec(c)
    rec(t); return out

class Extras(osmium.SimpleHandler):
    """Traffic-signal nodes and turn-restriction relations (from way, via node, to way)."""
    def __init__(self):
        super().__init__(); self.signals = set(); self.restr = []
    def node(self, n):
        if n.tags.get('highway') == 'traffic_signals': self.signals.add(n.id)
    def relation(self, r):
        if r.tags.get('type') != 'restriction': return
        kind = r.tags.get('restriction') or r.tags.get('restriction:motorcar')
        if not kind or kind.split('_')[0] not in ('no', 'only'): return
        if r.tags.get('except') and 'motorcar' in r.tags.get('except'): return
        fr = [m.ref for m in r.members if m.role == 'from' and m.type == 'w']
        vi = [m.ref for m in r.members if m.role == 'via' and m.type == 'n']
        to = [m.ref for m in r.members if m.role == 'to' and m.type == 'w']
        if len(fr) == 1 and len(vi) == 1 and len(to) == 1:
            self.restr.append((kind.split('_')[0], fr[0], vi[0], to[0]))

def build(src, box=None, tile_atoms=None):
    base, ll, nids = build_graph(src)
    X = Extras(); X.apply_file(src)
    if box:
        N, S, Wb, E = box; inb = lambda n: S <= ll[n][0] <= N and Wb <= ll[n][1] <= E
        base = [l for l in base if inb(l['u']) and inb(l['v'])]
    LV = []   # per level: dict(links, adj, nodes, regions(list of TNode), node_region, local)
    adj0 = collections.defaultdict(list)
    for i, l in enumerate(base): adj0[l['u']].append((l['v'], i)); adj0[l['v']].append((l['u'], i))
    for n in adj0: adj0[n] = adj0[n][:15]
    tree = bisect(sorted(adj0), ll)
    leaves = []
    def lv(t):
        if not t.kids: leaves.append(t)
        for c in t.kids: lv(c)
    lv(tree)
    tiles = None
    if tile_atoms:
        import region_tiles
        def adj_of(links):
            a = collections.defaultdict(list)
            for i, l in enumerate(links): a[l['u']].append((l['v'], i)); a[l['v']].append((l['u'], i))
            for n in a: a[n] = a[n][:15]
            return a
        base, adj0, atom_leaf, atoms, tst = region_tiles.apply(tree, leaves, base, ll, tile_atoms, adj_of)
        print('tile-aligned regions: %s' % dict(tst), file=sys.stderr)
        tiles = (atom_leaf, atoms)
    LV.append(dict(links=base, adj=adj0, nodes=set(adj0), regions=leaves))
    for k in range(1, 4):
        P = LV[k - 1]; reg_of = {n: ri for ri, t in enumerate(P['regions']) for n in t.ns}
        # lower boundary nodes on level-k roads become upper nodes (no boundary-link up tables needed)
        keep = {n for n in P['nodes'] if any(reg_of[o] != reg_of[n] for o, _ in P['adj'][n])
                and any(P['links'][i]['hw'] in LEVEL_HW[k] for _, i in P['adj'][n])}
        links, adj, nodes = make_level(P['links'], P['adj'], keep, k)
        regions = cut(tree, k, ll, nodes, {id(t) for t in P['regions']})
        LV.append(dict(links=links, adj=adj, nodes=nodes, regions=regions))
    # actual uppermost level of each link (after SCC pruning) for link-cost up_lvl
    for k in range(4):
        for l in LV[k]['links']: l['top'] = k
    for k in range(3, 0, -1):
        for l in LV[k]['links']:
            for j in l['chain']: LV[k - 1]['links'][j]['top'] = max(LV[k - 1]['links'][j]['top'], l['top'])
    # region numbering: DFS order of the tree per level (children consecutive, parent order)
    order = []
    def dfs(t):
        order.append(t)
        for c in t.kids: dfs(c)
    dfs(tree); pos = {id(t): i for i, t in enumerate(order)}
    for k, L in enumerate(LV):
        L['regions'].sort(key=lambda t: pos[id(t)])
        L['rnum'] = {id(t): i for i, t in enumerate(L['regions'])}
        L['node_region'] = {}
        for i, t in enumerate(L['regions']):
            for n in t.ns:
                if n in L['nodes']: L['node_region'][n] = i
        L['local'] = {}
        for i, t in enumerate(L['regions']):
            ns = [n for n in t.ns if n in L['nodes']]
            bnd = {n for n in ns if any(L['node_region'][o] != i for o, _ in L['adj'][n])}
            L['order_%d' % i] = sorted(ns, key=lambda n: (n not in bnd, n)); L['bnd_%d' % i] = bnd
            for j, n in enumerate(L['order_%d' % i]): L['local'][n] = j
    # parents: level k region t -> level k+1 region containing it (ancestor in tree)
    anc = {}
    def walk(t, path):
        anc[id(t)] = list(path)
        for c in t.kids: walk(c, path + [t])
    walk(tree, [])
    for k in range(4):
        L = LV[k]; L['parent'] = []
        for t in L['regions']:
            if k == 3: L['parent'].append(0xffff); continue
            up = LV[k + 1]['rnum']
            p = next(up[id(a)] for a in [t] + anc[id(t)][::-1] if id(a) in up)
            L['parent'].append(p)
    for L in LV: L['signals'] = X.signals; L['restr'] = X.restr
    for k in range(4): attach_restrictions(LV, k)
    if tiles:
        atom_leaf, atoms = tiles
        LV[0]['atom_region'] = {atoms.atoms[i]['off']: LV[0]['rnum'][id(leaves[li])] for i, li in atom_leaf.items()}
    return LV, ll, nids

def base_way(LV, k, li, n):
    """OSM way of the level-0 link that level-k link li starts with at node n."""
    x = li
    for q in range(k, 0, -1): x = first_lower(LV, q, x, n)
    return LV[0]['links'][x]['way']

def attach_restrictions(LV, k):
    """Regulation records (10.7.1.2): per node, list of (in_rec, out_rec) prohibited."""
    L = LV[k]; L['reg'] = collections.defaultdict(set)
    for kind, fw, via, tw in L['restr']:
        if via not in L['nodes']: continue
        es = L['adj'][via]; ways = [base_way(LV, k, li, via) for _, li in es]
        ins = [i for i, w in enumerate(ways) if w == fw]; outs = [i for i, w in enumerate(ways) if w == tw]
        if not ins or not outs: continue
        for i in ins:
            if kind == 'no': L['reg'][via].update((i, o) for o in outs if o != i or fw == tw)
            else: L['reg'][via].update((i, o) for o in range(len(es)) if o not in outs)
    L['n_restr'] = sum(len(v) for v in L['reg'].values())

def first_lower(LV, k, li, n):
    """Level-k link li seen from node n -> the level-(k-1) link it starts with."""
    l = LV[k]['links'][li]
    return l['first_u'] if l['u'] == n else l['first_v']

def frame(LV, k, rn, ll, ext=None):
    L = LV[k]; links = L['links']; adj = L['adj']; nr = L['node_region']; local = L['local']
    order = L['order_%d' % rn]; bnd = L['bnd_%d' % rn]
    if not order: return None, None
    lks = sorted({li for n in order for _, li in adj[n]}, key=lambda i: (links[i]['A'], i))
    cost_no = {li: j for j, li in enumerate(lks)}
    lc = bytearray()
    for li in lks:
        l = links[li]; u_in = nr.get(l['u']) == rn
        fwd = 0 if l['ow'] == -1 else 1; rev = 0 if l['ow'] == 1 else 1
        tags = l['tags']; rb = tags.get('junction') in ('roundabout', 'circular')
        lclass = 0 if rb else 5 if l['hw'].endswith('_link') else 2 if l['ow'] and l['hw'] in ('motorway', 'trunk') else 1
        attr = (fwd << 15) | (rev << 14) | (1 << 12) | (1 << 11) | (lanes_code(tags, l['ow']) << 7) | (lclass << 4) | ROAD_CLASS[l['hw']]
        flags = ((l['top'] - k) << 13) | (1 << 11) | ((1 << 10) if tags.get('toll') == 'yes' else 0)
        conn = local[l['u']] if u_in else local[l['v']]
        lc += p4(l['A']) + p2(l['B'] - l['A']) + p2(flags) + p2(attr) + p2(enc_len(l['length'])) + p2(conn)
    lc = p2(3) + p2(0) + p2(len(lks)) + lc
    # upper-level correspondence (10.8 / 10.9)
    upn, upl = bytearray(), bytearray(); n_up = 0
    nb, lb = bytearray(), bytearray(); nlinks = 0
    for n in order:
        es = adj[n]; b = n in bnd
        ups = 0
        while k + ups + 1 < 4 and n in LV[k + ups + 1]['nodes']: ups += 1
        regs = sorted(L['reg'].get(n, ()))[:254]
        rot = any(links[li]['tags'].get('junction') in ('roundabout', 'circular') for _, li in es)
        a = ((ups & 7) << 27) | ((1 << 25) if b else 0) | ((len(es) - 1) << 21) | (len(lb) // 2)
        a |= ((1 << 19) if n in L['signals'] else 0) | ((1 << 18) if rot else 0)
        nb += p4(a) + p2(len(regs) << 8)
        for o, li in es:
            l = links[li]; forward = l['u'] == n
            pts = l['pts'] if forward else l['pts'][::-1]
            at = ((1 << 13) if not forward else 0) | (0xf << 9) | bearing40(pts)
            lb += p2(local[o]) + p2(cost_no[li]) + p2(at) + (p2(nr[o]) if b else b'')
        for i, o in regs: lb += bytes([(i << 4) | o, 0x80 | 0x7f])
        if ups:
            lb += p2(n_up)
            mine = [li for _, li in es]
            for j in range(1, ups + 1):
                U = LV[k + j]; ues = U['adj'][n]
                nibs = []
                for _, uli in ues:
                    x = uli
                    for q in range(k + j, k, -1): x = first_lower(LV, q, x, n)
                    nibs.append(mine.index(x) if x in mine else 0xf)
                words = [0] * ((len(nibs) + 3) // 4)
                for q, v in enumerate(nibs): words[q // 4] |= v << (4 * (q % 4))
                upn += p2(((len(ues) - 1) << 12) | ((1 if j == ups else 0) << 11) | (1 << 10)) + p2(U['local'][n]) + p2(len(upl) // 2)
                upl += b''.join(p2(w) for w in words); n_up += 1
        nlinks += len(es)
    nh = p2(9) + p2(len(order)) + p2(nlinks) + p2(1) + p2(len(order)) + p2(len(bnd)) + p2(nlinks) + p2(0) + p2(k << 1)
    gw = GRID[k]
    cellset = sorted({(math.floor(ll[n][0] / gw[0]), math.floor(ll[n][1] / gw[1])) for n in order})
    gi = {c: i for i, c in enumerate(cellset)}
    grids = b''.join(sm24(c[0] * gw[0]) + sm24(c[1] * gw[1]) for c in cellset)
    ct = bytearray()
    for n in order:
        la, lo = ll[n]; c = (math.floor(la / gw[0]), math.floor(lo / gw[1]))
        x = min(4095, int((lo - c[1] * gw[1]) / gw[1] * 4096)); y = min(4095, int((la - c[0] * gw[0]) / gw[0] * 4096))
        ct += p4((gi[c] << 24) | (x << 12) | y)
    rows = max(c[0] for c in cellset) - min(c[0] for c in cellset) + 1
    cols = max(c[1] for c in cellset) - min(c[1] for c in cellset) + 1
    hs = 22
    ncf = (p2(hs // 2) + sm24(gw[0]) + sm24(gw[1]) + bytes([min(rows, 255), min(cols, 255)]) +
           p2(hs // 2) + p2(len(grids) // 2) + p2((hs + len(grids)) // 2) + p2(len(ct) // 2) + b'\0' * 4 + grids + ct)
    subs = {'node': nh + nb, 'link': bytes(lb), 'linkcost': bytes(lc), 'nodecoord': ncf}
    if n_up:
        subs['upnode'] = p2(n_up) + p2(0) + bytes(upn); subs['uplink'] = bytes(upl)
    names = ['node', 'link', 'linkcost', 'upnode', 'uplink', 'passage', 'statcost', 'nodecoord', 'roadref']
    lat0 = min(c[0] for c in cellset) * gw[0]; lat1 = (max(c[0] for c in cellset) + 1) * gw[0]
    lon0 = min(c[1] for c in cellset) * gw[1]; lon1 = (max(c[1] for c in cellset) + 1) * gw[1]
    hsize = 8 + 54 + 36 + 12
    body = bytearray(); h = bytearray(p2(hsize // 2) + p2(rn) + PMC)
    for nm in names:
        if nm in subs: h += p4((hsize + len(body)) // 2) + p2(len(subs[nm]) // 2); body += subs[nm]
        else: h += p4(0xffffffff) + p2(0)
    ext = ext or [None] * 6
    ebody = bytearray(); eh = bytearray()
    for e in ext:
        if e is None: eh += p4(0xffffffff) + p2(0)
        else: eh += p4((hsize + len(body) + len(ebody)) // 2) + p2(len(e) // 2); ebody += e
    h += eh + sm24(lat1) + sm24(lat0) + sm24(lon0) + sm24(lon1)
    out = bytes(h + body + ebody); out += b'\0' * (-len(out) % 32)
    lats = [ll[n][0] for n in order]; lons = [ll[n][1] for n in order]
    return out, (max(lats), min(lats), min(lons), max(lons))

DENSO_MID = bytes.fromhex('0f6788003c47220003000166')   # Denso extended-frame owner ID

def corridor_ext(row):
    """L6 extended data type 2 (factory layout): MID, data id af10 0200, [2][n][n x region]."""
    return DENSO_MID + bytes.fromhex('af100200') + p2(2) + p2(len(row)) + b''.join(p2(x) for x in row)

def build_corridors(LV, ll):
    """Denso OD corridor cache: one self-contained top-level (code 8) network per
    unordered pair of L6 regions = L8 roads inside the box enclosing both regions,
    largest strongly connected part, no boundary nodes. Returns list of temp levels
    and the symmetric L6 x L6 matrix of corridor indices."""
    L8, L6 = LV[3], LV[2]
    boxes = []
    for t in L6['regions']:
        lats = [ll[n][0] for n in t.ns]; lons = [ll[n][1] for n in t.ns]
        boxes.append((max(lats), min(lats), min(lons), max(lons)))
    cors, M = [], [[0xffff] * len(boxes) for _ in boxes]
    for i in range(len(boxes)):
        for j in range(i, len(boxes)):
            N = max(boxes[i][0], boxes[j][0]); S = min(boxes[i][1], boxes[j][1])
            W = min(boxes[i][2], boxes[j][2]); E = max(boxes[i][3], boxes[j][3])
            inb = lambda n: S <= ll[n][0] <= N and W <= ll[n][1] <= E
            sub = largest_scc([l for l in L8['links'] if inb(l['u']) and inb(l['v'])])
            if not sub: continue
            adj = collections.defaultdict(list)
            for q, l in enumerate(sub): adj[l['u']].append((l['v'], q)); adj[l['v']].append((l['u'], q))
            for n in adj: adj[n] = adj[n][:15]
            cors.append(dict(links=sub, adj=adj, nodes=set(adj), signals=L8['signals'], restr=L8['restr']))
            M[i][j] = M[j][i] = len(cors) - 1
    return cors, M

def corridor_frame(LV, C, rn, ll):
    order = sorted(C['nodes'])
    C['node_region'] = {n: rn for n in order}; C['local'] = {n: q for q, n in enumerate(order)}
    C['order_%d' % rn] = order; C['bnd_%d' % rn] = set()
    tmp = LV[:3] + [C]; attach_restrictions(tmp, 3)
    return frame(tmp, 3, rn, ll)

def write(LV, ll, out, corridors=True):
    recs = []   # (bbox, up, low0, nlow, frame)
    lvl_order = [3, 2, 1, 0]
    n_roots = len(LV[3]['regions'])
    cors, M = build_corridors(LV, ll) if corridors else ([], None)
    dummy_n = n_roots + len(cors)
    for k in lvl_order:
        L = LV[k]
        kids = collections.defaultdict(list)
        if k > 0:
            for ci, p in enumerate(LV[k - 1]['parent']): kids[p].append(ci)
        for rn, t in enumerate(L['regions']):
            ext = None
            if k == 2 and M is not None:
                ext = [None, corridor_ext([n_roots + c if c != 0xffff else 0xffff for c in M[rn]]), None, None, None, None]
            fb, bb = frame(LV, k, rn, ll, ext)
            if bb is None:
                lats = [ll[n][0] for n in t.ns]; lons = [ll[n][1] for n in t.ns]
                bb = (max(lats), min(lats), min(lons), max(lons))
            ch = kids.get(rn, [])
            if ch: assert ch == list(range(ch[0], ch[0] + len(ch))), (k, rn, ch)
            recs.append((k, bb, L['parent'][rn], ch[0] if ch else 0xffff, len(ch), fb))
        if k == 3:
            for c, C in enumerate(cors):
                fb, bb = corridor_frame(LV, C, n_roots + c, ll)
                recs.append((3.5, bb, 0xffff, 0xffff, 0, fb))     # 3.5: stored last, like factory
    write.n_cor = len(cors)
    nreg = len(recs) + 1
    hdr = bytearray(130)
    struct.pack_into('>HHII', hdr, 0, 65, 0, nreg, 5)
    struct.pack_into('>H', hdr, 12, (nreg * 24 + 31) // 32)
    struct.pack_into('>IH', hdr, 26, 0xffffffff, 0)
    struct.pack_into('>H', hdr, 44, 3); hdr[46] = 5; struct.pack_into('>H', hdr, 48, 8)
    struct.pack_into('>8H', hdr, 50, 0x8000, 1, 12, 3, 3, 7, 1, 2)
    for j, k in enumerate(lvl_order):
        struct.pack_into('>8H', hdr, 66 + 16 * j, (LEVEL_CODES[k] << 10) | (9 << 4) | 6, len(LV[k]['regions']) + (len(cors) if k == 3 else 0), 12, 3, 3, 7, 1, 2)
    tbl = bytearray(b'\xff' * 12 + p2(0xffff) + p2(0) + p2(dummy_n) + p4(0xffffffff) + p2(0))
    pos = (160 + nreg * 24 + 31) // 32 * 32
    # frames stored lowest level first (factory order), table in top-down order
    body = bytearray(); loc = {}
    for idx in sorted(range(len(recs)), key=lambda i: (recs[i][0] == 3.5, recs[i][0], i)):
        fb = recs[idx][5]
        if fb is None: continue
        loc[idx] = pos + len(body); body += fb
    for idx, (k, bb, up, low0, nlow, fb) in enumerate(recs):
        tbl += sm24(bb[0]) + sm24(bb[1]) + sm24(bb[2]) + sm24(bb[3]) + p2(up) + p2(low0) + p2(nlow)
        if fb is None: tbl += p4(0xffffffff) + p2(0)
        else: off = loc[idx]; tbl += p4(((off // 2048) << 8) | ((off % 2048) // 32)) + p2(len(fb) // 32)
    with open(out, 'wb') as f:
        f.write(hdr); f.write(b'\0' * 30); f.write(tbl); f.write(b'\0' * (pos - 160 - len(tbl))); f.write(body)
    return pos + len(body)

def main():
    ap = argparse.ArgumentParser(); ap.add_argument('src'); ap.add_argument('out')
    ap.add_argument('--box', nargs=4, type=float)
    ap.add_argument('--no-corridors', action='store_true')
    ap.add_argument('--tile-atoms', help='l0_atoms.pkl: cut level-2 regions along these level-0 tiles (region_tiles.py)')
    ap.add_argument('--tile-regions-out', help='with --tile-atoms: TSV parcel offset -> level-2 region number')
    a = ap.parse_args()
    LV, ll, nids = build(a.src, a.box, a.tile_atoms)
    if a.tile_atoms and a.tile_regions_out:
        with open(a.tile_regions_out, 'w') as f:
            f.write('parcel_off\tregion\n')
            for off, r in sorted(LV[0]['atom_region'].items()): f.write('%d\t%d\n' % (off, r))
    size = write(LV, ll, a.out, not a.no_corridors)
    for k in range(4):
        print(f'level {LEVEL_CODES[k]}: {len(LV[k]["links"])} links, {len(LV[k]["nodes"])} nodes, '
              f'{len(LV[k]["regions"])} regions, {LV[k]["n_restr"]} turn bans', file=sys.stderr)
    print(f'corridors: {write.n_cor}; size {size} B -> {a.out} (shared link IDs: {nids})', file=sys.stderr)

if __name__ == '__main__':
    main()
