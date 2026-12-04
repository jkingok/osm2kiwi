#!/usr/bin/env bash
# build_disc.sh N - build the candidate image for car Disc N (BUILD_R26.md recipe, DISC_LOG.md version rule).
#
#   bash kiwi-tools/scripts/build_wa_disc.sh 2            # run from the work folder ($KIWI_WORK)
#
# Version rule (the owner, 2026-11-28): Disc 1 = R26_V00, Disc 2 = R26_V01, ...; the ALLDATA data version is
# yy/mm/dd/nn with the build date and the same nn; the INDEXDAT stamp is the build time (UTC).
# Volume id stays 464210-9926 (the unit never shows it).
#
# Inputs (override with environment variables; defaults are the Disc 1 inputs):
#   ALLDATA_SRC   uncompacted ALLDATA from the display stage     build/display/ALLDATA_full.KWI
#   REGION        routing REGION.KWI                             build/routing/REGION_WA_OSM.KWI
#   IDX_DIR       full /IDX set                                  idx_build/wa_set/wa_full/IDX
#   INDEXDAT_SRC  INDEXDAT.KWI before stamping                   idx_build/wa_set/wa_full/INDEXDAT.KWI
#   COVERAGE_DIR  coverage BMPs                                  build/coverage
#   LAYOUT        identity layout (default: regenerated from the factory image with volume id 464210-9926,
#                 because a saved layout holds the absolute image path of the session that made it)
#   DATE=yy/mm/dd (default today, local)   STAMP=YYYY-MM-DDTHH:MM:SS (default now, UTC)
#
# Writes build/discN/{ALLDATA.KWI,INDEXDAT.KWI,inputs.sha256} and build/iso/WA_R26_Vnn_discN.iso, then runs
# iso_audit.py and preburn_check.py --disc N, then renders tiles for the nav mock (make_tiles.sh ->
# build/tiles/discN, build/tiles/latest.js). Never overwrites an existing image, the Disc 1 candidate
# (build/iso/WA_R26_V00_denso.iso) or anything in build/discs/. Does not burn.
set -euo pipefail
N=${1:?usage: build_disc.sh N   (car disc number, 2 or more)}
[[ $N =~ ^[0-9]+$ ]] && (( N >= 2 )) || { echo "disc number must be 2 or more" >&2; exit 2; }
T=kiwi-tools
REF="464210-2900 Aus 24 NZ 13.iso"
[ -f "$REF" ] && [ -d "$T" ] || { echo "run from the work folder ($KIWI_WORK)" >&2; exit 2; }
NN=$(printf %02d $((N - 1)))
TAG="R26_V$NN"
DATE=${DATE:-$(date +%y/%m/%d)}
STAMP=${STAMP:-$(date -u +%Y-%m-%dT%H:%M:%S)}
ALLDATA_SRC=${ALLDATA_SRC:-build/display/ALLDATA_full.KWI}
REGION=${REGION:-build/routing/REGION_WA_OSM.KWI}
IDX_DIR=${IDX_DIR:-idx_build/wa_set/wa_full/IDX}
INDEXDAT_SRC=${INDEXDAT_SRC:-idx_build/wa_set/wa_full/INDEXDAT.KWI}
COVERAGE_DIR=${COVERAGE_DIR:-build/coverage}
LAYOUT=${LAYOUT:-}
W=build/disc$N
OUT=build/iso/WA_${TAG}_disc$N.iso

for f in "$ALLDATA_SRC" "$REGION" "$INDEXDAT_SRC" ${LAYOUT:+"$LAYOUT"}; do [ -f "$f" ] || { echo "missing input: $f" >&2; exit 2; }; done
for d in "$IDX_DIR" "$COVERAGE_DIR"; do [ -d "$d" ] || { echo "missing input dir: $d" >&2; exit 2; }; done
[ -e "$OUT" ] && { echo "refusing to overwrite $OUT (move it aside first)" >&2; exit 3; }
grep -q "^| $N |" $T/docs/DISC_LOG.md && { echo "Disc $N is already in DISC_LOG.md; pick the next number" >&2; exit 3; }

echo "Disc $N: VERSION.TXT COMMENT=ver.$TAG;  data version $DATE/$NN  INDEXDAT stamp $STAMP"
mkdir -p "$W"
if [ -z "$LAYOUT" ]; then
  python3 $T/src/disc/iso_build.py layout "$REF" -o "$W/layout_ref.json"
  python3 $T/src/disc/set_identity.py layout "$W/layout_ref.json" "$W/layout.json" --volume-id 464210-9926
  LAYOUT=$W/layout.json
fi
python3 $T/src/display/kiwi_compact.py "$ALLDATA_SRC" "$W/ALLDATA.KWI" --data-version "$DATE/$NN"
python3 $T/src/disc/set_identity.py indexdat "$INDEXDAT_SRC" "$W/INDEXDAT.KWI" --stamp "$STAMP"
T=$T LAYOUT="$LAYOUT" ALLDATA="$W/ALLDATA.KWI" REGION="$REGION" IDX_DIR="$IDX_DIR" INDEXDAT="$W/INDEXDAT.KWI" \
  COVERAGE_DIR="$COVERAGE_DIR" VERSION_TEXT="COMMENT=ver.$TAG;" OUT="$OUT" LIMIT=dvd-r \
  bash $T/scripts/build_wa_iso.sh
{ echo "# Disc $N inputs, $(date -u +%FT%TZ)  VERSION.TXT $TAG  data version $DATE/$NN  stamp $STAMP"
  shasum -a 256 "$ALLDATA_SRC" "$W/ALLDATA.KWI" "$REGION" "$INDEXDAT_SRC" "$W/INDEXDAT.KWI" "$LAYOUT" "$OUT"
  ( cd "$IDX_DIR" && find . -type f | LC_ALL=C sort | xargs shasum -a 256 | shasum -a 256 | sed 's|-$|IDX_DIR set|' )
  ( cd "$COVERAGE_DIR" && find . -type f | LC_ALL=C sort | xargs shasum -a 256 | shasum -a 256 | sed 's|-$|COVERAGE_DIR set|' )
} > "$W/inputs.sha256"
set +e
python3 $T/src/disc/iso_audit.py "$OUT" "$REF" --json "${OUT%.iso}.audit.json" | tail -3; a=${PIPESTATUS[0]}
python3 $T/src/disc/preburn_check.py "$OUT" "$REF" --skip-audit --disc "$N" --json "${OUT%.iso}.preburn.json"; p=$?
set -e
TILES_OUT=${TILES_OUT:-build/tiles/disc$N}
bash $T/src/legacy/make_tiles.sh "$W/ALLDATA.KWI" "$TILES_OUT" "DISC${N}_$TAG" || echo "tile render failed (not a burn gate)" >&2
echo "image: $OUT"; shasum -a 256 "$OUT"
if (( a == 0 && p == 0 )); then echo "DISC $N CANDIDATE READY (audit CLEAN, preburn ALL PASS). Not burned."
else echo "DISC $N NOT READY: audit exit $a, preburn exit $p" >&2; exit 1; fi
