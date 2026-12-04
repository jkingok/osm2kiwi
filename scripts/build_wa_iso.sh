#!/bin/bash
# build_wa_iso.sh - assemble the WA disc image from scratch with iso_build.py.
# Run from the work folder ($KIWI_WORK) (macOS or Linux). Every input is overridable by env var;
# anything not given stays as on the reference disc (firmware, voice, pictographs, COVERAGE).
#   ALLDATA=...  REGION=...  IDX_DIR=... (full /IDX set, prunes others)  INDEXDAT=...
#   VERSION_TEXT='COMMENT=ver.R24_V13;'  OUT=build/iso/WA.iso  LIMIT=dvd+r
#   COVERAGE_DIR=build/coverage  (output of gen_coverage_wa.py: replaces every COVERAGE/*.BMP)
set -euo pipefail
cd "$(dirname "$0")/../.." 2>/dev/null || true
[ -f "464210-2900 Aus 24 NZ 13.iso" ] || cd "${KIWI_WORK:-$(dirname "$0")/../..}"
T=${T:-kiwi-tools}
REF="464210-2900 Aus 24 NZ 13.iso"
LAYOUT=${LAYOUT:-build/iso/layout_ref.json}
ALLDATA=${ALLDATA:-build/display/ALLDATA_levels.KWI}
REGION=${REGION:-build/routing/REGION_WA.KWI}
OUT=${OUT:-build/iso/WA_$(date +%y%m%d).iso}
LIMIT=${LIMIT:-dvd+r}
mkdir -p build/iso
[ -f "$LAYOUT" ] || python3 $T/src/disc/iso_build.py layout "$REF" -o "$LAYOUT"
args=(--put "/ALLDATA.KWI=$ALLDATA" --put "/REGION.KWI=$REGION" --size-limit "$LIMIT")
[ -n "${IDX_DIR:-}" ]  && args+=(--put-dir "/IDX=$IDX_DIR" --prune)
[ -n "${INDEXDAT:-}" ] && args+=(--put "/INDEXDAT.KWI=$INDEXDAT")
if [ -n "${COVERAGE_DIR:-}" ]; then
  while IFS= read -r f; do args+=(--put "/${f#$COVERAGE_DIR/}=$f"); done < <(cd . && find "$COVERAGE_DIR/COVERAGE" -name '*.BMP' | LC_ALL=C sort)
fi
[ -n "${VERSION_TEXT:-}" ] && args+=(--version-text "$VERSION_TEXT")
python3 $T/src/disc/iso_build.py build "$LAYOUT" "$OUT" "${args[@]}"
python3 $T/src/disc/iso_profile.py "$OUT" "$OUT.profile.json" >/dev/null
echo "built $OUT ($(du -h "$OUT" | cut -f1)). Burn with: $T/scripts/burn_dvd.sh \"$OUT\""
