#!/usr/bin/env bash
# make_mock.sh ALLDATA ID [POI_DIR] - build a self-contained nav mock bundle for one disc:
#   mock/ID/index.html   copy of kiwi-tools/src/preview/mock/nav_mock.html (loads only ./tiles/tiles.js)
#   mock/ID/tiles/       per-parcel PNG tiles of ALLDATA (L2-L6 over TILE_BBOX, L0-L1 over TILE_BBOX01)
#   mock/ID/pois/        optional POI review tables (src/index/poi_table.py output, zN.js)
#   mock/ID/BUNDLE.txt   what the bundle was made from
# and points mock/latest at it. Open http://127.0.0.1:8765/mock/latest/ (python3 -m http.server 8765 in the work folder).
# Run from the work folder ($KIWI_WORK). Bundles hold rendered disc data: local only, never commit them.
set -euo pipefail
A=${1:?ALLDATA}; ID=${2:?ID}; POIS=${3:-}
B=mock/$ID; T=$B/tiles
[ -e "$T/tiles.json" ] && { echo "refusing: $T already has tiles (move it aside)" >&2; exit 3; }
mkdir -p "$T"
PY=${PY:-"uv run --quiet"}   # every tool carries PEP 723 metadata
$PY kiwi-tools/src/preview/kiwi_tiles.py "$A" "$T" --levels 2-6 --bbox "${TILE_BBOX:-105,-46,160,-8}" --id "$ID" --base tiles
$PY kiwi-tools/src/preview/kiwi_tiles.py "$A" "$T" --levels 0-1 --bbox "${TILE_BBOX01:-115.6,-32.4,116.2,-31.6}" --id "$ID" --base tiles
cp kiwi-tools/src/preview/mock/nav_mock.html "$B/index.html"
[ -n "$POIS" ] && { mkdir -p "$B/pois"; cp "$POIS"/z*.js "$B/pois/"; }
{ echo "id=$ID"; echo "alldata=$A"; echo "alldata_sha256=$(shasum -a 256 "$A" | cut -c1-16)"; echo "pois=${POIS:-none}"; echo "built=$(date -u +%FT%TZ)"; echo "page=kiwi-tools/src/preview/mock/nav_mock.html $(git -C kiwi-tools rev-parse --short HEAD 2>/dev/null || echo uncommitted)"; } > "$B/BUNDLE.txt"
ln -sfn "$ID" mock/latest
echo "mock bundle: $B  (mock/latest -> $ID)"
