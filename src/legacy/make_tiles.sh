#!/usr/bin/env bash
# make_tiles.sh ALLDATA OUTDIR ID - pre-rendered per-parcel tiles for the nav mock (docs/nav_mock.html).
# L2-L6 over TILE_BBOX (default all of Australia), L0-L1 over TILE_BBOX01 (default Perth).
# Writes OUTDIR/{L0..L6}/*.png, tiles.json, tiles.js, and copies tiles.js to build/tiles/latest.js
# (base rewritten) so the mock always opens the newest build. Run from the work folder ($KIWI_WORK). Data stays local.
set -euo pipefail
A=${1:?ALLDATA}; OUT=${2:?OUTDIR}; ID=${3:?ID}
[ -e "$OUT/tiles.json" ] && { echo "refusing: $OUT already has tiles (move it aside)" >&2; exit 3; }
BASE="../$OUT"
export PYTHONPATH=kiwi-tools
python3 kiwi-tools/src/preview/kiwi_tiles.py "$A" "$OUT" --levels 2-6 --bbox "${TILE_BBOX:-105,-46,160,-8}" --id "$ID" --base "$BASE"
python3 kiwi-tools/src/preview/kiwi_tiles.py "$A" "$OUT" --levels 0-1 --bbox "${TILE_BBOX01:-115.6,-32.4,116.2,-31.6}" --id "$ID" --base "$BASE"
mkdir -p build/tiles && cp "$OUT/tiles.js" build/tiles/latest.js
python3 - "$OUT/tiles.json" <<'PY'
import json, sys, collections
j = json.load(open(sys.argv[1]))
print('tiles', {L: len(v) for L, v in j['levels'].items()}, 'flags', dict(collections.Counter(f for v in j['levels'].values() for e in v for f in e['flags'])))
PY
