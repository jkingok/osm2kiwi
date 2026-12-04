# kiwi-tools

Open tools for building map discs in the KIWI format ([KIWI-W Consortium](https://kiwi-w.org/), *Input for ISO Physical Storage Format*,
V1.22, available from [kiwi-w.org](https://kiwi-w.org/documents_eng.html); not redistributed here) for the Denso DVD navigation unit of a 2010 Toyota Land Cruiser Prado (Australia). Map content comes from
open data only: [OpenStreetMap](https://www.openstreetmap.org/copyright) (ODbL),
[G-NAF](https://data.gov.au/data/dataset/geocoded-national-address-file-g-naf) addresses (CC BY 4.0) and
[ABS](https://www.abs.gov.au/statistics/standards/australian-statistical-geography-standard-asgs-edition-3)
boundaries. The disc *structure* follows your own factory disc, which never leaves your machine and is not part of this
repo. Rules for what may be committed: [docs/guide/work-folder.md](/docs/guide/work-folder.md).

## Start here
- [STATUS.md](/docs/history/STATUS.md): project status and roadmap. [HANDOFF.md](/docs/history/HANDOFF_2026-11-27.md): format summary (2026-11-27 snapshot).
- [DISC_LOG.md](/docs/DISC_LOG.md): every disc that reached the car, its inputs and car results.
- [PIPELINE.md](/docs/history/PIPELINE_2026-11.md): end-to-end build from open data to a burnable DVD.
- [docs/guide/work-folder.md](/docs/guide/work-folder.md): where inputs and outputs live (`$KIWI_WORK`), how to run scripts.
- [pipelines/wa/README.md](/pipelines/wa/README.md): rebuild a disc bit for bit.

## Format documentation
- [KIWI_format_map.md](/docs/format/KIWI_format_map.md): byte-level map of the spec onto the disc.
- [DVD Structure.md](/docs/format/DVD_STRUCTURE.md): files on the factory DVD.
- [LEVELS.md](/docs/format/LEVELS.md): map display levels 0-6. [DISPLAY_CLASS_MAP.md](/docs/format/DISPLAY_CLASS_MAP.md): OSM to display classes.
- [ROUTING.md](/docs/format/ROUTING.md): REGION.KWI route-planning data.
- [docs/format/index/INDEX_FORMAT.md](/docs/format/index/INDEX_FORMAT.md), [docs/format/index/POI_FORMAT.md](/docs/format/index/POI_FORMAT.md),
  [docs/format/index/SAD_FORMAT.md](/docs/format/index/SAD_FORMAT.md), [docs/format/index/MINOR_FORMAT.md](/docs/format/index/MINOR_FORMAT.md): search indexes.
- [docs/format/KIWI_QUIRKS.md](/docs/format/KIWI_QUIRKS.md): quirks, deviations and firmware limits found so far.
- Kaitai Struct specs ([kaitai.io](https://kaitai.io/)): [kiwi.ksy](/docs/format/kaitai/kiwi.ksy), [kiwi_graphics.ksy](/docs/format/kaitai/kiwi_graphics.ksy),
  [kiwi_region.ksy](/docs/format/kaitai/kiwi_region.ksy), [kiwi_voice.ksy](/docs/format/kaitai/kiwi_voice.ksy).

## Building a disc
- Map display (ALLDATA.KWI): [osm_levels.py](/src/display/osm_levels.py), [osm_l0_roads.py](/src/display/osm_l0_roads.py),
  [kiwi_build_levels.py](/src/display/kiwi_build_levels.py), [kiwi_compact.py](/src/display/kiwi_compact.py), parcel engine
  [kiwi_parcel.py](/src/core/kiwi_parcel.py), backgrounds [kiwi_background.py](/src/display/kiwi_background.py).
- Routing (REGION.KWI): [osm_region.py](/src/routing/osm_region.py), [region_tiles.py](/src/routing/region_tiles.py),
  [verify_osm_region.py](/src/routing/verify_osm_region.py).
- Search (IDX): [src/index/README.md](/src/index/README.md), open-data inputs [src/opendata/README.md](/src/opendata/README.md).
- Disc image: [ISO_BUILD.md](/docs/format/ISO_BUILD.md) ([iso_build.py](/src/disc/iso_build.py)), checks [iso_audit.py](/src/disc/iso_audit.py) and
  [preburn_check.py](/src/disc/preburn_check.py), one-command WA build [build_disc.sh](/scripts/build_wa_disc.sh), national recipes in
  [pipelines/au/](/pipelines/au) (Disc 4/5).
- Burning: [BURN.md](/docs/guide/burning.md) ([burn_dvd.sh](/scripts/burn_dvd.sh), [burn_dvdr_mac.sh](/scripts/burn_dvdr_mac.sh)).
- Self-describing discs: [docs/design/SELF_DESCRIBING_DISC.md](/docs/design/SELF_DESCRIBING_DISC.md).

## Checking a build
- Nav mock: [make_mock.sh](/scripts/make_mock.sh) renders a disc's tiles ([kiwi_tiles.py](/src/preview/kiwi_tiles.py)) into a bundle next to the
  mock page, so the page always shows that disc. The page itself stays local (it is written from the owner's manual).
- Comparisons with factory discs: [ISO_COMPARE.md](/docs/history/ISO_COMPARE.md), [src/analysis/](/src/analysis);
  file classification for releases: [pipelines/release/](/pipelines/release).

Before committing: `scripts/check_clean.sh` ([source](/scripts/check_clean.sh)). History of how this repo was
assembled from earlier working copies: [MERGE_2026-12-04.md](/docs/history/MERGE_2026-12-04.md).
