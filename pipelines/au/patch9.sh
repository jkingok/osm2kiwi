#!/bin/bash
# patch9.sh - L6 rebuild (connected highways, 8 capitals) + sea fill for open-ocean parcels. Resumable.
set -euo pipefail
cd "$(dirname "$0")"
T=$(cd ../.. && pwd)/kiwi-tools; F=../../ALLDATA.KWI; OUT=ALLDATA_full.KWI; RL=pack3/region_lookup.tsv; BB=112.0,-44.5,154.0,-9.0
export PYTHONPATH=$T KIWI_REGION_LOOKUP=$RL
run() { [ -f ".done9_$1" ] && return 0; [ $SECONDS -gt ${BUDGET:-120} ] && { echo "TIME BUDGET: stop before $1"; exit 3; }; echo "== $1"; shift; "$@" 2>&1 | tail -2; touch ".done9_$STEP"; }
STEP=l6; run l6 python3 $T/src/display/kiwi_build_levels.py $F $OUT pack9/l6_fix.json.gz --append --names pack9/names_L6.json.gz --regions $RL --bbox $BB
for f in $(ls pack9b | grep "^sea_"); do STEP=b_$f; run b_$f python3 $T/src/display/kiwi_build_levels.py $F $OUT pack9b/$f --append --regions $RL --bbox $BB; done
echo PATCH9_DONE
