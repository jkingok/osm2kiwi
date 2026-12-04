"""region_tiles.py - tile-aligned route-planning regions for osm_region.py (--tile-atoms).

Factory rule (checked on the 2900 disc, 2026-12-02): every level-0 main-map parcel ("tile")
names exactly one level-2 route-planning region, and every route-planning MultiLink in the
tile (attribute bit 4) is a link of that region.  Our first REGION cut regions by node
bisection, so 4,824 tiles straddled 2-4 regions and 49,201 flagged MultiLinks were in a
region other than the first one listed (the unit only uses the first, as far as we know).

What this module does to the level-2 (code 2) build, before upper levels are derived:
  1. atoms = the disc's level-0 parcels (l0_atoms.py).  After the usual bisection, every
     atom goes to the leaf region that holds most of its nodes (an atom without REGION
     nodes: the leaf of the nearest node), and every node moves to its atom's leaf.
     Leaves keep their place in the tree, so the region tree and numbering keep their shape.
  2. a link whose geometry passes through an atom of a third region (neither end node's
     region) is split where the region changes along it: a new REGION node is put at the
     first sample point inside the next region.  The pieces keep the link's ID range; a
     piece that starts inside a link-ID segment shares that segment's ID with the piece
     before it.  The set of link IDs in REGION does not change, only how runs are cut.
Nothing here touches link IDs, road classes or which roads are in REGION.
"""
import os, sys, pathlib  # noqa: E401  kiwi-tools path bootstrap: makes every src/<area>/ importable, sets KIWI_WORK
_REPO = next(p for p in pathlib.Path(__file__).resolve().parents if (p / "pyproject.toml").is_file())
sys.path[:0] = [str(d) for d in sorted((_REPO / "src").iterdir()) if d.is_dir() and str(d) not in sys.path]
os.environ.setdefault("KIWI_WORK", str(_REPO.parent))  # work folder: inputs and outputs live outside the repo
import math, pickle, collections

ORIGIN = (90.0, -50.0)            # main-map coverage reference point (lon, lat)
CELL = (1 / 32, 1 / 48)           # level-0 basic parcel (lon, lat)
SAMPLE = 1 / 10000                # degrees between samples along a link (~10 m)
SPLIT_BASE = 10 ** 12             # node ids of inserted split nodes


class Atoms:
    def __init__(self, path):
        self.atoms = [a for a in pickle.load(open(path, 'rb'))]
        self.grid = collections.defaultdict(list)
        for i, a in enumerate(self.atoms):
            for b in a['slots']:
                c0 = self.cell(b[0] + 1e-9, b[1] + 1e-9); c1 = self.cell(b[2] - 1e-9, b[3] - 1e-9)
                for x in range(c0[0], c1[0] + 1):
                    for y in range(c0[1], c1[1] + 1):
                        self.grid[(x, y)].append((b, i))

    @staticmethod
    def cell(lon, lat):
        return (math.floor((lon - ORIGIN[0]) / CELL[0]), math.floor((lat - ORIGIN[1]) / CELL[1]))

    def of(self, lat, lon):
        """atom index of a point, or None."""
        for b, i in self.grid.get(self.cell(lon, lat), ()):
            if b[0] <= lon < b[2] and b[1] <= lat < b[3]:
                return i
        return None


def assign(leaves, ll, atoms):
    """atom -> leaf index and node -> leaf index (majority of the atom's nodes)."""
    votes = collections.defaultdict(collections.Counter)
    node_atom = {}
    for li, t in enumerate(leaves):
        for n in t.ns:
            a = atoms.of(*ll[n]); node_atom[n] = a
            votes[a][li] += 1
    atom_leaf = {a: c.most_common(1)[0][0] for a, c in votes.items() if a is not None}
    return atom_leaf, node_atom


def nearest_leaf(atoms, atom_leaf, i):
    """leaf for an atom without REGION nodes: ring search over neighbouring basic cells."""
    a = atoms.atoms[i]; b = a['box']
    cx, cy = atoms.cell((b[0] + b[2]) / 2, (b[1] + b[3]) / 2)
    for r in range(1, 400):
        best = None
        for x in range(cx - r, cx + r + 1):
            for y in (cy - r, cy + r) if abs(x - cx) != r else range(cy - r, cy + r + 1):
                for _, j in atoms.grid.get((x, y), ()):
                    if j in atom_leaf:
                        bb = atoms.atoms[j]['box']
                        d = (bb[0] + bb[2] - b[0] - b[2]) ** 2 + (bb[1] + bb[3] - b[1] - b[3]) ** 2
                        if best is None or d < best[0]: best = (d, atom_leaf[j])
        if best: return best[1]
    return 0


