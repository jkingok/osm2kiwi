#!/usr/bin/env bash
# build_all.sh - build a national (Australia) KIWI disc image from pinned public inputs and your factory disc.
#
#   pipelines/au/build_all.sh PROFILE [STAGE...]
#     PROFILE = a disc profile, e.g. pipelines/au/discs/disc6.env (or discs/test_perth.env for a small test area)
#     STAGE   = check factory conflate routing extract levels street index assemble verify (default: all, in order)
#
# Environment (all optional):
#   KIWI_WORK  work folder holding the inputs listed in the profile's INPUTS file (default: the folder above kiwi-tools)
#   WORK       output folder; use a new, empty one for a clean rebuild (default: $KIWI_WORK/build_<profile name>)
#   PYTHON     interpreter with the pinned packages (default: kiwi-tools/.venv/bin/python from `uv sync`)
#   JOBS       parallel jobs for the sharded steps (default: 3; each needs about 5 GB)
# Every stage writes only inside WORK and leaves a marker (WORK/.done_<stage>); a stage that is asked for again
# is re-run from scratch. Nothing here reads the clock: version strings and stamps come from the profile.
set -euo pipefail
export LC_ALL=C TZ=UTC PYTHONHASHSEED=0 PYTHONDONTWRITEBYTECODE=1
REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
PROFILE="${1:?usage: build_all.sh PROFILE [STAGE...]   (e.g. pipelines/au/discs/disc6.env)}"; shift
[ -f "$PROFILE" ] || PROFILE="$REPO/$PROFILE"
[ -f "$PROFILE" ] || { echo "no such profile: $PROFILE" >&2; exit 2; }
# shellcheck disable=SC1090
source "$PROFILE"
: "${DISC:?}" "${VERSION_TEXT:?}" "${DATA_VERSION:?}" "${VOLUME_ID:?}" "${INDEXDAT_STAMP:?}" "${COVERAGE_TAG:?}"
KIWI_WORK="${KIWI_WORK:-$(cd "$REPO/.." && pwd)}"; export KIWI_WORK
WORK="${WORK:-$KIWI_WORK/build_$(basename "$PROFILE" .env)}"
PYTHON="${PYTHON:-$REPO/.venv/bin/python}"
JOBS="${JOBS:-3}"
BBOX="${BBOX:-112.0,-44.5,154.0,-9.0}"          # all of Australia as on the factory disc
USE_MRWA="${USE_MRWA:-0}"
SIZE_LIMIT="${SIZE_LIMIT:-dvd-r}"; ISO_NAME="${ISO_NAME:-AU_disc$DISC.iso}"
INPUTS="$REPO/${INPUTS:-pipelines/au/inputs.sha256}"
PBF_IN="$KIWI_WORK/${PBF_FILE:-australia-261127.osm.pbf}"
GNAF="$KIWI_WORK/${GNAF_FILE:-g-naf_nov26_allstates_gda2020_psv_120.zip}"
ABS_SAL="$KIWI_WORK/${ABS_SAL_FILE:-opendata/abs/2021_GCP_SAL_for_AUS_short-header.zip}"
ABS_LGA="$KIWI_WORK/${ABS_LGA_FILE:-opendata/abs/2021_GCP_LGA_for_AUS_short-header.zip}"
MRWA_DIR="$KIWI_WORK/${MRWA_DIR:-opendata/mrwa}"
REF="$KIWI_WORK/464210-2900 Aus 24 NZ 13.iso"
WA_BBOX=112.5,-35.5,129.0,-13.5                   # Main Roads WA data covers Western Australia only

S="$REPO/pipelines/au/steps"; N="$REPO/pipelines/au/national"; WS="$REPO/pipelines/wa/steps"
F="$WORK/factory"; B="$WORK/boxes"; C="$WORK/conflate"; R="$WORK/routing"; X="$WORK/extract"
L="$WORK/levels"; T="$WORK/street"; I="$WORK/index"; D="$WORK/disc"
PBF="$PBF_IN"; [ "$USE_MRWA" = 1 ] && PBF="$C/au_mrwa.osm.pbf"

log() { printf '\n=== [%s] %s\n' "$(date -u +%H:%M:%S)" "$*"; }
py()  { "$PYTHON" "$@"; }
sha() { if command -v sha256sum >/dev/null; then sha256sum "$@"; else shasum -a 256 "$@"; fi; }
fresh() { rm -rf "$1"; mkdir -p "$1"; }

stage_check() {
  log "check: inputs (${INPUTS#$REPO/}) and toolchain"
  (cd "$KIWI_WORK" && sha -c "$INPUTS")
  if [ "$USE_MRWA" = 1 ]; then
    (cd "$MRWA_DIR" && sha -c "$REPO/pipelines/wa/mrwa.sha256")
    command -v osmium >/dev/null || { echo "USE_MRWA=1 needs osmium-tool (brew/apt install osmium-tool)" >&2; exit 2; }
  fi
  py "$WS/check_env.py"
}

stage_factory() {
  log "factory: extract template files from your disc; parcel boxes for $BBOX"
  fresh "$F"; fresh "$B"
  py "$WS/extract_factory.py" "$REF" "$F"
  (cd "$F" && sha -c "$REPO/pipelines/wa/factory_files.sha256")
  py "$S/export_boxes_au.py" "$F/ALLDATA.KWI" "$B" --bbox "$BBOX"
}

stage_conflate() {
  [ "$USE_MRWA" = 1 ] || { log "conflate: skipped (USE_MRWA=0)"; return 0; }
  log "conflate: Main Roads WA open data into the Australia extract"
  fresh "$C"
  osmium extract -b "$WA_BBOX" "$PBF_IN" -o "$C/wa_clip.osm.pbf" --overwrite
  py "$S/mrwa_conflate.py" "$C/wa_clip.osm.pbf" "$MRWA_DIR" - "$C" "$JOBS" --apply-to "$PBF_IN" --out au_mrwa.osm.pbf
  rm -f "$C/wa_clip.osm.pbf"
}

stage_routing() {
  log "routing: national link IDs, provisional REGION, route levels, region lookup"
  fresh "$R"
  py "$REPO/src/routing/osm_link_ids.py" "$PBF" "$R/link_ids.tsv"
  py "$REPO/src/routing/osm_region.py" "$PBF" "$R/REGION_provisional.KWI" --no-corridors
  py "$WS/link_route_levels.py" "$PBF" "$R/link_route_levels.tsv"
  py "$WS/region_lookup.py" "$R/REGION_provisional.KWI" "$R/region_lookup.tsv"
}

STAGES=("$@"); [ ${#STAGES[@]} -gt 0 ] || STAGES=(check factory conflate routing extract levels street index assemble verify)
mkdir -p "$WORK"
log "kiwi-tools $(git -C "$REPO" rev-parse --short HEAD 2>/dev/null || echo '?')  profile=$(basename "$PROFILE") (disc $DISC, $VERSION_TEXT)  bbox=$BBOX  mrwa=$USE_MRWA  WORK=$WORK"
for s in "${STAGES[@]}"; do
  declare -F "stage_$s" >/dev/null || { echo "unknown or not yet implemented stage: $s" >&2; exit 2; }
  "stage_$s"; touch "$WORK/.done_$s"
done
log "done: ${STAGES[*]}"
