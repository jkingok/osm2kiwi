#!/bin/bash
# assemble_au.sh - national (AU, no NZ) ALLDATA from the open-data content in pack3/ (built on a separate Linux machine).
# Resumable: each step leaves a .done marker. Factory ALLDATA is read on this machine only.
set -euo pipefail
cd "$(dirname "$0")"
PRADO=$(cd ../.. && pwd); T=$PRADO/kiwi-tools; F=$PRADO/ALLDATA.KWI
K=pack3; OUT=ALLDATA_full.KWI; BB=112.0,-44.5,154.0,-9.0; RL=$K/region_lookup.tsv
export PYTHONPATH=$T KIWI_REGION_LOOKUP=$RL
py() { python3 "$@"; }
step() { [ -f ".done_$1" ] && return 0; [ $SECONDS -gt ${BUDGET:-120} ] && { echo "TIME BUDGET: stopping before $1"; exit 3; }; echo "== $1 $(date -u +%T)"; shift; "$@"; touch ".done_$STEPNAME"; }
run() { STEPNAME=$1; step "$@"; }
[ -f .done_copy ] || { cp "$F" $OUT; touch .done_copy; }
run L2_6 py $T/src/display/kiwi_build_levels.py "$F" $OUT $K/safe_lv3456.json.gz $K/safe_lv2.json.gz --names $K/names_L1-6.json.gz --regions $RL --bbox $BB
for i in 0 1 2 3; do run L1_$i py $T/src/display/kiwi_build_levels.py "$F" $OUT $K/safe_lv1_$i.json.gz --append --names $K/names_L1-6.json.gz --regions $RL --bbox $BB; done
[ -n "${UPPER_ONLY:-}" ] && exit 0
for c in $(ls $K | sed -n 's/_lv0.json.gz//p' | sort); do
  run L0_$c py $T/src/display/kiwi_build_levels.py "$F" $OUT $K/${c}_lv0.json.gz --append --names $K/${c}_names.json.gz --l0-roads $K/${c}_l0r.json.gz --regions $RL --bbox $BB
done
echo "ALLDATA_full $(stat -c %s $OUT 2>/dev/null || stat -f %z $OUT) bytes"
