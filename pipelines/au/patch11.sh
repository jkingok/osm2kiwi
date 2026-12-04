#!/bin/bash
# patch11.sh - L1-L6 roads with integrated-parcel fix + edge priority (pack11), screen labels; re-apply L6 fix + L1-5 sea. Resumable.
set -euo pipefail
cd "$(dirname "$0")"
T=$(cd ../.. && pwd)/kiwi-tools; F=../../ALLDATA.KWI; OUT=ALLDATA_full.KWI; RL=pack3/region_lookup.tsv; BB=112.0,-44.5,154.0,-9.0; K=pack11
export PYTHONPATH=$T KIWI_REGION_LOOKUP=$RL
run() { [ -f ".done11_$1" ] && return 0; [ $SECONDS -gt ${BUDGET:-120} ] && { echo "TIME BUDGET: stop before $1"; exit 3; }; echo "== $1"; local s=$1; shift; "$@" 2>&1 | tail -2; touch ".done11_$s"; }
run L2_6 python3 $T/src/display/kiwi_build_levels.py $F $OUT $K/safe_lv3456.json.gz $K/safe_lv2.json.gz --append --names pack10/names_L1-6_screen.json.gz --regions $RL --bbox $BB
for i in 0 1 2 3; do run L1_$i python3 $T/src/display/kiwi_build_levels.py $F $OUT $K/safe_lv1_$i.json.gz --append --names pack10/names_L1-6_screen.json.gz --regions $RL --bbox $BB; done
run l6 python3 $T/src/display/kiwi_build_levels.py $F $OUT pack9/l6_fix.json.gz --append --names pack9/names_L6.json.gz --regions $RL --bbox $BB
for f in $(ls pack9b | grep "^sea_L1"); do run b_$f python3 $T/src/display/kiwi_build_levels.py $F $OUT pack9b/$f --append --regions $RL --bbox $BB; done
echo PATCH11_DONE
