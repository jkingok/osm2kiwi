#!/usr/bin/env bash
# build_all.sh - build a national (Australia) KIWI disc image from pinned public inputs and your factory disc.
#
#   pipelines/au/build_all.sh PROFILE [STAGE...]
#     PROFILE = a disc profile, e.g. pipelines/au/discs/disc6.env (or discs/test_perth.env for a small test area)
#     STAGE   = fetch check params conflate routing extract levels index street map disc release verify (default: all, in order)
#               (older names still work: factory = params, assemble = map disc)
#
# The factory disc is needed twice, and only for what the map cannot do without:
#   params  reads the disc parameters once (src/disc/disc_params.py): the parcel grid and headers, the index manifest
#           and the coverage pictures, into WORK/params; or, with DISC_PARAMS, uses an existing parameters folder and
#           reads no disc at all. Every stage up to and including `map` works from these parameters, not the disc.
#   map     the common map: ALLDATA.KWI without any factory content (src/display/kiwi_compact.py --drop-tail), REGION,
#           INDEXDAT, coverage pictures, /ZSOURCE. It is the same whichever factory disc finishes it.
#   disc    finishes the common map for each factory disc in FACTORY_DISCS (src/disc/disc_bind.py adds that disc's
#           Denso support records to ALLDATA.KWI), builds its image from that disc's layout, audits it and runs the
#           pre-burn gate against it. With one disc the image is WORK/disc/ISO_NAME; with more, every disc's is
#           WORK/disc/<part number>/<ISO_NAME without .iso>_<part number>.iso.
#   release one shareable release per factory disc (one disc: WORK/release; more: WORK/release/<part number>).
#
# Environment (all optional):
#   KIWI_WORK  work folder holding the inputs listed in the profile's INPUTS file (default: the folder above kiwi-tools)
#   WORK       output folder; use a new, empty one for a clean rebuild (default: $KIWI_WORK/build_<profile name>)
#   PYTHON     interpreter with the pinned packages (default: kiwi-tools/.venv/bin/python from `uv sync`)
#   JOBS       parallel jobs for the sharded steps (default: 3; each needs about 5 GB)
#   RELEASE_DIR  where the release stage puts what you may share (default: WORK/release); RELEASE_SELFTEST=0 skips its check;
#                RELEASE_COMPRESS=xz (default), zstd (downloaders need Python 3.14+ or the zstandard package) or zlib
#   MAP_VERSION=Rnn_Vnn, MAP_DATE=YYYY-MM-DD  build with this version / date instead of the profile's (src/disc/disc_stamps.py)
#   FACTORY_DISCS  the factory disc images in KIWI_WORK to finish the map for, separated by ";" (default: the profile's,
#                  else "464210-2900 Aus 24 NZ 13.iso"); the parameters are read from the first (only it needs the
#                  checksum in the profile's INPUTS); the images and releases are alike for every disc
#   DISC_TAG       1: put the factory disc's tag in VERSION.TXT (COMMENT=ver.A13_R26_V05; for factory R24_V13); 0: don't.
#                  Default: on with more than one factory disc, off with one (the published discs keep their 20 bytes)
#   DISC_PARAMS    an existing disc parameters folder (an earlier build's WORK/params, or disc_params.py extract):
#                  the build then needs no factory disc until the `disc` stage
#   DETAIL_LIMITS  the pre-burn gate's per-parcel detail limits (src/core/detail_limits.py), e.g. car-2026-12,L0.mls=1100;
#                  default: the profile's DETAIL_LIMITS, else the newest limit set. Changes the gate's verdict, not the disc.
# Every stage writes only inside WORK and leaves a marker (WORK/.done_<stage>); a stage that is asked for again
# is re-run from scratch. Nothing here reads the clock: version strings and stamps come from the profile, and are written
# the same everywhere (VERSION.TXT, ALLDATA data version, INDEXDAT stamp, coverage pictures and credits page). When the
# fetch stage had to use newer inputs than the recorded originals, the disc is a different map and gets its own identity:
# the next version (R26_V04 -> R26_V05) and the OpenStreetMap extract's own date (src/disc/disc_stamps.py).
set -euo pipefail
export LC_ALL=C TZ=UTC PYTHONHASHSEED=0 PYTHONDONTWRITEBYTECODE=1
REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
PROFILE="${1:?usage: build_all.sh PROFILE [STAGE...]   (e.g. pipelines/au/discs/disc6.env)}"; shift
[ -f "$PROFILE" ] || PROFILE="$REPO/$PROFILE"
[ -f "$PROFILE" ] || { echo "no such profile: $PROFILE" >&2; exit 2; }
U_DETAIL_LIMITS="${DETAIL_LIMITS:-}"            # from the environment: overrides the profile's
U_FACTORY_DISCS="${FACTORY_DISCS:-}" U_DISC_PARAMS="${DISC_PARAMS:-}"
# shellcheck disable=SC1090
source "$PROFILE"
DETAIL_LIMITS="${U_DETAIL_LIMITS:-${DETAIL_LIMITS:-}}"   # empty = the newest set (detail_limits.py DEFAULT)
FACTORY_DISCS="${U_FACTORY_DISCS:-${FACTORY_DISCS:-464210-2900 Aus 24 NZ 13.iso}}"
DISC_PARAMS="${U_DISC_PARAMS:-${DISC_PARAMS:-}}"
: "${DISC:?}" "${VERSION_TEXT:?}" "${DATA_VERSION:?}" "${VOLUME_ID:?}" "${INDEXDAT_STAMP:?}" "${COVERAGE_TAG:?}"
KIWI_WORK="${KIWI_WORK:-$(cd "$REPO/.." && pwd)}"; export KIWI_WORK
WORK="${WORK:-$KIWI_WORK/build_$(basename "$PROFILE" .env)}"
PYTHON="${PYTHON:-$REPO/.venv/bin/python}"
JOBS="${JOBS:-3}"
BBOX="${BBOX:-112.0,-44.5,154.0,-9.0}"          # all of Australia as on the factory disc
USE_MRWA="${USE_MRWA:-0}"
SIZE_LIMIT="${SIZE_LIMIT:-dvd-r}"; ISO_NAME="${ISO_NAME:-AU_disc$DISC.iso}"
COVERAGE_CREDITS="${COVERAGE_CREDITS:-1}"   # 1 = coverage page 2 is the credits page with the map version and date
INPUTS="$REPO/${INPUTS:-pipelines/au/inputs.sha256}"
inputs_used() {   # after the fetch stage: the files it chose (originals, or the latest versions it fell back to)
  [ -f "$WORK/fetched.env" ] || return 0
  # shellcheck disable=SC1091
  source "$WORK/fetched.env"
  PBF_IN="$KIWI_WORK/${PBF_FILE:-australia-261127.osm.pbf}"; GNAF="$KIWI_WORK/${GNAF_FILE:-g-naf_nov26_allstates_gda2020_psv_120.zip}"
  INPUTS="$INPUTS_USED"; MRWA_SHA_FILE="$MRWA_USED"
  PBF="$PBF_IN"; [ "$USE_MRWA" = 1 ] && PBF="$C/au_mrwa.osm.pbf"
  return 0
}
PBF_IN="$KIWI_WORK/${PBF_FILE:-australia-261127.osm.pbf}"
GNAF="$KIWI_WORK/${GNAF_FILE:-g-naf_nov26_allstates_gda2020_psv_120.zip}"
ABS_SAL="$KIWI_WORK/${ABS_SAL_FILE:-opendata/abs/2021_GCP_SAL_for_AUS_short-header.zip}"
ABS_LGA="$KIWI_WORK/${ABS_LGA_FILE:-opendata/abs/2021_GCP_LGA_for_AUS_short-header.zip}"
MRWA_DIR="$KIWI_WORK/${MRWA_DIR:-opendata/mrwa}"
IFS=';' read -r -a DISCS <<< "$FACTORY_DISCS"
REF="$KIWI_WORK/${DISCS[0]}"                       # the first factory disc: parameters, and the build's own image
part_of() { local b; b=$(basename "$1" .iso); printf '%s' "${b%% *}"; }   # "464210-2900 Aus 24 NZ 13.iso" -> 464210-2900
WA_BBOX=112.5,-35.5,129.0,-13.5                   # Main Roads WA data covers Western Australia only

