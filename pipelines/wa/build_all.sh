#!/usr/bin/env bash
# build_all.sh - rebuild a WA KIWI disc image from pinned upstream inputs, end to end.
#
#   pipelines/wa/build_all.sh PROFILE [STAGE...]
#     PROFILE = a disc profile, e.g. pipelines/wa/discs/disc1.env (reproduces car Disc 1) or pipelines/wa/discs/disc2.env
#     STAGE   = check factory osm assemble release verify   (default: all, in order)
#
# Environment (all optional):
#   KIWI_WORK  work folder holding the inputs listed in pipelines/wa/inputs.sha256 (default: the folder above kiwi-tools)
#   WORK    output folder; use a new, empty one for a clean rebuild    (default: $KIWI_WORK/rebuild_<profile name>)
#   PYTHON  interpreter with the pinned packages                        (default: kiwi-tools/.venv/bin/python from `uv sync`)
#   JOBS    parallel shard jobs for the map content step (1..3)         (default: 3)
#   RELEASE_DIR  where the release stage puts what you may share (default: WORK/release); RELEASE_SELFTEST=0 skips its check;
#                RELEASE_COMPRESS=xz (default), zstd (downloaders need Python 3.14+ or the zstandard package) or zlib
#   MAP_VERSION=Rnn_Vnn, MAP_DATE=YYYY-MM-DD  build with this version / date instead of the profile's (src/disc/disc_stamps.py)
#   DETAIL_LIMITS  the pre-burn gate's per-parcel detail limits (src/core/detail_limits.py), e.g. car-2026-12,L0.mls=1100;
#                  default: the profile's DETAIL_LIMITS, else the newest limit set. Changes the gate's verdict, not the disc.
#
# Stages
#   check     sha256 of every upstream input and the factory ISO; toolchain versions
#   factory   extract the reference-disc files the build reads; export parcel box lists   [factory data]
#   osm       everything derived from open data only (OSM, G-NAF): routing, map content, /IDX inputs
#   assemble  ALLDATA, /IDX + INDEXDAT, coverage pictures, the ISO image, audit + pre-burn gate [factory data]
#   release   what others need besides their own factory disc (no factory bytes) + splice_disc.py, in WORK/release
#   verify    compare every output with the profile's expected checksums (EXPECTED in the profile)
# Nothing here reads the clock or uses randomness: every version string and stamp comes from the profile (or MAP_VERSION
# and MAP_DATE), and is written the same everywhere: VERSION.TXT, ALLDATA data version, INDEXDAT stamp, coverage pictures.
set -euo pipefail
export LC_ALL=C TZ=UTC PYTHONHASHSEED=0 PYTHONDONTWRITEBYTECODE=1
REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
PROFILE="${1:?usage: build_all.sh PROFILE [STAGE...]   (e.g. pipelines/wa/discs/disc1.env)}"; shift
[ -f "$PROFILE" ] || PROFILE="$REPO/$PROFILE"
U_DETAIL_LIMITS="${DETAIL_LIMITS:-}"            # from the environment: overrides the profile's
[ -f "$PROFILE" ] || { echo "no such profile: $PROFILE" >&2; exit 2; }
# shellcheck disable=SC1090
source "$PROFILE"
: "${DISC:?}" "${VERSION_TEXT:?}" "${DATA_VERSION:?}" "${VOLUME_ID:?}" "${INDEXDAT_STAMP:?}" "${COVERAGE_TAG:?}"
KEEP_DENSO_TAIL="${KEEP_DENSO_TAIL:-1}"; CANONICAL_CONTENT="${CANONICAL_CONTENT:-1}"
DETAIL_LIMITS="${U_DETAIL_LIMITS:-${DETAIL_LIMITS:-}}"   # empty = the newest set (detail_limits.py DEFAULT)
SIZE_LIMIT="${SIZE_LIMIT:-dvd+r}"; ISO_NAME="${ISO_NAME:-WA_disc$DISC.iso}"; USE_MRWA="${USE_MRWA:-0}"
COVERAGE_CREDITS="${COVERAGE_CREDITS:-1}"   # 1 = coverage page 2 is the credits page with the map version and date
PRADO="${KIWI_WORK:-${PRADO:-$(cd "$REPO/.." && pwd)}}"; export KIWI_WORK="$PRADO"
WORK="${WORK:-$PRADO/rebuild_$(basename "$PROFILE" .env)}"
PYTHON="${PYTHON:-$REPO/.venv/bin/python}"
[ -x "$PYTHON" ] || PYTHON="$PRADO/.venv-kiwi/bin/python"   # older setups
JOBS="${JOBS:-3}"
S="$REPO/pipelines/wa/steps"
export PYTHONPATH="$REPO"