def split_links(base, ll, atoms, atom_leaf, leaf_of_node, add_node):
    """Split base links where they pass through a region that is neither end's region.
    Returns the new link list and stats."""
    out = []; st = collections.Counter()
    for l in base:
        pts = l['pts']; eid = l['edge_ids']
        lu, lv = leaf_of_node(l['u']), leaf_of_node(l['v'])
        # samples: (edge index, lat, lon, leaf)
        seq = []
        for e in range(len(pts) - 1):
            (a0, o0), (a1, o1) = pts[e], pts[e + 1]
            # exact: one sample inside every stretch between crossings of the finest tile grid
            # (basic cell / 4, which covers divided sub-parcels), so corner clips are seen too
            fs = {0.0, 1.0}
            for v0, v1, step, org in ((o0, o1, CELL[0] / 4, ORIGIN[0]), (a0, a1, CELL[1] / 4, ORIGIN[1])):
                if v1 == v0: continue
                lo_k, hi_k = sorted(((v0 - org) / step, (v1 - org) / step))
                for k in range(math.floor(lo_k) + 1, math.ceil(hi_k)):
                    fs.add((org + k * step - v0) / (v1 - v0))
            fs = sorted(x for x in fs if 0 <= x <= 1)
            for f0, f1 in zip(fs, fs[1:]):
                if f1 - f0 < 1e-12: continue
                f = (f0 + f1) / 2 if f0 > 0 else 0.0
                for ff in ((0.0, (f0 + f1) / 2) if f0 == 0 else (f,)):
                    la = a0 + (a1 - a0) * ff; lo = o0 + (o1 - o0) * ff
                    ai = atoms.of(la, lo)
                    seq.append((e, ff, la, lo, atom_leaf.get(ai) if ai is not None else None))
        leaves = [s[4] for s in seq if s[4] is not None]
        if all(x in (lu, lv) for x in leaves):
            out.append(l); continue
        st['links split'] += 1
        # cut at every change of leaf along the link
        cuts = []; cur = lu
        for e, f, la, lo, lf in seq:
            if lf is None or lf == cur or (e == 0 and f == 0): continue
            cuts.append((e, f, la, lo, lf)); cur = lf
        prev_node, prev_e = l['u'], 0; start_pts = [pts[0]]
        pieces = []
        for e, f, la, lo, lf in cuts:
            e1 = e if f > 0 else e - 1              # last edge (partly) in the piece
            if e1 < prev_e: st['cuts skipped'] += 1; continue
            nid = add_node((la, lo), lf); st['split nodes'] += 1
            seg_pts = start_pts + pts[prev_e + 1:e + 1] + ([(la, lo)] if f > 0 else [])
            pieces.append((prev_node, nid, prev_e, e1, seg_pts))
            prev_node, prev_e = nid, e; start_pts = [(la, lo)]
        pieces.append((prev_node, l['v'], prev_e, len(pts) - 2, start_pts + pts[prev_e + 1:]))
        for u, v, e0, e1, p in pieces:
            ids = eid[e0:e1 + 1]
            q = dict(l); q.update(u=u, v=v, A=min(ids), B=max(ids), pts=p, split=True,
                                  edge_ids=None, length=sum(dist(x, y) for x, y in zip(p, p[1:])))
            out.append(q); st['pieces'] += 1
    return out, st


def dist(a, b):
    la = math.radians((a[0] + b[0]) / 2)
    return math.hypot((b[0] - a[0]) * 111320, (b[1] - a[1]) * 111320 * math.cos(la))


def apply(tree, leaves, base, ll, atoms_path, adj_of):
    """Re-cut the level-2 leaves along level-0 tiles.  Mutates leaves' and ancestors' node
    sets; returns (new base links, adj0, atom -> leaf index, stats)."""
    atoms = Atoms(atoms_path)
    atom_leaf, node_atom = assign(leaves, ll, atoms)
    st = collections.Counter(atoms_with_nodes=len(atom_leaf))
    for i, a in enumerate(atoms.atoms):
        if i not in atom_leaf and a['road']:
            atom_leaf[i] = nearest_leaf(atoms, atom_leaf, i); st['road atoms without REGION nodes'] += 1
    node_leaf = {}
    for li, t in enumerate(leaves):
        for n in t.ns:
            a = node_atom[n]; node_leaf[n] = atom_leaf.get(a, li)
            if node_leaf[n] != li: st['nodes moved'] += 1
            if a is None: st['nodes outside any tile'] += 1
    nxt = [SPLIT_BASE]
    def add_node(p, lf):
        n = nxt[0]; nxt[0] += 1; ll[n] = p; node_leaf[n] = lf; return n
    base, s2 = split_links(base, ll, atoms, atom_leaf, lambda n: node_leaf[n], add_node)
    st.update(s2)
    # rebuild leaf node sets and every ancestor's (union of children)
    by = collections.defaultdict(list)
    adj0 = adj_of(base)
    for n in adj0: by[node_leaf[n]].append(n)
    for li, t in enumerate(leaves): t.ns = sorted(by.get(li, []))
    def up(t):
        if t.kids: t.ns = sorted(n for c in t.kids for n in up(c))
        return t.ns
    up(tree)
    st['empty leaves'] = sum(1 for t in leaves if not t.ns)
    st['max leaf nodes'] = max(len(t.ns) for t in leaves)
    return base, adj0, atom_leaf, atoms, st