S="$REPO/pipelines/au/steps"; N="$REPO/pipelines/au/national"; WS="$REPO/pipelines/wa/steps"
F="$WORK/params"; B="$WORK/boxes"; C="$WORK/conflate"; R="$WORK/routing"; X="$WORK/extract"
if [ -n "$DISC_PARAMS" ]; then case "$DISC_PARAMS" in /*) F="$DISC_PARAMS";; *) F="$KIWI_WORK/$DISC_PARAMS";; esac; fi
L="$WORK/levels"; T="$WORK/street"; I="$WORK/index"; D="$WORK/disc"
FULL_BBOX=112.0,-44.5,154.0,-9.0
PBF="$PBF_IN"; [ "$USE_MRWA" = 1 ] && PBF="$C/au_mrwa.osm.pbf"

log() { printf '\n=== [%s] %s\n' "$(date -u +%H:%M:%S)" "$*"; }
py()  { "$PYTHON" "$@"; }
sha() { if command -v sha256sum >/dev/null; then sha256sum "$@"; else shasum -a 256 "$@"; fi; }
fresh() { rm -rf "$1"; mkdir -p "$1"; }
P_VERSION_TEXT=$VERSION_TEXT P_DATA_VERSION=$DATA_VERSION P_INDEXDAT_STAMP=$INDEXDAT_STAMP P_COVERAGE_TAG=$COVERAGE_TAG
U_MAP_VERSION="${MAP_VERSION:-}" U_MAP_DATE="${MAP_DATE:-}"   # what the user asked for; set_stamps sets MAP_VERSION/MAP_DATE
set_stamps() {   # VERSION_TEXT, DATA_VERSION, INDEXDAT_STAMP, COVERAGE_TAG, MAP_VERSION, MAP_DATE for this build
  local s; s=$(py "$REPO/src/disc/disc_stamps.py" --version-text "$P_VERSION_TEXT" --data-version "$P_DATA_VERSION" \
     --indexdat-stamp "$P_INDEXDAT_STAMP" --coverage-tag "$P_COVERAGE_TAG" --reproducing "${FETCH_ORIGINAL:-1}" \
     --pbf "$PBF_IN" --version "$U_MAP_VERSION" --date "$U_MAP_DATE")
  eval "$s"
  [ -z "$STAMPS_NOTE" ] || log "stamps differ from the profile's: $STAMPS_NOTE"
}

stage_fetch() {
  log "fetch: public inputs (everything except your factory disc image), checked against ${INPUTS#$REPO/}"
  py "$S/fetch_inputs.py" "$KIWI_WORK" --inputs "$INPUTS" --out "$WORK" $([ "$USE_MRWA" = 1 ] && echo --mrwa) \
     $([ -n "$DISC_PARAMS" ] && echo --no-disc) \
     --mrwa-sha "$REPO/${MRWA_SHA:-pipelines/wa/mrwa.sha256}" ${MIRROR:+--mirror "$MIRROR"}
  inputs_used; set_stamps
}

stage_check() {
  log "check: inputs (${INPUTS#$REPO/}) and toolchain"
  [ "${FETCH_ORIGINAL:-1}" = 1 ] || echo "WARNING: some inputs are newer than the recorded originals (see the fetch stage); this disc will differ from the published one, so it is built as $MAP_VERSION, dated $MAP_DATE"
  if [ -n "$DISC_PARAMS" ]; then                 # the factory disc is checked by the disc stage
    grep -v '\.iso$' "$INPUTS" | (cd "$KIWI_WORK" && sha -c -)
  else
    (cd "$KIWI_WORK" && sha -c "$INPUTS")
  fi
  if [ "$USE_MRWA" = 1 ]; then
    (cd "$MRWA_DIR" && sha -c "${MRWA_SHA_FILE:-$REPO/${MRWA_SHA:-pipelines/wa/mrwa.sha256}}")
    command -v osmium >/dev/null || { echo "USE_MRWA=1 needs osmium-tool (brew/apt install osmium-tool)" >&2; exit 2; }
  fi
  py "$WS/check_env.py"
}

stage_params() {
  if [ -n "$DISC_PARAMS" ]; then
    [ -f "$F/disc_params.json" ] || { echo "DISC_PARAMS=$DISC_PARAMS: no disc_params.json there" >&2; exit 2; }
    log "params: using $F (no factory disc read); parcel boxes for $BBOX"
  else
    log "params: disc parameters from $(basename "$REF") (structure only, read once); parcel boxes for $BBOX"
    fresh "$F"
    py "$REPO/src/disc/disc_params.py" extract "$REF" "$F"
  fi
  py "$REPO/src/disc/disc_params.py" show "$F"
  (cd "$F" && grep -v ' ALLDATA.KWI$' "$REPO/pipelines/wa/factory_files.sha256" | sha -c -) \
    || echo "WARNING: the index manifest differs from the recorded factory disc (464210-2900): this map will not match the published checksums"
  fresh "$B"
  py "$S/export_boxes_au.py" "$F/ALLDATA.KWI" "$B" --bbox "$BBOX"
}

stage_conflate() {
  fresh "$C"
  if [ "$USE_MRWA" = 1 ]; then
    log "conflate: Main Roads WA open data into the Australia extract"
    osmium extract -b "$WA_BBOX" "$PBF_IN" -o "$C/wa_clip.osm.pbf" --overwrite
    py "$S/mrwa_conflate.py" "$C/wa_clip.osm.pbf" "$MRWA_DIR" - "$C" "$JOBS" --apply-to "$PBF_IN" --out au_mrwa.osm.pbf
    rm -f "$C/wa_clip.osm.pbf"
  else
    log "conflate: skipped (USE_MRWA=0)"
  fi
}

stage_routing() {
  log "routing: national link IDs, provisional REGION, route levels, region lookup"
  fresh "$R"
  py "$REPO/src/routing/osm_link_ids.py" "$PBF" "$R/link_ids.tsv"
  py "$REPO/src/routing/osm_region.py" "$PBF" "$R/REGION_provisional.KWI" --no-corridors
  py "$WS/link_route_levels.py" "$PBF" "$R/link_route_levels.tsv"
  py "$WS/region_lookup.py" "$R/REGION_provisional.KWI" "$R/region_lookup.tsv"
}

stage_extract() {
  log "extract: display features, coast/land/state borders, street-level extras, places, localities, ABS ranks"
  fresh "$X"
  ( cd "$X"
    py "$N/osm_extract_display_au.py" "$PBF"                  # features.pkl (roads, ferries, areas, states)
    py "$WS/coast.py" "$PBF"                                  # coast.pkl
    py "$N/au_land_assemble.py"                               # wa_land.pkl (land) + au_border.pkl (states, borders)
    py "$WS/extract_l0extra.py" "$PBF"                        # l0extra.pkl (buildings, rail, waterways)
    py "$REPO/src/display/extract_places.py" "$PBF"           # places.pkl
    py "$REPO/src/display/adm_extract.py" "$PBF" localities.pkl
    mkdir -p abs
    unzip -q -j -o "$ABS_SAL" '*/2021Census_G01_AUST_SAL.csv' 'Metadata/2021Census_geog_desc_1st_2nd_3rd_release.xlsx' -d abs
    unzip -q -j -o "$ABS_LGA" '*/2021Census_G01_AUST_LGA.csv' -d abs
    py "$REPO/pipelines/au/aucode_abs_au.py" abs/2021Census_G01_AUST_SAL.csv abs/2021Census_G01_AUST_LGA.csv \
       abs/2021Census_geog_desc_1st_2nd_3rd_release.xlsx       # place_rank_au.pkl
    py "$N/au_extra_links.py" "$R/link_ids.tsv" extra_links.pkl   # non-routable display links (IDs from 3,000,001)
  )
}