PBF="$PRADO/${PBF_FILE:-western-australia-261124.osm.pbf}"      # profile may set PBF_FILE
MRWA_DIR="$PRADO/opendata/mrwa"
# USE_MRWA=1: build from the Main Roads WA-augmented extract (pipelines/wa/steps/mrwa_conflate.py output) instead of the
# plain Geofabrik one. It is pinned by MRWA_PBF_SHA256 in the profile; the conflation itself is an optional pre-step.
[ "$USE_MRWA" = 1 ] && PBF="$MRWA_DIR/statewide/wa_mrwa.osm.pbf"
GNAF="$PRADO/${GNAF_FILE:-g-naf_nov26_allstates_gda2020_psv_120.zip}"   # profile may set GNAF_FILE
INPUTS="$REPO/${INPUTS:-pipelines/wa/inputs.sha256}"   # profile may set INPUTS (sha256 list of its input files)
REF="$PRADO/464210-2900 Aus 24 NZ 13.iso"
F="$WORK/factory"; B="$WORK/boxes"; R="$WORK/routing"; O="$WORK/osm"
D="$WORK/display"; X="$WORK/idx"; I="$WORK/iso"
ISO_OUT="$I/$ISO_NAME"

log() { printf '\n=== [%s] %s\n' "$(date -u +%H:%M:%S)" "$*"; }
py()  { "$PYTHON" "$@"; }
sha() { if command -v sha256sum >/dev/null; then sha256sum "$@"; else shasum -a 256 "$@"; fi; }
P_VERSION_TEXT=$VERSION_TEXT P_DATA_VERSION=$DATA_VERSION P_INDEXDAT_STAMP=$INDEXDAT_STAMP P_COVERAGE_TAG=$COVERAGE_TAG
U_MAP_VERSION="${MAP_VERSION:-}" U_MAP_DATE="${MAP_DATE:-}"   # what the user asked for; set_stamps sets MAP_VERSION/MAP_DATE
set_stamps() {   # VERSION_TEXT, DATA_VERSION, INDEXDAT_STAMP, COVERAGE_TAG, MAP_VERSION, MAP_DATE for this build
  local s; s=$(py "$REPO/src/disc/disc_stamps.py" --version-text "$P_VERSION_TEXT" --data-version "$P_DATA_VERSION" \
     --indexdat-stamp "$P_INDEXDAT_STAMP" --coverage-tag "$P_COVERAGE_TAG" --reproducing 1 \
     --version "$U_MAP_VERSION" --date "$U_MAP_DATE")
  eval "$s"
  [ -z "$STAMPS_NOTE" ] || log "stamps differ from the profile's: $STAMPS_NOTE"
}

stage_check() {
  log "check: inputs (${INPUTS#$REPO/}) and toolchain"
  (cd "$PRADO" && sha -c "$INPUTS")
  if [ "$USE_MRWA" = 1 ]; then
    log "check: Main Roads WA open data (pipelines/wa/mrwa.sha256)"
    (cd "$MRWA_DIR" && sha -c "$REPO/pipelines/wa/mrwa.sha256")
    echo "${MRWA_PBF_SHA256:?set MRWA_PBF_SHA256 in the profile}  $PBF" | sha -c -
  fi
  py "$S/check_env.py"
}

