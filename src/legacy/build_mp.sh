#!/usr/bin/env bash
#
# build_mp.sh — Prado nav, "borrow half": WA OSM extract -> routable Polish .mp
#
# Runs natively on macOS (Homebrew + system Perl). Clips the Geofabrik WA pbf to
# a small local box, converts to .osm XML, and runs osm2mp WITH --routing so the
# output carries the routing network (nodes, one-ways, turn restrictions), not
# just drawn geometry. That .mp is then imported by Map Converter.
#
# Deps are installed into a project-local Perl lib ($PRADO/perl5) — no sudo, no
# pollution of system Perl. Math::Clipper is deliberately NOT needed: we let
# osmium do the clipping, so osm2mp never invokes its clipper backend.
#
# Usage:  bash build_mp.sh
#
set -euo pipefail

# ---- config -------------------------------------------------------------
PRADO="${KIWI_WORK:-$(cd "$(dirname "$0")/../../.." && pwd)}"   # work folder
PBF="$PRADO/western-australia-261124.osm.pbf"
AREA="lakelands"
# bbox = minlon,minlat,maxlon,maxlat  — Lakelands/Meadow Springs/Madora Bay/Mandurah
# (covers the streets we validated: Mandjoogoordap Dr, Mandurah Rd, Meadow Springs Dr)
BBOX="115.68,-32.56,115.82,-32.40"
OSM2MP_DIR="$PRADO/osm2mp"
LLIB="$PRADO/perl5"

cd "$PRADO"

# ---- 1. native tools via Homebrew --------------------------------------
command -v brew >/dev/null || { echo "ERROR: Homebrew not found in PATH"; exit 1; }
command -v osmium >/dev/null || brew install osmium-tool
command -v cpanm  >/dev/null || brew install cpanminus

# ---- 2. osm2mp itself ---------------------------------------------------
if [ ! -d "$OSM2MP_DIR" ]; then
  git clone --depth 1 https://github.com/liosha/osm2mp.git "$OSM2MP_DIR"
fi

# ---- 3. Perl deps into a project-local lib (idempotent) ----------------
cpanm --notest -l "$LLIB" \
  Config::Std Encode::Locale File::Slurp Geo::Openstreetmap::Parser \
  JSON List::MoreUtils Math::Polygon Math::Polygon::Tree Template \
  Text::Unidecode Tree::R YAML match::simple match::smart DBI \
  URI::Escape LWP::Simple LWP::Protocol::https Geo::Shapefile::Writer
export PERL5LIB="$LLIB/lib/perl5:${PERL5LIB:-}"

# ---- 4. clip WA -> local area, convert pbf -> osm xml ------------------
echo ">> clipping to $BBOX"
osmium extract -b "$BBOX" "$PBF" -o "$AREA.osm.pbf" --overwrite
osmium cat "$AREA.osm.pbf" -o "$AREA.osm" --overwrite

# ---- 5. osm2mp -> routable .mp -----------------------------------------
echo ">> osm2mp --routing"
perl -I"$OSM2MP_DIR/lib" "$OSM2MP_DIR/osm2mp.pl" --routing "$AREA.osm" > "$AREA.mp"

# ---- 6. quick routing sanity on the .mp --------------------------------
echo "=============================================="
echo "Done: $PRADO/$AREA.mp"
printf "POLYLINEs          : %s\n" "$(grep -c '^\[POLYLINE\]'  "$AREA.mp" || true)"
printf "RouteParams lines  : %s\n" "$(grep -c 'RouteParam'     "$AREA.mp" || true)"
printf "Nod (routing nodes): %s\n" "$(grep -c 'Nod[0-9]*='     "$AREA.mp" || true)"
printf "Turn restrictions  : %s\n" "$(grep -c '^\[Restrict\]'  "$AREA.mp" || true)"
echo "If Nod/RouteParams are >0, the .mp is routable before it even reaches Map Converter."