routable_links() {   # routable links of the whole extract, built once (street shards and upper-level frames reuse them)
  [ -f "$R/links.pkl" ] || KIWI_ROUTE_LEVELS="$R/link_route_levels.tsv" py "$REPO/src/display/osm_l0_roads.py" --dump-links "$PBF" "$R/link_ids.tsv" "$R/links.pkl"
}

link_extract() { for f in features.pkl coast.pkl wa_land.pkl au_border.pkl states.pkl l0extra.pkl places.pkl localities.pkl place_rank_au.pkl extra_links.pkl; do ln -sf "$X/$f" "$1/$f"; done; }

stage_levels() {
  log "levels: L1-L6 content, budgets, national road order, background caps, labels, L5 highways, L6 view"
  fresh "$L"; link_extract "$L"
  ( cd "$L"; BX="$B/au_boxes_L1-6.json"
    py "$N/osm_levels_au.py" "$BX" lv3456.json.gz 3,4,5,6 &
    py "$N/osm_levels_au.py" "$BX" lv2.json.gz 2 &
    wait
    for k in 0 1 2 3; do py "$N/osm_levels_au.py" "$BX" "lv1_$k.json.gz" 1 "$k/4" & [ $(( (k + 1) % JOBS )) = 0 ] && wait; done; wait
    for f in lv3456 lv2 lv1_0 lv1_1 lv1_2 lv1_3; do
      py "$WS/canonical_content.py" "$f.json.gz" "$f.json.gz"                 # platform-independent piece order
      py "$N/budget_au.py" "$f.json.gz" "safe_$f.json.gz"                      # factory per-parcel maxima
      py "$N/bgcap.py" "safe_$f.json.gz" "bg_$f.json.gz"                        # background frames <= 90% FMAX
      py "$N/road_global.py" "$f.json.gz" "bg_$f.json.gz" "cap_$f.json.gz" "$BX"      # one national road keep order
    done
    py "$REPO/src/display/l5_roads.py" "$F/ALLDATA.KWI" cap_lv3456.json.gz l5.json.gz
    py "$N/l6_view.py" "$BX" cap_lv3456.json.gz l6.json.gz names_L6.json.gz
    py "$S/override.py" cap_lv3456.json.gz final_lv3456.json.gz l5.json.gz l6.json.gz
    for f in lv2 lv1_0 lv1_1 lv1_2 lv1_3; do ln -sf "cap_$f.json.gz" "final_$f.json.gz"; done
    py "$REPO/src/display/osm_names.py" "$BX" names_raw.json.gz 1,2,3,4,5,6
    py "$REPO/pipelines/au/aucode_thin_screen.py" names_raw.json.gz names_screen.json.gz "$BX"   # ABS-ranked, spaced per car screen
    py "$N/namecap.py" names_screen.json.gz names_cap.json.gz "$BX"                            # L1-L4 name frames <= 90% FMAX
    py "$S/override.py" names_cap.json.gz names_L1-6.json.gz names_L6.json.gz
  )
  log "levels: routable road frames with link IDs for L1-L4 (the unit draws the route line on them)"
  routable_links
  ( cd "$L"
    for lv in 1 2 3 4; do
      LEVEL=$lv LOCALITIES=localities.pkl STATES=states.pkl EXTRA_PKL=extra_links.pkl LINKS_PKL="$R/links.pkl" \
      KIWI_ROUTE_LEVELS="$R/link_route_levels.tsv" \
        py "$REPO/src/display/osm_l0_roads.py" "$PBF" "$B/au_boxes_L1-6.json" "$R/region_lookup.tsv" "upper_L$lv.json.gz" - > "upper_L$lv.log" 2>&1 &
      [ $((lv % 2)) = 0 ] && wait
    done; wait
    for lv in 1 2 3 4; do tail -2 "upper_L$lv.log"; done
    py -c "import json,gzip,sys; d={}; [d.update(json.load(gzip.open('upper_L%d.json.gz' % l,'rt'))) for l in (1,2,3,4)]; json.dump(d, gzip.open('upper_l0r.json.gz','wt'))" )
}

