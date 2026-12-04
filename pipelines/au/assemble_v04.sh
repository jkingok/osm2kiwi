#!/bin/bash
# assemble_v04.sh - Disc 5 (R26_V04) ALLDATA: Disc 4's ALLDATA_full + L0 parcels whose hidden
# admin records now carry the real state (pack11, kiwi-tools/src/display/l0_admin_state.py).
# Only the changed parcels are re-appended (their slots repointed); everything else is Disc 4's.
set -euo pipefail
cd "$(dirname "$0")"
PRADO=$(cd ../.. && pwd); T=$PRADO/kiwi-tools; F=$PRADO/ALLDATA.KWI
OUT=ALLDATA_v04.KWI; RL=pack3/region_lookup.tsv; BB=112.0,-44.5,154.0,-9.0
export PYTHONPATH=$T KIWI_REGION_LOOKUP=$RL
[ -f .v04_copy ] || { cp -c ALLDATA_full.KWI $OUT; touch .v04_copy; }
for c in $(ls pack11 | sed -n 's/_lv0.json.gz//p' | sort); do
  [ -f .v04_$c ] && continue
  echo "== $c $(date -u +%T)"
  python3 $T/src/display/kiwi_build_levels.py "$F" $OUT pack11/${c}_lv0.json.gz --append --names pack3/${c}_names.json.gz \
      --l0-roads pack11/${c}_l0r.json.gz --regions $RL --bbox $BB 2>&1 | tail -2
  touch .v04_$c
done
# Disc 4 then replaced 791 dense parcels from pack7 (p_*) and de-integrated 28 slots (pack7 deint_l0r +
# pack6 deint_lv0, tools/au_deintegrate.py), in that order: redo both with restated admin records.
if [ ! -f .v04_p ]; then echo "== p $(date -u +%T)"
  python3 $T/src/display/kiwi_build_levels.py "$F" $OUT pack7/p_lv0.json.gz --append --names pack7/p_names.json.gz \
      --l0-roads pack11/p_l0r.json.gz --regions $RL --bbox $BB 2>&1 | tail -2; touch .v04_p; fi
if [ ! -f .v04_deint ]; then echo "== deint $(date -u +%T)"
  KIWI_TOOLS=$T python3 tools/au_deintegrate.py "$F" $OUT pack6/deint_lv0.json.gz pack11/deint_l0r.json.gz $RL 2>&1 | tail -2; touch .v04_deint; fi
# L5 (100 km): highways back into the NSW/Vic and SA parcels (kiwi-tools/src/display/l5_roads.py -> pack12)
if [ ! -f .v04_l5 ]; then echo "== l5 $(date -u +%T)"
  python3 $T/src/display/kiwi_build_levels.py "$F" $OUT pack12/l5_roads.json.gz --append --names pack10/names_L1-6_screen.json.gz \
      --regions $RL --bbox $BB 2>&1 | tail -2; touch .v04_l5; fi
mkdir -p disc5
[ -f .v04_compact ] || { python3 $PRADO/kiwi-tools/src/display/kiwi_compact.py $OUT disc5/ALLDATA.KWI --data-version 26/12/02/04 2>&1 | tail -3; touch .v04_compact; }
echo ASSEMBLE_V04_DONE
