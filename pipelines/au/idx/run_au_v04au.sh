#!/bin/bash
# Australia-only index set (no NZ zones), zone layer + INDEXDAT from idx/zone_table.json
cd "${KIWI_WORK:?set KIWI_WORK to the work folder}"
P=${PYTHON:-kiwi-tools/.venv/bin/python}
O=idx_build/au_set/au_v04au
A="--zones idx_build/au/zones_v04 --zone-table kiwi-tools/src/index/zone_table.json --keep-zones 1-7"
B="$P kiwi-tools/src/index/build_idx.py"
# sad steps share IDX/sad_ids.tsv as a temp file: one at a time
for z in 1 2 3 4 5 6 7; do $B zone $O --zone $z --part sad $A > $O/build/z${z}_sad.log 2>&1 || { echo FAIL z$z sad; exit 1; }; done
echo SAD_DONE
mp() { z=$1; for p in minor poi; do $B zone $O --zone $z --part $p $A > $O/build/z${z}_$p.log 2>&1 || { echo FAIL z$z $p; return 1; }; done; echo zone $z done; }
mp 5 & mp 6 & mp 4 & wait
mp 1 & mp 3 & mp 7 & mp 2 & wait
$B finish $O $A > $O/build/finish.log 2>&1 || { echo FAIL finish; exit 1; }
echo FINISH_OK
for z in 5 6 4; do $B validate $O --zone $z $A > $O/build/v_z$z.out 2>&1 & done; wait
for z in 1 3 7 2; do $B validate $O --zone $z $A > $O/build/v_z$z.out 2>&1 & done; wait
for z in 1 2 3 4 5 6 7; do echo "z$z $(tail -1 $O/build/validate_z00$z.txt)"; done
echo RUN_DONE