stage_index() {
  log "index: G-NAF per state, OSM POIs, zones, link snap, POI re-snap to route-planning links, Australia-only index"
  fresh "$I"; local IX="$REPO/src/index" OD="$REPO/src/opendata" bb=()
  [ "$BBOX" != "$FULL_BBOX" ] && bb=(--bbox "$BBOX")
  for st in WA NT SA QLD NSW ACT VIC TAS OT; do
    parts=1; case $st in NSW|VIC) parts=2;; QLD) parts=4;; esac
    py "$OD/gnaf_extract.py" --zip "$GNAF" --state $st --parts $parts --out "$I/opendata/$st" "${bb[@]+"${bb[@]}"}"
  done
  py "$OD/osm_poi_extract.py" --osm "$PBF" --out "$I/osm" --procs "$JOBS"
  py "$IX/minor_osm.py" extract "$PBF" "$I/osm/osm_cache.pkl"
  py "$IX/au_split.py" grid  --opendata "$I/opendata" --out "$I/zones" --disc "$F"
  for z in 1 2 3 4 5 6 7; do py "$IX/au_split.py" gnaf --opendata "$I/opendata" --out "$I/zones" --disc "$F" --zone $z; done
  py "$IX/au_split.py" pois  --pois "$I/osm/pois.csv" --out "$I/zones" --disc "$F"
  py "$IX/au_split.py" cache --cache "$I/osm/osm_cache.pkl" --out "$I/zones" --disc "$F"
  py "$IX/link_snap.py" --pbf "$PBF" --link-ids "$R/link_ids.tsv" --opendata "$I/zones/z001/opendata" --out "$I/links" \
     --geom "$I/links/link_geom.npz" --geometry-only --rebuild
  for z in 1 2 3 4 5 6 7; do Z="$I/zones/z00$z"
    py "$IX/link_snap.py" --pbf "$PBF" --link-ids "$R/link_ids.tsv" --opendata "$Z/opendata" --out "$Z/links" \
       --geom "$I/links/link_geom.npz" --subset --chunk 1000000 --procs "$JOBS"
    mv "$Z/links/pois_linked.csv" "$Z/links/pois_linked_snap.csv"          # POIs routed only from REGION links (Disc 4)
    py "$IX/poi_region_resnap.py" --link-ids "$R/link_ids.tsv" --route-levels "$R/link_route_levels.tsv" \
       --in "$Z/links/pois_linked_snap.csv" --out "$Z/links/pois_linked.csv"
  done
  py "$IX/zone_table.py" extract "$F" "$I/zone_table.json"                 # zone layer values from your own disc
  py "$IX/build_idx.py" all "$I/set" --zones "$I/zones" --geom "$I/links/link_geom.npz" --link-ids "$R/link_ids.tsv" \
     --disc "$F" --zone-table "$I/zone_table.json" --keep-zones 1-7
}