stage_factory() {
  log "factory: extract reference-disc files"
  mkdir -p "$F" "$B"
  py "$S/extract_factory.py" "$REF" "$F"
  (cd "$F" && sha -c "$REPO/pipelines/wa/factory_files.sha256")
  log "factory: parcel box lists (grid geometry only)"
  py "$S/export_boxes.py" "$F/ALLDATA.KWI" "$B"
  py "$S/perth_div4_boxes.py" "$B/perth_l2_div4.json"
}

stage_osm() {
  mkdir -p "$R" "$O" "$X/opendata" "$X/links" "$X/minor"
  log "osm/routing: shared link IDs, REGION, route levels, region lookup"
  py "$REPO/src/routing/osm_link_ids.py" "$PBF" "$R/link_ids.tsv"
  py "$REPO/src/routing/osm_region.py" "$PBF" "$R/REGION_WA_OSM.KWI"
  py "$S/link_route_levels.py" "$PBF" "$R/link_route_levels.tsv"
  py "$S/region_lookup.py" "$R/REGION_WA_OSM.KWI" "$R/region_lookup.tsv"

  log "osm/display: feature extracts (cwd $O)"
  ( cd "$O"
    py "$REPO/src/display/osm_extract_display.py" "$PBF"         # features.pkl
    py "$S/coast.py" "$PBF"                          # coast.pkl
    py "$S/wa_land_assemble.py"                      # wa_land.pkl
    py "$S/extract_l0extra.py" "$PBF"                # l0extra.pkl
    py "$REPO/src/display/extract_places.py" "$PBF"              # places.pkl
    py "$REPO/src/display/adm_extract.py" "$PBF" localities.pkl   # suburb polygons for the L0 A= records
  )
  log "osm/display: per-parcel content (JOBS=$JOBS, CANONICAL_CONTENT=$CANONICAL_CONTENT)"
  ( cd "$O"
    pids=()
    run() { if [ "$JOBS" -gt 1 ]; then "$@" & pids+=($!); else "$@"; fi; }
    join() { for p in "${pids[@]+"${pids[@]}"}"; do wait "$p"; done; pids=(); }
    for k in 0 1 2; do run py "$REPO/src/display/osm_levels.py" "$B/wa_boxes_L0.json" "lv0_$k.json.gz" 0 "$k/3"; done; join
    py "$REPO/src/display/osm_levels.py" "$B/wa_boxes_L1-6.json" lv3456.json.gz 3,4,5,6
    py "$REPO/src/display/osm_levels.py" "$B/wa_boxes_L1-6.json" lv2.json.gz 2
    py "$REPO/src/display/osm_levels.py" "$B/perth_l2_div4.json" perth_l2_div4.json.gz 2
    for k in 0 1 2; do run py "$REPO/src/display/osm_levels.py" "$B/wa_boxes_L1-6.json" "lv1_$k.json.gz" 1 "$k/3"; done; join
    if [ "$CANONICAL_CONTENT" = 1 ]; then          # GEOS piece order differs by platform; fix it
      for f in lv0_0 lv0_1 lv0_2 lv1_0 lv1_1 lv1_2 lv2 lv3456 perth_l2_div4; do
        py "$S/canonical_content.py" "$f.json.gz" "$f.json.gz"
      done
    fi
    py "$REPO/src/display/osm_names.py" "$B/wa_boxes_L1-6.json" names_L1-6.json.gz 1,2,3,4,5,6
    py "$REPO/src/display/osm_names.py" "$B/wa_boxes_L0.json" names_L0.json.gz 0
    py "$REPO/src/display/osm_names.py" "$B/perth_l2_div4.json" names_perthdiv.json.gz 2
    KIWI_ROUTE_LEVELS="$R/link_route_levels.tsv" \
      py "$REPO/src/display/osm_l0_roads.py" "$PBF" "$B/wa_boxes_L0.json" "$R/region_lookup.tsv" l0_roads.json.gz "$R/link_ids.tsv"
    py "$REPO/src/display/verify_l0_roads.py" l0_roads.json.gz "$B/wa_boxes_L0.json" "$R/link_ids.tsv"
  )

  log "osm/idx: G-NAF + OSM POIs, link snap, OSM junction cache"
  if [ -z "${SKIP_GNAF:-}" ]; then   # SKIP_GNAF=1: CSVs already extracted into $X/opendata (split-machine runs)
    py "$REPO/src/opendata/gnaf_extract.py" --zip "$GNAF" --out "$X/opendata" --bbox 115.68,-32.56,115.82,-32.40
  fi
  py "$REPO/src/opendata/osm_poi_extract.py" --osm "$PBF" --out "$X/opendata" --bbox 115.68,-32.56,115.82,-32.40 --procs 3
  py "$REPO/src/index/link_snap.py" --pbf "$PBF" --link-ids "$R/link_ids.tsv" --opendata "$X/opendata" --out "$X/links" --rebuild
  py "$REPO/src/index/minor_osm.py" extract "$PBF" "$X/minor/osm_cache.pkl"
}

