# National (Australia) build

Goal: one command, `pipelines/au/build_all.sh PROFILE [STAGE...]`, that turns public data (OpenStreetMap Australia,
optionally conflated with Main Roads WA open data, G-NAF, ABS) plus your own factory disc into a car disc with every
fix that went into Disc 5d (R26_V04), checked like [pipelines/wa](/pipelines/wa/README.md). Status: **working** (Disc 5f, tag `disc5f`; walkthrough: [rebuild-a-map.md](/docs/guide/rebuild-a-map.md)). Discs 4 and 5 were made with the step scripts kept in this folder for the record (`patch*.sh`,
`assemble_*.sh`, `disc5d/`); the new pipeline replaces them.

## Stages (design)
| Stage | Steps | Code | Disc 5d equivalent |
|---|---|---|---|
| `check` | input checksums, toolchain | [check_env.py](/pipelines/wa/steps/check_env.py) | - |
| `params` | read the disc parameters once into `WORK/params` (or use `DISC_PARAMS` and read no disc); Australian parcel boxes (L0 and L1-L6) | [disc_params.py](/src/disc/disc_params.py), [export_boxes_au.py](/pipelines/au/steps/export_boxes_au.py) | `au_boxes_*.json` |
| `conflate` | optional: Main Roads WA into the Australia extract (`USE_MRWA=1`) | `steps/mrwa_conflate.py` (osmium-tool) | new |
| `routing` | national link IDs (non-routable from 3,000,001), REGION cut along L0 tiles, route levels, region lookup | [osm_link_ids.py](/src/routing/osm_link_ids.py), [osm_region.py](/src/routing/osm_region.py), [region_tiles.py](/src/routing/region_tiles.py) | `REGION_AU_TILES.KWI` |
| `extract` | features, coast/land/state borders, places + ABS rank, localities with states, L0 extra links | [national/](/pipelines/au/national) extract scripts | pack3 inputs |
| `levels` | L1-L6 content; national road order (pack11 road join); budgets; background caps; ABS-ranked labels spaced per car screen; L1-L4 name caps; L5 highways; L6 whole-country view; sea fill | `budget_au.py`, `bgcap.py`, `aucode_thin_screen.py`, [l5_roads.py](/src/display/l5_roads.py), **new**: `l6_view.py`, `sea_fill.py`, `namecap.py` | pack3/9/9b/10/11/12 |
| `street` | L0 content in regional shards; L0 roads (routable, state in admin records, point and road-object caps, house numbers); de-integration of over-full slots | `osm_levels_au.py`, `osm_l0_roads_au.py`, `au_deintegrate.py` | pack3/5/6/7/11 |
| `index` | G-NAF per state, OSM POIs, link snap, zones, POI re-snap, Australia-only zone layer | [src/index/](/src/index) | `au_v04au` |
| `map` | the common map: ALLDATA (+ region refs) with no factory content, INDEXDAT, coverage pictures, /ZSOURCE (sources by URL and sha256, the scripts at the build commit, the rebuild command; [zsource.py](/pipelines/au/steps/zsource.py)) | [kiwi_build_levels.py](/src/display/kiwi_build_levels.py), [region_refs.py](/src/routing/region_refs.py), [kiwi_compact.py](/src/display/kiwi_compact.py) `--drop-tail` | Disc 5d ALLDATA |
| `disc` | for each factory disc in `FACTORY_DISCS`: add that disc's Denso support records to the common map, ISO from that disc's layout, audit (`CLEAN`), pre-burn gate | [disc_bind.py](/src/disc/disc_bind.py), [iso_build.py](/src/disc/iso_build.py) | Disc 5d image |
| `release` | for each factory disc, what others need besides their own factory disc, in `WORK/release` (with more than one disc: `WORK/release/<part number>/` for each): our files, a recipe of the files to take or patch from the factory disc, [splice_disc.py](/pipelines/release/splice_disc.py) and a README, plus `<image>-release.zip` of the folder for upload; checked by splicing the factory disc again ([share-a-map.md](/docs/guide/share-a-map.md)) | [make_release.py](/pipelines/release/make_release.py) | new |
| `verify` | checksums of every output | [verify_outputs.py](/pipelines/wa/steps/verify_outputs.py) | - |

Principle: every cap is applied when content is generated, so no later patch rounds are needed; the pre-burn gate
must pass with no exceptions. The gate's per-parcel limits are the profile's `DETAIL_LIMITS` set
([detail_limits.py](/src/core/detail_limits.py)): `factory` for the published R26_V04, the newest set for new discs.
The generators' caps stay at 90% of the factory maxima whichever set the gate uses. `BBOX` in the profile limits a build to a test area for fast iteration.
`factory` and `assemble` still work as stage names (`factory` runs `params`; `assemble` runs `map` and `disc`).

## One map, several factory discs
The build reads the factory disc as late as it can ([factory-disc-reads.md](/docs/format/factory-disc-reads.md) lists
every read and the stage it moved to):

1. `params` reads the **disc parameters** once: the parcel grid the map is built on (which slots hold a parcel, divided
   or integrated, each parcel's header), the index manifest files and the coverage pictures. They go into a folder that
   mirrors the disc's paths, so the build steps read it as they read the disc. `ALLDATA.KWI` there is a sparse skeleton
   of the same size: no map content and no Denso support data. Keep the folder and set `DISC_PARAMS` to it, and later
   builds need no disc until `disc`.
2. Every stage up to `map` works from the parameters. `map` ends with the **common map**: an `ALLDATA.KWI` that ends
   after our parcels and holds no factory content.
3. `disc` finishes the common map for each disc in `FACTORY_DISCS` (`;` between file names): it adds that disc's own
   Denso support records after the map, at the same place within a sector as on that disc, and points that disc's
   record table at them. Then it builds that disc's image, audits it and runs the pre-burn gate on it.
4. `release` makes one release per disc, so each downloader's recipe was made from the disc they own.

Two discs can share one common map when they have the same grid and parcel headers. Check that before a build:
```sh
uv run src/disc/disc_params.py extract "464210-2900 Aus 24 NZ 13.iso" params_2900
uv run src/disc/disc_params.py extract "464210-2410 Aus 21 NZ 10.iso" params_2410
uv run src/disc/disc_params.py compare params_2900 params_2410
```
`compare` ends with a verdict and exits 0 when one map fits both, 1 when the grid or headers differ (the map can still
be finished with that disc, but test it in the car before sharing it). `disc` runs the same check for each other disc
and reports it without stopping. The first disc in `FACTORY_DISCS` gives the parameters; otherwise every disc is
treated alike: with more than one, each gets `WORK/disc/<part number>/<image>_<part number>.iso` and
`WORK/release/<part number>/`. A one-disc build keeps the paths in the profile's `.sha256`. With more than one disc,
each image's `VERSION.TXT` also names the factory disc it was finished from, so the unit shows which one is in the car:
`COMMENT=ver.A13_R26_V05;` on the 2017 disc (factory `R24_V13`), `ver.A10_R26_V05;` on the 2014 disc (factory
`R21_V10`). That is 24 bytes, where every disc tested so far had 20; check the version screen on the first burn
(`DISC_TAG=0` turns it off, `DISC_TAG=1` turns it on for a one-disc build). `uv run src/disc/selftest_disc_params.py` checks the tools on three
synthetic discs (a few seconds, no factory data). The WA pipeline is unchanged.