bbox_of() { py -c "import json,sys; b=json.load(open(sys.argv[1])); print('%.4f,%.4f,%.4f,%.4f' % (min(x['box'][0] for x in b)-.02, min(x['box'][1] for x in b)-.02, max(x['box'][2] for x in b)+.02, max(x['box'][3] for x in b)+.02))" "$1"; }

street_region() {   # one regional shard of level 0: content, background caps, routable roads
  local r="$1" bb; bb=$(bbox_of "$r/boxes.json")
  ( cd "$r"
    py "$N/osm_levels_au.py" boxes.json lv0_raw.json.gz 0
    py "$WS/canonical_content.py" lv0_raw.json.gz lv0_raw.json.gz
    py "$N/bgcap.py" lv0_raw.json.gz lv0.json.gz
    NAMES=../../names_L0.json.gz LOCALITIES=../../localities.pkl STATES=../../states.pkl EXTRA_PKL=../../extra_links.pkl \
    LINKS_PKL=../../links.pkl \
    KIWI_ROUTE_LEVELS="$R/link_route_levels.tsv" \
      py "$REPO/src/display/osm_l0_roads.py" "$PBF" boxes.json "$R/region_lookup.tsv" l0r.json.gz - "$bb" )
}

stage_street() {
  log "street: level 0 in regional shards (content, background caps, routable roads with state names and object caps)"
  if [ "${RESUME:-0}" = 1 ] && [ -f "$T/links.pkl" ]; then      # RESUME=1: keep finished shards, redo the rest
    log "street: resuming (shards with l0r.json.gz are kept)"
  else
  fresh "$T"; link_extract "$T"
  ( cd "$T"
    py "$N/l0_split.py" "$B/au_boxes_L0.json" regions "${L0_STEP:-2.0}"
    py "$REPO/src/display/osm_names.py" "$B/au_boxes_L0.json" names_L0.json.gz 0
    true )
  routable_links; ln -sf "$R/links.pkl" "$T/links.pkl"
  fi
  local n=0
  for r in "$T"/regions/r[0-9]*/; do r="${r%/}";
    [ -f "$r/l0r.json.gz" ] && continue
    street_region "$r" > "$r.log" 2>&1 & n=$((n + 1))
    [ $((n % JOBS)) = 0 ] && wait
  done; wait
  for r in "$T"/regions/r[0-9]*/; do r="${r%/}"; [ -f "$r/l0r.json.gz" ] || { echo "street: $r failed, see $r.log" >&2; tail -5 "$r.log" >&2; return 1; }; done
  log "street: parcels still over a factory maximum; integrated ones are split into one parcel per basic slot"
  ( cd "$T/regions"; py "$N/l0_check.py" r[0-9]*/ --json ../l0_check.json | tail -1 )
  py "$N/l0_deint_boxes.py" "$T/l0_check.json" "$B/au_boxes_L0.json" "$T/regions"
  for db in "$T"/regions/r[0-9]*/deint_boxes.json; do
    [ -f "$db" ] || continue; r=$(dirname "$db"); bb=$(bbox_of "$db")
    ( cd "$r"
      py "$N/osm_levels_au.py" deint_boxes.json deint_raw.json.gz 0
      py "$WS/canonical_content.py" deint_raw.json.gz deint_raw.json.gz
      py "$N/bgcap.py" deint_raw.json.gz deint_lv0.json.gz
      ln -sf ../../places.pkl places.pkl
      py "$REPO/src/display/osm_names.py" deint_boxes.json deint_names.json.gz 0
      NAMES=deint_names.json.gz LOCALITIES=../../localities.pkl STATES=../../states.pkl EXTRA_PKL=../../extra_links.pkl \
      LINKS_PKL=../../links.pkl KIWI_ROUTE_LEVELS="$R/link_route_levels.tsv" \
        py "$REPO/src/display/osm_l0_roads.py" "$PBF" deint_boxes.json "$R/region_lookup.tsv" deint_l0r.json.gz - "$bb" ) > "$r/deint.log" 2>&1
  done
  py -c "import json,gzip,glob,sys; d=[r for f in sorted(glob.glob(sys.argv[1]+'/regions/r*/deint_lv0.json.gz')) for r in json.load(gzip.open(f,'rt'))]; d and json.dump(d, gzip.open(sys.argv[1]+'/deint_lv0.json.gz','wt'))" "$T"
  py -c "import json,gzip,glob,sys; d={}; [d.update(json.load(gzip.open(f,'rt'))) for f in sorted(glob.glob(sys.argv[1]+'/regions/r*/deint_l0r.json.gz'))]; json.dump(d, gzip.open(sys.argv[1]+'/deint_l0r.json.gz','wt'))" "$T"
}

