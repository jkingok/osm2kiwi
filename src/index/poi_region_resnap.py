#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.13"
# dependencies = []
# ///
"""poi_region_resnap.py - point every POI's LKID at a link the route planner knows (Disc 5).

Disc 3/4 car evidence: POIs whose LKID is a link in REGION (route-planning network, AU build:
tertiary and above, build/au/link_route_levels.tsv) route; POIs snapped to a service /
residential / unclassified link (not in REGION) preview but give "no route could be found"
(BP, Reddy Express route; BP Karnup, Kmart, Thornlie Square Pharmacy fail - all on service
links). REGION and link IDs are untouched (out of scope); instead each POI whose LKID is not
in REGION gets the REGION link reached first by a shortest-path walk (link lengths, both
directions) from its snapped link over the routable link graph (link_ids.tsv from/to nodes),
within --max-m metres. POIs with no REGION link in reach keep their snapped link. Position
(GDXY), name, category and locality are unchanged.

  python3 src/index/poi_region_resnap.py --link-ids build/au/link_ids.tsv \
      --route-levels build/au/link_route_levels.tsv --in Z/links/pois_linked.csv --out OUT.csv
Adds columns link_id_snap (the original) and resnap_m (path length, blank if unchanged)."""
import os, sys, pathlib  # noqa: E401  kiwi-tools path bootstrap: makes every src/<area>/ importable, sets KIWI_WORK
_REPO = next(p for p in pathlib.Path(__file__).resolve().parents if (p / "pyproject.toml").is_file())
sys.path[:0] = [str(d) for d in sorted((_REPO / "src").iterdir()) if d.is_dir() and str(d) not in sys.path]
os.environ.setdefault("KIWI_WORK", str(_REPO.parent))  # work folder: inputs and outputs live outside the repo
import argparse, bisect, collections, csv, heapq, sys


def load_region(path):
    R = sorted(tuple(map(int, l.split('\t'))) for l in open(path).read().split('\n')[1:] if l.strip())
    starts = [r[0] for r in R]
    def inreg(i):
        k = bisect.bisect_right(starts, i) - 1
        return k >= 0 and R[k][0] <= i <= R[k][1]
    return inreg


def load_graph(path):
    L = {}; N = collections.defaultdict(list)
    for r in csv.DictReader(open(path), delimiter='\t'):
        i = int(r['link_id']); a, b = int(r['from_node']), int(r['to_node'])
        L[i] = (a, b, float(r['length_m'])); N[a].append(i); N[b].append(i)
    return L, N


def nearest_region(lid, L, N, inreg, max_m):
    """Dijkstra over links; cost of entering a link = half of each link's length.
    Ties: lowest cost, then lowest link id (deterministic)."""
    if lid not in L: return None
    best = {lid: 0.0}; h = [(0.0, lid)]
    while h:
        c, x = heapq.heappop(h)
        if c > best.get(x, 1e18): continue
        if inreg(x): return x, c
        if c > max_m: return None
        a, b, ln = L[x]
        for n in (a, b):
            for y in N.get(n, ()):
                nc = c + (ln + L[y][2]) / 2
                if nc < best.get(y, 1e18): best[y] = nc; heapq.heappush(h, (nc, y))
    return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--link-ids', required=True); ap.add_argument('--route-levels', required=True)
    ap.add_argument('--in', dest='inp', nargs='+', required=True); ap.add_argument('--out', nargs='+', required=True)
    ap.add_argument('--max-m', type=float, default=3000.0)
    a = ap.parse_args()
    inreg = load_region(a.route_levels); L, N = load_graph(a.link_ids)
    for inp, out in zip(a.inp, a.out):
        rd = csv.DictReader(open(inp, newline='', encoding='utf-8'))
        cols = rd.fieldnames + ['link_id_snap', 'resnap_m']
        st = collections.Counter(); dist = []
        with open(out, 'w', newline='', encoding='utf-8') as f:
            w = csv.DictWriter(f, cols, lineterminator='\n'); w.writeheader()
            for r in rd:
                r['link_id_snap'] = r['link_id']; r['resnap_m'] = ''
                lid = int(r['link_id']) if r['link_id'] else 0
                if not lid: st['no link'] += 1
                elif inreg(lid): st['already REGION'] += 1
                else:
                    got = nearest_region(lid, L, N, inreg, a.max_m)
                    if got:
                        r['link_id'] = str(got[0]); r['resnap_m'] = '%.0f' % got[1]; r['side'] = ''
                        st['moved to REGION'] += 1; dist.append(got[1])
                    else: st['no REGION link in reach (kept)'] += 1
                w.writerow(r)
        dist.sort()
        med = dist[len(dist) // 2] if dist else 0
        p90 = dist[int(len(dist) * .9)] if dist else 0
        print('%s: %s; path to REGION median %.0f m, p90 %.0f m' % (out, dict(st), med, p90))


if __name__ == '__main__':
    main()
