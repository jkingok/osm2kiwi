# kiwi-tools

Open tools for building map discs in the KIWI format ([KIWI-W Consortium](https://kiwi-w.org/), *Input for ISO Physical Storage Format*,
V1.22, available from [kiwi-w.org](https://kiwi-w.org/documents_eng.html); not redistributed here) for the Denso DVD navigation unit of a 2010 Toyota Land Cruiser Prado (Australia). Map content comes from
open data only: [OpenStreetMap](https://www.openstreetmap.org/copyright) (ODbL),
[G-NAF](https://data.gov.au/data/dataset/geocoded-national-address-file-g-naf) addresses (CC BY 4.0) and
[ABS](https://www.abs.gov.au/statistics/standards/australian-statistical-geography-standard-asgs-edition-3)
boundaries. The disc *structure* follows your own factory disc, which never leaves your machine and is not part of this
repo. Rules for what may be committed: [docs/WORK_FOLDER.md](/docs/WORK_FOLDER.md).

## Start here
- [STATUS.md](/STATUS.md): project status and roadmap. [HANDOFF.md](/HANDOFF.md): format summary (2026-11-27 snapshot).
- [DISC_LOG.md](/DISC_LOG.md): every disc that reached the car, its inputs and car results.
- [PIPELINE.md](/PIPELINE.md): end-to-end build from open data to a burnable DVD.
- [docs/WORK_FOLDER.md](/docs/WORK_FOLDER.md): where inputs and outputs live (`$KIWI_WORK`), how to run scripts.
- [repro/REPRODUCE.md](/repro/REPRODUCE.md): rebuild a disc bit for bit.

## Format documentation
- [KIWI_format_map.md](/KIWI_format_map.md): byte-level map of the spec onto the disc.
- [DVD Structure.md](/DVD%20Structure.md): files on the factory DVD.
- [LEVELS.md](/LEVELS.md): map display levels 0-6. [DISPLAY_CLASS_MAP.md](/DISPLAY_CLASS_MAP.md): OSM to display classes.
- [ROUTING.md](/ROUTING.md): REGION.KWI route-planning data.
- [idx/INDEX_FORMAT.md](/idx/INDEX_FORMAT.md), [idx/POI_FORMAT.md](/idx/POI_FORMAT.md),
  [idx/SAD_FORMAT.md](/idx/SAD_FORMAT.md), [idx/MINOR_FORMAT.md](/idx/MINOR_FORMAT.md): search indexes.
- [docs/KIWI_QUIRKS.md](/docs/KIWI_QUIRKS.md): quirks, deviations and firmware limits found so far.
- Kaitai Struct specs ([kaitai.io](https://kaitai.io/)): [kiwi.ksy](/kiwi.ksy), [kiwi_graphics.ksy](/kiwi_graphics.ksy),
  [kiwi_region.ksy](/kiwi_region.ksy), [kiwi_voice.ksy](/kiwi_voice.ksy).

## Building a disc
- Map display (ALLDATA.KWI): [osm_levels.py](/osm_levels.py), [osm_l0_roads.py](/osm_l0_roads.py),
  [kiwi_build_levels.py](/kiwi_build_levels.py), [kiwi_compact.py](/kiwi_compact.py), parcel engine
  [kiwi_parcel.py](/kiwi_parcel.py), backgrounds [kiwi_background.py](/kiwi_background.py).
- Routing (REGION.KWI): [osm_region.py](/osm_region.py), [region_tiles.py](/region_tiles.py),
  [verify_osm_region.py](/verify_osm_region.py).
- Search (IDX): [idx/BUILD.md](/idx/BUILD.md), open-data inputs [opendata/README.md](/opendata/README.md).
- Disc image: [ISO_BUILD.md](/ISO_BUILD.md) ([iso_build.py](/iso_build.py)), checks [iso_audit.py](/iso_audit.py) and
  [preburn_check.py](/preburn_check.py), one-command WA build [build_disc.sh](/build_disc.sh), national recipes in
  [recipes/au/](/recipes/au) (Disc 4/5).
- Burning: [BURN.md](/BURN.md) ([burn_dvd.sh](/burn_dvd.sh), [burn_dvdr_mac.sh](/burn_dvdr_mac.sh)).
- Self-describing discs: [docs/SELF_DESCRIBING_DISC.md](/docs/SELF_DESCRIBING_DISC.md).

## Checking a build
- Nav mock: [make_mock.sh](/make_mock.sh) renders a disc's tiles ([kiwi_tiles.py](/kiwi_tiles.py)) into a bundle next to the
  mock page, so the page always shows that disc. The page itself stays local (it is written from the owner's manual).
- Comparisons with factory discs: [ISO_COMPARE.md](/ISO_COMPARE.md), [tools_compare/](/tools_compare);
  file classification for releases: [recipes/release/](/recipes/release).

Before committing: `scripts/check_clean.sh` ([source](/scripts/check_clean.sh)). History of how this repo was
assembled from earlier working copies: [MERGE_2026-12-04.md](/MERGE_2026-12-04.md).
