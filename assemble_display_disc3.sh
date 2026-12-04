#!/bin/bash
# Disc 3: v4 + v3 labels (per-car-scale density, ABS ranking) + L0 shape points <= 90% factory
# (non-navigable only) + G-NAF house numbers (Type C) + L2 MLs <= 90% (budget.py ROAD_MAX 1390).
# Cloud: roads_v6 = roads_v5 with L0 from osm_l0_roads.py HOUSE_NUMBERS=gnaf_hn.tsv.gz (POINT_BUDGET 5460).
set -e
D=../build/display; S=$D/safe
dd if=../ALLDATA.KWI of=$S/ALLDATA_full.KWI bs=4M count=100 2>/dev/null
dd if=../ALLDATA.KWI of=$S/ALLDATA_full.KWI bs=4M skip=100 seek=100 2>/dev/null
cmp ../ALLDATA.KWI $S/ALLDATA_full.KWI
python3 kiwi_build_levels.py ../ALLDATA.KWI $S/ALLDATA_full.KWI $S/safe_lv3456.json.gz $S/safe_lv2_v5.json.gz \
    $D/lv1_0.json.gz $D/lv1_1.json.gz $D/lv1_2.json.gz --names $D/labels/names_L1-6_v3.json.gz --l0-roads $S/roads_v6.json.gz
python3 kiwi_redivide.py $S/ALLDATA_full.KWI 2 77398 2 $S/safe_perth_l2_div4.json.gz $D/labels/names_perthdiv_v3.json.gz $S/l2div_roads_safe.json.gz
for k in 0 1 2; do
  python3 kiwi_build_levels.py ../ALLDATA.KWI $S/ALLDATA_full.KWI $D/lv0_$k.json.gz --append \
      --names $D/names_L0.json.gz --l0-roads $S/roads_v6.json.gz
done
python3 kiwi_compact.py $S/ALLDATA_full.KWI $S/ALLDATA_WA_disc3.KWI --drop-tail --data-version 26/11/29/02