stage_assemble() {
  mkdir -p "$D" "$I"
  log "assemble/display: ALLDATA (data version $DATA_VERSION, Denso tail kept: $KEEP_DENSO_TAIL)"
  cp "$F/ALLDATA.KWI" "$D/ALLDATA_full.KWI"
  export KIWI_REGION_LOOKUP="$R/region_lookup.tsv"
  py "$REPO/src/display/kiwi_build_levels.py" "$F/ALLDATA.KWI" "$D/ALLDATA_full.KWI" \
      "$O/lv3456.json.gz" "$O/lv2.json.gz" "$O/lv1_0.json.gz" "$O/lv1_1.json.gz" "$O/lv1_2.json.gz" \
      --names "$O/names_L1-6.json.gz" --regions "$R/region_lookup.tsv"
  py "$REPO/src/display/kiwi_redivide.py" "$D/ALLDATA_full.KWI" 2 77398 2 "$O/perth_l2_div4.json.gz" "$O/names_perthdiv.json.gz"
  for k in 0 1 2; do
    py "$REPO/src/display/kiwi_build_levels.py" "$F/ALLDATA.KWI" "$D/ALLDATA_full.KWI" "$O/lv0_$k.json.gz" --append \
        --names "$O/names_L0.json.gz" --l0-roads "$O/l0_roads.json.gz" --regions "$R/region_lookup.tsv"
  done
  tail=(); [ "$KEEP_DENSO_TAIL" = 1 ] || tail=(--drop-tail)
  py "$REPO/src/display/kiwi_compact.py" "$D/ALLDATA_full.KWI" "$D/ALLDATA.KWI" "${tail[@]+"${tail[@]}"}" --data-version "$DATA_VERSION"
  rm -f "$D/ALLDATA_full.KWI"                         # 1.2 GB intermediate, holds factory parcels

  log "assemble/idx: INDEXDAT.KWI + /IDX (validates itself), stamp $INDEXDAT_STAMP"
  KIWI_FACTORY_IDX="$F/IDX" py "$REPO/src/index/build_idx_wa.py" "$X/wa_full" \
      --disc "$F" --opendata "$X/opendata" --links "$X/links" \
      --link-ids "$R/link_ids.tsv" --osm-cache "$X/minor/osm_cache.pkl" --pbf "$PBF"
  py "$REPO/src/disc/set_identity.py" indexdat "$X/wa_full/INDEXDAT.KWI" "$X/INDEXDAT.KWI" --stamp "$INDEXDAT_STAMP"

  local credits=(); [ "$COVERAGE_CREDITS" = 1 ] && credits=(--credits --version "$MAP_VERSION" --date "$MAP_DATE")
  log "assemble/coverage: WA coverage pictures (day/night; page 2: $([ "$COVERAGE_CREDITS" = 1 ] && echo "credits, $MAP_VERSION, $MAP_DATE" || echo "Perth inset"))"
  rm -rf "$WORK/coverage"
  py "$REPO/src/disc/gen_coverage_wa.py" "$REF" "$O/lv3456.json.gz" "$B/wa_boxes_L1-6.json" "$WORK/coverage" --tag "$COVERAGE_TAG" \
     ${credits[@]+"${credits[@]}"}
  cov=()
  while IFS= read -r f; do cov+=(--put "/${f#$WORK/coverage/}=$f"); done \
      < <(find "$WORK/coverage/COVERAGE" -name '*.BMP' | LC_ALL=C sort)

  log "assemble/iso: image ($VERSION_TEXT, volume id $VOLUME_ID)"
  py "$REPO/src/disc/iso_build.py" layout "$REF" -o "$I/layout_ref.json"
  py "$REPO/src/disc/set_identity.py" layout "$I/layout_ref.json" "$I/layout.json" --volume-id "$VOLUME_ID"
  py "$REPO/src/disc/iso_build.py" build "$I/layout.json" "$ISO_OUT" \
      --put "/ALLDATA.KWI=$D/ALLDATA.KWI" --put "/REGION.KWI=$R/REGION_WA_OSM.KWI" \
      --put-dir "/IDX=$X/wa_full/IDX" --prune --put "/INDEXDAT.KWI=$X/INDEXDAT.KWI" \
      "${cov[@]}" --version-text "$VERSION_TEXT" --size-limit "$SIZE_LIMIT"
  log "assemble/iso: TomTom audit (must say CLEAN) and pre-burn structure gate"
  py "$REPO/src/disc/iso_audit.py" "$ISO_OUT" "$REF" --json "$I/audit.json"
  if [ "${PREBURN_STRICT:-1}" = 1 ]; then
    py "$REPO/src/disc/preburn_check.py" "$ISO_OUT" "$REF" --skip-audit --no-disc-log --json "$I/preburn.json" \
       ${DETAIL_LIMITS:+--limits "$DETAIL_LIMITS"}
  else   # older discs (Disc 1) predate some gate checks; report, don't stop
    py "$REPO/src/disc/preburn_check.py" "$ISO_OUT" "$REF" --skip-audit --no-disc-log --json "$I/preburn.json" \
       ${DETAIL_LIMITS:+--limits "$DETAIL_LIMITS"} || echo "preburn: not all checks pass (PREBURN_STRICT=0)"
  fi
  sha "$ISO_OUT"
}