stage_map() {
  log "map: the common map from the disc parameters: ALLDATA (+ region refs, no factory content), REGION, INDEXDAT, coverage, /ZSOURCE"
  fresh "$D"; local A="$D/ALLDATA_full.KWI" RL="$R/region_lookup.tsv" FB="$F/ALLDATA.KWI" bbx=--bbox="$FULL_BBOX" fbsize
  fbsize=$(wc -c < "$FB" | tr -d ' ')
  export KIWI_REGION_LOOKUP="$RL"
  cp "$FB" "$A"                                                            # the parameters' sparse skeleton
  py "$REPO/src/display/kiwi_build_levels.py" "$FB" "$A" "$L/final_lv3456.json.gz" "$L/final_lv2.json.gz" \
     --names "$L/names_L1-6.json.gz" --regions "$RL" "$bbx" --l0-roads "$L/upper_l0r.json.gz"
  for k in 0 1 2 3; do
    py "$REPO/src/display/kiwi_build_levels.py" "$FB" "$A" "$L/final_lv1_$k.json.gz" --append --names "$L/names_L1-6.json.gz" --regions "$RL" "$bbx" \
       --l0-roads "$L/upper_l0r.json.gz"
  done
  for r in "$T"/regions/r[0-9]*/; do r="${r%/}";
    py "$REPO/src/display/kiwi_build_levels.py" "$FB" "$A" "$r/lv0.json.gz" --append --names "$T/names_L0.json.gz" \
       --l0-roads "$r/l0r.json.gz" --regions "$RL" "$bbx" | tail -1
  done
  if [ -s "$T/deint_lv0.json.gz" ]; then                                   # over-full integrated parcels, one per slot
    py "$REPO/pipelines/au/tools/au_deintegrate.py" "$FB" "$A" "$T/deint_lv0.json.gz" "$T/deint_l0r.json.gz" "$RL" | tail -1
  fi
  log "map: REGION cut along the level-0 tiles (one route-planning region per tile), header region refs"
  py "$REPO/src/display/kiwi_compact.py" "$A" "$D/ALLDATA_c1.KWI" --data-version "$DATA_VERSION" \
     --keep-min-off "$fbsize" --drop-tail                                  # our parcels only, no Denso records
  rm -f "${A:?}"; A="$D/ALLDATA_c1.KWI"
  py "$REPO/src/display/l0_atoms.py" "$A" "$D/l0_atoms.pkl"
  py "$REPO/src/routing/osm_region.py" "$PBF" "$D/REGION.KWI" --no-corridors --tile-atoms "$D/l0_atoms.pkl" --tile-regions-out "$D/tile_regions.tsv"
  py "$WS/region_lookup.py" "$D/REGION.KWI" "$D/region_lookup.tsv"
  cp "$A" "$D/ALLDATA_work.KWI"
  py "$REPO/src/routing/region_refs.py" "$A" "$D/ALLDATA_work.KWI" --tiles "$D/tile_regions.tsv" --lookup "$D/region_lookup.tsv" --atoms "$D/l0_atoms.pkl"
  py "$REPO/src/display/kiwi_compact.py" "$D/ALLDATA_work.KWI" "$D/ALLDATA_common.KWI" --data-version "$DATA_VERSION" \
     --keep-min-off "$(wc -c < "$A" | tr -d ' ')" --drop-tail               # keep the parcels region_refs rewrote
  rm -f "${D:?}/ALLDATA_work.KWI" "${A:?}"
  py "$REPO/src/disc/set_identity.py" indexdat "$I/set/INDEXDAT.KWI" "$D/INDEXDAT.KWI" --stamp "$INDEXDAT_STAMP"
  log "map: coverage pictures (page 2: $([ "$COVERAGE_CREDITS" = 1 ] && echo "credits, $MAP_VERSION, $MAP_DATE" || echo "inset"))"
  local credits=(); [ "$COVERAGE_CREDITS" = 1 ] && credits=(--credits --version "$MAP_VERSION" --date "$MAP_DATE")
  [ "$COVERAGE_CREDITS" = 1 ] && [ "$USE_MRWA" = 1 ] && credits+=(--mrwa)
  rm -rf "${D:?}/coverage"
  py "$REPO/pipelines/au/tools/gen_coverage_au.py" "$F" "$L/final_lv3456.json.gz" "$B/au_boxes_L1-6.json" "$D/coverage" --tag "$COVERAGE_TAG" \
     ${credits[@]+"${credits[@]}"}
  log "map: /ZSOURCE (sources by URL and sha256, the scripts at this commit, the rebuild command)"
  local ver; ver=$(printf '%s' "$VERSION_TEXT" | sed -E 's/.*ver\.([^;]*);.*/\1/')
  local cenv="${U_MAP_VERSION:+MAP_VERSION=$U_MAP_VERSION }${U_MAP_DATE:+MAP_DATE=$U_MAP_DATE }"
  py "$S/zsource.py" "$D/zsource" --version "$ver" --profile "$PROFILE" --inputs "$INPUTS" ${MRWA_SHA_FILE:+--mrwa-used "$MRWA_SHA_FILE"} \
     ${cenv:+--command-env "$cenv"} \
     $([ "$USE_MRWA" = 1 ] && echo --mrwa) $([ "${ZSOURCE_COPY:-0}" = 1 ] && echo --copy --fit "${ZSOURCE_FIT:-0}")
  sha "$D/ALLDATA_common.KWI"
}

