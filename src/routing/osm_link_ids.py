#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.13"
# dependencies = ["osmium==4.3.2"]
# ///
"""Assign shared KIWI link IDs from OSM: one ID per routable way segment between
junctions, numbered along continuous ROAD STROKES so consecutive IDs follow the road
across OSM way splits (bridges, tag changes). Used by BOTH the main-map MultiLinks
(ALLDATA) and REGION link-cost records (which reference ID ranges A..B).

Junction = node shared by >=2 routable ways (or used twice by one way), plus way ends.
Stroke = ways joined end-to-end where exactly two ways with the same highway tag meet.
Within a stroke, IDs increase along the stroke; `rev`=1 means the stroke (and so the
KIWI link direction / MultiLink coordinate order) runs against the OSM way direction.
Output TSV: link_id way_id seg rev from_node to_node highway oneway n_pts length_m
(from/to and oneway are given in KIWI link direction.)
usage: osm_link_ids.py IN.osm.pbf OUT.tsv
"""
import os, sys, pathlib  # noqa: E401  kiwi-tools path bootstrap: makes every src/<area>/ importable, sets KIWI_WORK
_REPO = next(p for p in pathlib.Path(__file__).resolve().parents if (p / "pyproject.toml").is_file())
sys.path[:0] = [str(d) for d in sorted((_REPO / "src").iterdir()) if d.is_dir() and str(d) not in sys.path]
os.environ.setdefault("KIWI_WORK", str(_REPO.parent))  # work folder: inputs and outputs live outside the repo
import sys, math, collections, osmium

ROUTABLE = {'motorway', 'motorway_link', 'trunk', 'trunk_link', 'primary', 'primary_link',
            'secondary', 'secondary_link', 'tertiary', 'tertiary_link', 'unclassified',
            'residential', 'living_street', 'service', 'road'}
NO_ACCESS = {'no', 'private'}

def routable(t):
    h = t.get('highway')
    if h not in ROUTABLE: return False
    if t.get('area') == 'yes': return False
    if t.get('access') in NO_ACCESS or t.get('motor_vehicle') in NO_ACCESS or t.get('motorcar') in NO_ACCESS:
        return False
    if h == 'service' and t.get('service') in ('parking_aisle', 'driveway', 'drive-through'):
        return False
    return True

def oneway(t):
    o = t.get('oneway')
    if o in ('yes', '1', 'true'): return 1
    if o == '-1': return -1
    if t.get('highway') in ('motorway', 'motorway_link') or t.get('junction') in ('roundabout', 'circular'):
        return 1
    return 0

KEEP_TAGS = ('lanes', 'highway', 'junction', 'toll', 'name', 'ref')

class Ways(osmium.SimpleHandler):
    def __init__(self):
        super().__init__(); self.ways = []; self.use = collections.Counter()
    def way(self, w):
        if not routable(w.tags): return
        refs = [n.ref for n in w.nodes]
        if len(refs) < 2: return
        self.ways.append((w.id, refs, w.tags.get('highway'), oneway(w.tags), {k: w.tags.get(k) for k in KEEP_TAGS}))
        self.use.update(refs)

class Coords(osmium.SimpleHandler):
    def __init__(self, need):
        super().__init__(); self.need = need; self.ll = {}
    def node(self, n):
        if n.id in self.need: self.ll[n.id] = (n.location.lat, n.location.lon)

def dist(a, b):
    k = math.cos(math.radians((a[0] + b[0]) / 2))
    return math.hypot((a[0] - b[0]) * 111320, (a[1] - b[1]) * 111320 * k)

def assign(src):
    """Returns (ways, ll, use, segs) where ways[i] = (wid, refs, hw, ow, tags, cuts) and
    segs = list of dict(link_id, wi, seg, rev, a, b) in link-ID order (a,b = vertex idx)."""
    W = Ways(); W.apply_file(src); W.ways.sort(key=lambda x: x[0])
    C = Coords(set(W.use)); C.apply_file(src)
    ways = []
    for wid, refs, hw, ow, tags in W.ways:
        refs = [r for r in refs if r in C.ll]
        if len(refs) < 2: continue
        cuts = [0] + [i for i in range(1, len(refs) - 1) if W.use[refs[i]] > 1] + [len(refs) - 1]
        ways.append((wid, refs, hw, ow, tags, cuts))
    # strokes
    ends = collections.defaultdict(list)
    for i, w in enumerate(ways):
        if w[1][0] == w[1][-1]: continue                    # closed ways stand alone
        ends[w[1][0]].append((i, 0)); ends[w[1][-1]].append((i, 1))
    nb = {}
    for n, es in ends.items():
        if len(es) == 2 and W.use[n] == 2 and es[0][0] != es[1][0] and ways[es[0][0]][2] == ways[es[1][0]][2]:
            (i, ei), (j, ej) = es; nb[(i, ei)] = (j, ej); nb[(j, ej)] = (i, ei)
    seen = set(); strokes = []
    for i in range(len(ways)):
        if i in seen: continue
        # walk back to a stroke start
        cur, end_in = i, 0; guard = set()
        while (cur, end_in) in nb and cur not in guard:
            guard.add(cur); j, ej = nb[(cur, end_in)]; cur, end_in = j, 1 - ej
        start = (cur, end_in)          # enter `cur` at end `end_in`
        stroke = []; cur, ein = start
        while cur not in seen:
            seen.add(cur); rev = ein == 1; stroke.append((cur, rev))
            out_end = 0 if rev else 1
            if (cur, out_end) not in nb: break
            cur, e2 = nb[(cur, out_end)]; ein = e2
        strokes.append(stroke)
    strokes.sort(key=lambda s: min(ways[i][0] for i, _ in s))
    segs = []; lid = 0
    for s in strokes:
        for wi, rev in s:
            cuts = ways[wi][5]; idx = list(range(len(cuts) - 1))
            for sg in (idx[::-1] if rev else idx):
                lid += 1; segs.append(dict(link_id=lid, wi=wi, seg=sg, rev=int(rev), a=cuts[sg], b=cuts[sg + 1]))
    return ways, C.ll, W.use, segs

if __name__ == '__main__':
    src, out = sys.argv[1], sys.argv[2]
    ways, ll, use, segs = assign(src)
    with open(out, 'w') as f:
        f.write('link_id\tway_id\tseg\trev\tfrom_node\tto_node\thighway\toneway\tn_pts\tlength_m\n')
        for s in segs:
            wid, refs, hw, ow, tags, cuts = ways[s['wi']]
            fr, to = refs[s['a']], refs[s['b']]
            if s['rev']: fr, to, ow = to, fr, -ow
            L = sum(dist(ll[refs[i]], ll[refs[i + 1]]) for i in range(s['a'], s['b']))
            f.write(f"{s['link_id']}\t{wid}\t{s['seg']}\t{s['rev']}\t{fr}\t{to}\t{hw}\t{ow}\t{s['b']-s['a']+1}\t{L:.1f}\n")
    print('ways', len(ways), 'links', len(segs), file=sys.stderr)
