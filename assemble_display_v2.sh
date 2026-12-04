#!/bin/bash
# Display v2 assemble: v1 recipe (repro/display_commands.md M2) + routable L0 with street address
# records and suburbs, L1-L4 routable frames, Perth L2 sub-parcels routable. Run from kiwi-tools.
set -e
D=../build/display; V=$D/v2
dd if=../ALLDATA.KWI of=$V/ALLDATA_full.KWI bs=4M count=100 2>/dev/null
dd if=../ALLDATA.KWI of=$V/ALLDATA_full.KWI bs=4M skip=100 seek=100 2>/dev/null
cmp ../ALLDATA.KWI $V/ALLDATA_full.KWI
python3 kiwi_build_levels.py ../ALLDATA.KWI $V/ALLDATA_full.KWI \
    $D/lv3456.json.gz $D/lv2.json.gz $D/lv1_0.json.gz $D/lv1_1.json.gz $D/lv1_2.json.gz \
    --names $D/names_L1-6.json.gz --l0-roads $V/roads_v3.json.gz
python3 kiwi_redivide.py $V/ALLDATA_full.KWI 2 77398 2 $D/perth_l2_div4.json.gz $D/names_perthdiv.json.gz $V/l2div_roads_v2.json.gz
for k in 0 1 2; do
  python3 kiwi_build_levels.py ../ALLDATA.KWI $V/ALLDATA_full.KWI $D/lv0_$k.json.gz --append \
      --names $D/names_L0.json.gz --l0-roads $V/roads_v3.json.gz
done
python3 kiwi_compact.py $V/ALLDATA_full.KWI $V/ALLDATA_WA.KWI --drop-tail --data-version 26/11/28/02
python3 alldata_audit.py $V/ALLDATA_WA.KWI ../ALLDATA.KWI
shasum -a 256 $V/ALLDATA_WA.KWI
echo DONE