# One factory disc: WORK/disc/ISO_NAME, WORK/release. More than one: each disc alike, in a folder named by its part number:
# WORK/disc/<part>/<ISO_NAME>_<part>.iso and WORK/release/<part>/.
multi() { [ "${#DISCS[@]}" -gt 1 ]; }
disc_dir() { if multi; then printf '%s/%s' "$D" "$(part_of "${DISCS[$1]}")"; else printf '%s' "$D"; fi; }
disc_iso() { if multi; then printf '%s_%s.iso' "${ISO_NAME%.iso}" "$(part_of "${DISCS[$1]}")"; else printf '%s' "$ISO_NAME"; fi; }
# VERSION.TXT for a disc. More than one disc (or DISC_TAG=1): the factory disc's tag in front, so the unit shows which
# disc the image was finished from: COMMENT=ver.A13_R26_V05; (factory R24_V13) or ver.A10_R26_V05; (factory R21_V10).
disc_vt() {
  if { multi && [ "${DISC_TAG:-1}" = 1 ]; } || [ "${DISC_TAG:-}" = 1 ]; then
    local tag; tag=$(py "$REPO/src/disc/disc_params.py" tag "$KIWI_WORK/${DISCS[$1]}")
    printf '%s' "${VERSION_TEXT/ver./ver.${tag}_}"
  else printf '%s' "$VERSION_TEXT"; fi
}

