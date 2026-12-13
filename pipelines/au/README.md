# National (Australia) build

Goal: one command, `pipelines/au/build_all.sh PROFILE [STAGE...]`, that turns public data (OpenStreetMap Australia,
optionally conflated with Main Roads WA open data, G-NAF, ABS) plus your own factory disc into a car disc with every
fix that went into Disc 5d (R26_V04), checked like [pipelines/wa](/pipelines/wa/README.md). Status: **working** (Disc 5f, tag `disc5f`; walkthrough: [rebuild-a-map.md](/docs/guide/rebuild-a-map.md)). Discs 4 and 5 were made with the step scripts kept in this folder for the record (`patch*.sh`,
`assemble_*.sh`, `disc5d/`); the new pipeline replaces them.

## Stages (design)
| Stage | Steps | Code | Disc 5d equivalent |
|---|---|---|---|
| `check` | input checksums, toolchain | [check_env.py](/pipelines/wa/steps/check_env.py) | - |
| `factory` | extract template files; Australian parcel boxes (L0 and L1-L6) | [extract_factory.py](/pipelines/wa/steps/extract_factory.py), [export_boxes.py](/pipelines/wa/steps/export_boxes.py) | `au_boxes_*.json` |
| `conflate` | optional: Main Roads WA into the Australia extract (`USE_MRWA=1`) | `steps/mrwa_conflate.py` (osmium-tool) | new |
| `routing` | national link IDs (non-routable from 3,000,001), REGION cut along L0 tiles, route levels, region lookup | [osm_link_ids.py](/src/routing/osm_link_ids.py), [osm_region.py](/src/routing/osm_region.py), [region_tiles.py](/src/routing/region_tiles.py) | `REGION_AU_TILES.KWI` |
| `extract` | features, coast/land/state borders, places + ABS rank, localities with states, L0 extra links | [national/](/pipelines/au/national) extract scripts | pack3 inputs |
| `levels` | L1-L6 content; national road order (pack11 road join); budgets; background caps; ABS-ranked labels spaced per car screen; L1-L4 name caps; L5 highways; L6 whole-country view; sea fill | `budget_au.py`, `bgcap.py`, `aucode_thin_screen.py`, [l5_roads.py](/src/display/l5_roads.py), **new**: `l6_view.py`, `sea_fill.py`, `namecap.py` | pack3/9/9b/10/11/12 |
| `street` | L0 content in regional shards; L0 roads (routable, state in admin records, point and road-object caps, house numbers); de-integration of over-full slots | `osm_levels_au.py`, `osm_l0_roads_au.py`, `au_deintegrate.py` | pack3/5/6/7/11 |
| `index` | G-NAF per state, OSM POIs, link snap, zones, POI re-snap, Australia-only zone layer | [src/index/](/src/index) | `au_v04au` |
| `assemble` | ALLDATA (+ region refs), INDEXDAT, coverage pictures, /ZSOURCE (sources by URL and sha256, the scripts at the build commit, the rebuild command; [zsource.py](/pipelines/au/steps/zsource.py)), ISO, audit (`CLEAN`), pre-burn gate | [kiwi_build_levels.py](/src/display/kiwi_build_levels.py), [region_refs.py](/src/routing/region_refs.py), [iso_build.py](/src/disc/iso_build.py) | Disc 5d image |
| `release` | what others need besides their own factory disc, in `WORK/release`: our files, a recipe of the files to take or patch from the factory disc, [splice_disc.py](/pipelines/release/splice_disc.py) and a README, plus `<image>-release.zip` of the folder for upload; checked by splicing the factory disc again ([share-a-map.md](/docs/guide/share-a-map.md)) | [make_release.py](/pipelines/release/make_release.py) | new |
| `verify` | checksums of every output | [verify_outputs.py](/pipelines/wa/steps/verify_outputs.py) | - |

Principle: every cap is applied when content is generated, so no later patch rounds are needed; the pre-burn gate
must pass with no exceptions. The gate's per-parcel limits are the profile's `DETAIL_LIMITS` set
([detail_limits.py](/src/core/detail_limits.py)): `factory` for the published R26_V04, the newest set for new discs.
The generators' caps stay at 90% of the factory maxima whichever set the gate uses. `BBOX` in the profile limits a build to a test area for fast iteration.
