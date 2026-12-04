#!/bin/bash
# Display v3 (safe sizes): v2 + budget.py content for L2-L6 + every parcel <= 90% factory max.
# Cloud: budget.py lv2.json.gz safe_lv2.json.gz; budget.py lv3456.json.gz safe_lv3456.json.gz;
#        budget.py perth_l2_div4.json.gz safe_perth_l2_div4.json.gz; osm_l0_roads.py (ROAD_BUDGET 70000)
#        on wa_mrwa.osm.pbf -> l0_roads_v4 + upper-level frames within factory ML/frame maxima -> roads_v5.json.gz
set -e
D=../build/display; S=$D/safe
dd if=../ALLDATA.KWI of=$S/ALLDATA_full.KWI bs=4M count=100 2>/dev/null
dd if=../ALLDATA.KWI of=$S/ALLDATA_full.KWI bs=4M skip=100 seek=100 2>/dev/null
cmp ../ALLDATA.KWI $S/ALLDATA_full.KWI
python3 kiwi_build_levels.py ../ALLDATA.KWI $S/ALLDATA_full.KWI $S/safe_lv3456.json.gz $S/safe_lv2.json.gz \
    $D/lv1_0.json.gz $D/lv1_1.json.gz $D/lv1_2.json.gz --names $D/names_L1-6.json.gz --l0-roads $S/roads_v5.json.gz
python3 kiwi_redivide.py $S/ALLDATA_full.KWI 2 77398 2 $S/safe_perth_l2_div4.json.gz $D/names_perthdiv.json.gz $S/l2div_roads_safe.json.gz
for k in 0 1 2; do
  python3 kiwi_build_levels.py ../ALLDATA.KWI $S/ALLDATA_full.KWI $D/lv0_$k.json.gz --append \
      --names $D/names_L0.json.gz --l0-roads $S/roads_v5.json.gz
done
python3 kiwi_compact.py $S/ALLDATA_full.KWI $S/ALLDATA_WA_v4.KWI --drop-tail --data-version 26/11/28/04