stage_disc() {   # finish the common map for each factory disc: its Denso records, its image layout, audit, pre-burn gate
  local i img out iso vt cov=() zs=() f l
  while IFS= read -r f; do cov+=(--put "/${f#$D/coverage/}=$f"); done < <(find "$D/coverage/COVERAGE" -name '*.BMP' | LC_ALL=C sort)
  while IFS= read -r l; do zs+=("$l"); done < "$D/zsource/puts.txt"
  for i in "${!DISCS[@]}"; do
    img="$KIWI_WORK/${DISCS[$i]}"; out=$(disc_dir "$i"); iso=$(disc_iso "$i")
    [ -f "$img" ] || { echo "factory disc image not found: $img" >&2; exit 2; }
    vt=$(disc_vt "$i")
    log "disc: finishing the map for $(basename "$img") -> ${out#$WORK/}/$iso ($vt)"
    mkdir -p "$out"
    if [ "$i" != 0 ] || [ -n "$DISC_PARAMS" ]; then
      py "$REPO/src/disc/disc_params.py" check "$F" "$img" \
        || echo "disc: $(basename "$img") differs from the parameters' disc as listed above; test it in the car before sharing"
    fi
    py "$REPO/src/disc/disc_bind.py" "$D/ALLDATA_common.KWI" "$img" "$out/ALLDATA.KWI"
    py "$REPO/src/disc/iso_build.py" layout "$img" -o "$out/layout_ref.json"
    py "$REPO/src/disc/set_identity.py" layout "$out/layout_ref.json" "$out/layout.json" --volume-id "$VOLUME_ID"
    py "$REPO/src/disc/iso_build.py" build "$out/layout.json" "$out/$iso" \
       --put "/ALLDATA.KWI=$out/ALLDATA.KWI" --put "/REGION.KWI=$D/REGION.KWI" \
       --put-dir "/IDX=$I/set/IDX" --prune --put "/INDEXDAT.KWI=$D/INDEXDAT.KWI" \
       "${cov[@]}" "${zs[@]}" --version-text "$vt" --size-limit "$SIZE_LIMIT"
    py "$REPO/src/disc/iso_audit.py" "$out/$iso" "$img" --json "$out/audit.json"
    py "$REPO/src/disc/preburn_check.py" "$out/$iso" "$img" --skip-audit --no-disc-log --json "$out/preburn.json" \
       ${DETAIL_LIMITS:+--limits "$DETAIL_LIMITS"} || { [ "${PREBURN_STRICT:-1}" = 1 ] && return 1; echo "preburn: not all checks pass (PREBURN_STRICT=0)"; }
    sha "$out/$iso"
  done
}

stage_release() {   # per factory disc: what others need besides that disc: our files, a recipe for the rest, the splice script
  local ver vt i img rel base="${RELEASE_DIR:-$WORK/release}" part
  for i in "${!DISCS[@]}"; do
    img="$KIWI_WORK/${DISCS[$i]}"; part=$(part_of "$img")
    vt=$(disc_vt "$i"); ver=$(printf '%s' "$vt" | sed -E 's/.*ver\.([^;]*);.*/\1/')
    rel="$base"; ! multi || rel="$base/$part"
    log "release: for $(basename "$img"): shareable files and splice_disc.py in $rel, zipped beside it (checked by splicing that disc again)"
    py "$REPO/pipelines/release/make_release.py" "$(disc_dir "$i")/$(disc_iso "$i")" "$img" "$rel" --version-text "$vt" \
       --title "Australia map disc $ver ($COVERAGE_TAG) for Denso KIWI DVD navigation, factory disc $part" \
       --factory-label "$(basename "$img" .iso)" \
       --report "$WORK/release_report$(! multi || echo "_$part").tsv" --compress "${RELEASE_COMPRESS:-xz}" \
       $([ "${RELEASE_SELFTEST:-1}" = 1 ] || echo --no-self-test)
  done
}

stage_verify() {
  local exp="${EXPECTED_FILE:-${EXPECTED:+$REPO/$EXPECTED}}"     # EXPECTED_FILE (any path) overrides the profile's EXPECTED
  log "verify: outputs against ${exp:-<none>}"
  [ -n "$exp" ] || { echo "no expected checksums: set EXPECTED in the profile or EXPECTED_FILE" >&2; exit 1; }
  py "$WS/verify_outputs.py" "$WORK" "$exp"
}

STAGES=(); for s in "$@"; do case "$s" in factory) STAGES+=(params);; assemble) STAGES+=(map disc);; *) STAGES+=("$s");; esac; done
[ ${#STAGES[@]} -gt 0 ] || STAGES=(fetch check params conflate routing extract levels index street map disc release verify)
mkdir -p "$WORK"
inputs_used                                   # a resumed build uses what an earlier fetch stage chose
set_stamps                                    # ... and the stamps that go with it
log "kiwi-tools $(git -C "$REPO" rev-parse --short HEAD 2>/dev/null || echo '?')  profile=$(basename "$PROFILE") (disc $DISC, $VERSION_TEXT)  bbox=$BBOX  mrwa=$USE_MRWA  WORK=$WORK"
log "factory discs: ${FACTORY_DISCS//;/, }  parameters: ${F#"$KIWI_WORK"/}$([ -n "$DISC_PARAMS" ] && echo ' (given: no disc read before the disc stage)')"
for s in "${STAGES[@]}"; do
  declare -F "stage_$s" >/dev/null || { echo "unknown or not yet implemented stage: $s" >&2; exit 2; }
  "stage_$s"; touch "$WORK/.done_$s"
done
log "done: ${STAGES[*]}"
