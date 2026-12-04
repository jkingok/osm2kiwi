#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.13"
# dependencies = []
# ///
"""l0_bg_sizes.py OUT.json REGION_DIRS... - bg frame bytes per L0 parcel (streams region files)."""
import os, sys, pathlib  # noqa: E401  kiwi-tools path bootstrap: makes every src/<area>/ importable, sets KIWI_WORK
_REPO = next(p for p in pathlib.Path(__file__).resolve().parents if (p / "pyproject.toml").is_file())
sys.path[:0] = [str(d) for d in sorted((_REPO / "src").iterdir()) if d.is_dir() and str(d) not in sys.path]
os.environ.setdefault("KIWI_WORK", str(_REPO.parent))  # work folder: inputs and outputs live outside the repo
import sys, json, gzip
import kiwi_build_levels as K
out = {}
for d in sys.argv[2:]:
    for r in json.load(gzip.open(d + '/lv0.json.gz', 'rt')):
        try: out[r['key']] = len(K.bg_frame(r['bg']))
        except OverflowError: out[r['key']] = -1
json.dump(out, open(sys.argv[1], 'w')); print(len(out), 'parcels', sum(1 for v in out.values() if v < 0), 'bg overflow')