stage_release() {
  local rel="${RELEASE_DIR:-$WORK/release}" ver; ver=$(printf '%s' "$VERSION_TEXT" | sed -E 's/.*ver\.([^;]*);.*/\1/')
  log "release: shareable files and splice_disc.py in $rel, zipped beside it (checked by splicing your factory disc again)"
  py "$REPO/pipelines/release/make_release.py" "$ISO_OUT" "$REF" "$rel" --version-text "$VERSION_TEXT" \
     --title "Western Australia map disc $ver ($COVERAGE_TAG) for Denso KIWI DVD navigation" --factory-label "$(basename "$REF" .iso)" \
     --report "$WORK/release_report.tsv" --compress "${RELEASE_COMPRESS:-xz}" $([ "${RELEASE_SELFTEST:-1}" = 1 ] || echo --no-self-test)
}

stage_verify() {
  log "verify: outputs against ${EXPECTED:-<none>}"
  [ -n "${EXPECTED:-}" ] || { echo "profile has no EXPECTED file yet: record one with pipelines/wa/steps/hash_outputs.py $WORK" >&2; exit 1; }
  py "$S/verify_outputs.py" "$WORK" "$REPO/$EXPECTED"
}

stages=("$@"); [ ${#stages[@]} -gt 0 ] || stages=(check factory osm assemble release verify)
set_stamps
log "kiwi-tools $(git -C "$REPO" rev-parse --short HEAD 2>/dev/null || echo '?')  profile=$(basename "$PROFILE") (disc $DISC, $VERSION_TEXT)  PRADO=$PRADO  WORK=$WORK"
for s in "${stages[@]}"; do "stage_$s"; done
log "done: $ISO_OUT"
