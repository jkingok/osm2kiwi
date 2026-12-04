#!/bin/bash
set -e; cd "${KIWI_WORK:?set KIWI_WORK to the work folder}"; W=build/au/disc4; T=kiwi-tools; M=build/au/.fin11_
export PYTHONPATH=kiwi-tools
[ -f ${M}idx ] || { python3 $T/src/disc/set_identity.py indexdat idx_build/au_set/au_full/INDEXDAT.KWI $W/INDEXDAT.KWI --stamp $(date -u +%Y-%m-%dT%H:%M:%S); touch ${M}idx; }
[ -f ${M}compact ] || { python3 $T/src/display/kiwi_compact.py build/au/ALLDATA_full.KWI $W/ALLDATA.KWI --data-version 26/11/30/03 2>&1 | tail -3; touch ${M}compact; }
[ -f ${M}iso ] || { LAYOUT=$W/layout.json ALLDATA=$W/ALLDATA.KWI REGION=build/au/REGION_AU_OSM.KWI IDX_DIR=idx_build/au_set/au_full/IDX INDEXDAT=$W/INDEXDAT.KWI COVERAGE_DIR=build/au/coverage VERSION_TEXT='COMMENT=ver.R26_V03;' OUT=build/au/AU_R26_V03_disc4.iso LIMIT=dvd-r bash $T/scripts/build_wa_iso.sh 2>&1 | tail -15; touch ${M}iso; }
echo FINISH10_DONE
