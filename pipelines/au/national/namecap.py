#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.13"
# dependencies = []
# ///
"""namecap.py NAMES_IN.json.gz NAMES_OUT.json.gz BOXES_L1-6.json - cap every L1-L4 name frame at CAP (default 90%)
of the factory per-level maximum (preburn_check FMAX: L1 4,858 B, L2 3,354, L3 2,296, L4 1,746).

Drop order, stopping as soon as the frame fits: (1) repeated road names (same text twice in a parcel: the first
kept), (2) road-name labels, last first, (3) place labels, last first (the label builders list places by rank,
so the smallest places go first). Positions and the labels that stay are unchanged."""
import os, sys, pathlib  # noqa: E401  kiwi-tools path bootstrap: makes every src/<area>/ importable, sets KIWI_WORK
_REPO = next(p for p in pathlib.Path(__file__).resolve().parents if (p / "pyproject.toml").is_file())
sys.path[:0] = [str(d) for d in sorted((_REPO / "src").iterdir()) if d.is_dir() and str(d) not in sys.path]
os.environ.setdefault("KIWI_WORK", str(_REPO.parent))  # work folder: inputs and outputs live outside the repo
import json, gzip, collections
from kiwi_build_levels import name_frame

NAME_MAX = {1: 4858, 2: 3354, 3: 2296, 4: 1746}
CAP = float(os.environ.get('NAME_CAP', '0.9'))

def fit(names, limit):
    if len(name_frame(names)) <= limit: return names, 0
    seen = set(); out = []
    for n in names:                               # (1) repeated road names
        if n[0] == 2:
            if n[4] in seen: continue
            seen.add(n[4])
        out.append(n)
    for code in (2, None):                        # (2) road labels, then (3) everything else, last first
        while len(name_frame(out)) > limit:
            idx = [i for i, n in enumerate(out) if (code is None or n[0] == code)]
            if not idx: break
            out.pop(idx[-1])
    return out, len(names) - len(out)

def main(src, dst, boxes):
    level = {str(b['key']): b['level'] for b in json.load(open(boxes))}
    N = json.load(gzip.open(src, 'rt')); st = collections.Counter()
    for k, names in N.items():
        lv = level.get(k)
        if lv in NAME_MAX:
            N[k], dropped = fit(names, int(NAME_MAX[lv] * CAP))
            if dropped: st['L%d parcels' % lv] += 1; st['L%d labels dropped' % lv] += dropped
    json.dump(N, gzip.open(dst, 'wt'), separators=(',', ':'))
    print('namecap', dict(sorted(st.items())))

if __name__ == '__main__':
    main(*sys.argv[1:4])
