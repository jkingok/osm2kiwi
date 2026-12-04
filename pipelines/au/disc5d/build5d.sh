#!/bin/bash
# Disc 5d: REGION cut along level-0 tiles (one region per tile) + ALLDATA region refs rewritten
set -e; cd "${KIWI_WORK:?set KIWI_WORK to the work folder}"; W=build/au/disc5d; P=.venv-kiwi/bin/python3
$P kiwi-tools/src/routing/osm_region.py australia-261127.osm.pbf $W/REGION_AU_TILES.KWI --no-corridors --tile-atoms $W/l0_atoms.pkl --tile-regions-out $W/tile_regions.tsv > $W/region.log 2>&1
$P kiwi-tools/pipelines/wa/steps/region_lookup.py $W/REGION_AU_TILES.KWI $W/region_lookup.tsv
rm -f $W/ALLDATA_work.KWI; cp -c build/au/disc5b/ALLDATA.KWI $W/ALLDATA_work.KWI
(cd kiwi-tools && ../$P src/routing/region_refs.py ../build/au/disc5b/ALLDATA.KWI ../$W/ALLDATA_work.KWI --tiles ../$W/tile_regions.tsv --lookup ../$W/region_lookup.tsv --atoms ../$W/l0_atoms.pkl > ../$W/region_refs.log 2>&1)
PYTHONPATH=kiwi-tools $P kiwi-tools/src/display/kiwi_compact.py $W/ALLDATA_work.KWI $W/ALLDATA.KWI --keep-min-off 1141051392 --data-version 26/12/02/04 > $W/compact.log 2>&1
$P $W/check_tiles.py $W/ALLDATA.KWI $W/REGION_AU_TILES.KWI > $W/check_tiles.log 2>&1
echo BUILD5D_DONE
