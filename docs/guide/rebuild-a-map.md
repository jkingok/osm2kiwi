# Rebuild a published map

This walkthrough rebuilds the published Australia map disc (Disc 5f, version R26_V04) from public data and your own
factory disc with one command, then checks the result against the checksums recorded in this repo. If the last step
says `0 bad`, your disc image is identical, byte for byte, to the published one.

| | |
|---|---|
| Time | about 3 hours on a recent Apple-silicon laptop (search index about 1 hour, street level about 1 hour) |
| Memory | 24 GB recommended (`JOBS=2` works with 16 GB, slower) |
| Disk | about 60 GB free during the build; the finished image is 2.3 GB |
| Network | only for the downloads in step 3 and for uv in step 4 |

## 1. Install the tools (once)
- [uv](https://docs.astral.sh/uv/getting-started/installation/) (macOS and Linux: `curl -LsSf https://astral.sh/uv/install.sh | sh`,
  then open a new terminal).
- git and osmium-tool: macOS with [Homebrew](https://brew.sh/): `brew install git osmium-tool`;
  Ubuntu: `sudo apt install git osmium-tool`.

## 2. Make a work folder and get the code
```sh
mkdir -p ~/kiwi-work && cd ~/kiwi-work
git clone git@github.com:jkingok/osm2kiwi-internal.git kiwi-tools
git -C kiwi-tools checkout disc5f          # the exact code the published disc was built with
```
Everything below runs from `~/kiwi-work`. Any folder works; the scripts find it because it holds `kiwi-tools/`.

## 3. Inputs
Put your factory disc image, `464210-2900 Aus 24 NZ 13.iso` ([factory-disc.md](/docs/guide/factory-disc.md)), in the work
folder. Everything else is downloaded and checked by the build's first stage (`fetch`) in step 5. To fetch it now instead, after step 4:
```sh
kiwi-tools/pipelines/au/build_all.sh pipelines/au/discs/au_r26_v04.env fetch
```
`fetch` prefers the exact originals: a file already in the work folder is used, and a missing one is downloaded from its
recorded address. Sources replace old releases, though: as of December 2026 the OpenStreetMap extract of 27 November and
the G-NAF file used for this disc are no longer served, and Main Roads WA layers change all the time. When an original
cannot be had, `fetch` prints a WARNING, downloads the source's latest version instead and the build continues; the disc
is then a newer map and step 6 reports differences. So that it can't be mistaken for the published disc, such a build gets
the next version (R26_V04 becomes R26_V05) and the OpenStreetMap extract's own date, on the disc, in the data version and
on the credits page; `MAP_VERSION=R26_Vnn` and `MAP_DATE=YYYY-MM-DD` before the command choose others. To rebuild the published disc exactly, put saved copies of the
originals in the work folder first (`MIRROR=<folder URL>` also works for a folder of exact copies).

The inputs, if you collect them yourself:

| Put it at | Where from |
|---|---|
| `464210-2900 Aus 24 NZ 13.iso` | your factory disc: [factory-disc.md](/docs/guide/factory-disc.md) |
| `australia-261127.osm.pbf` | OpenStreetMap Australia, 27 November 2026 ([Geofabrik](https://download.geofabrik.de/australia-oceania/australia.html); keeps only recent days, so keep your copy) |
| `g-naf_nov26_allstates_gda2020_psv_120.zip` | [G-NAF](https://data.gov.au/data/dataset/geocoded-national-address-file-g-naf), November 2026, GDA2020, PSV |
| `opendata/abs/2021_GCP_SAL_for_AUS_short-header.zip`, `opendata/abs/2021_GCP_LGA_for_AUS_short-header.zip` | [ABS Census 2021 DataPacks](https://www.abs.gov.au/census/find-census-data/datapacks), General Community Profile, Suburbs and Localities / Local Government Areas, all of Australia |
| `opendata/mrwa/` (26 files) | Main Roads WA open data: the files, URLs and checksums are listed in [pipelines/au/sources/mrwa_manifest.tsv](/pipelines/au/sources/mrwa_manifest.tsv) |

Check them (macOS `shasum -a 256 -c`, Linux `sha256sum -c`); every line must say `OK`:
```sh
shasum -a 256 -c kiwi-tools/pipelines/au/inputs.sha256
(cd opendata/mrwa && shasum -a 256 -c ../../kiwi-tools/pipelines/wa/mrwa.sha256)
```

## 4. Set up Python (once)
```sh
(cd kiwi-tools && uv sync --locked)
```
uv downloads Python 3.13.16 and the exact package versions in [uv.lock](/uv.lock) into `kiwi-tools/.venv`.

## 5. Build
```sh
kiwi-tools/pipelines/au/build_all.sh pipelines/au/discs/au_r26_v04.env
```
Everything goes into `~/kiwi-work/build_au_r26_v04/`. The stages, in order (each one can be run alone by naming it
after the profile, for example `... au_r26_v04.env map disc`):

| Stage | What it does |
|---|---|
| `check` | input checksums, Python and package versions |
| `params` | reads what the map is built on from your factory disc image (its map tiles, search index layout, coverage pictures) into `params/`; the stages after it don't read the disc until `disc` |
| `conflate` | merges Main Roads WA speed limits, names and road data into the OpenStreetMap extract |
| `routing` | road link numbers and the route-planning network |
| `extract` | roads, coast, land, state borders, buildings, places, suburbs, ABS populations |
| `levels` | the six zoomed-out map levels, with size budgets, label spacing, highways and the whole-country view |
| `index` | address (G-NAF) and point-of-interest search for every state |
| `street` | street level in about 400 regional pieces; dense merged tiles are split |
| `map` | the map file, route-planning regions cut along the street tiles, search index, coverage pictures, `/ZSOURCE` |
| `disc` | finishes the map file with your factory disc's own support data, builds the disc image, then two checks: no factory map content left (`CLEAN`) and the pre-burn structure checks |
| `release` | the files you may share ([share-a-map.md](/docs/guide/share-a-map.md)) |

If a stage stops, fix the cause and run it again; `RESUME=1` keeps the finished street-level pieces.

## 6. Check the result
```sh
git -C kiwi-tools show main:pipelines/au/discs/au_r26_v04.sha256 > disc5f.sha256
kiwi-tools/.venv/bin/python kiwi-tools/pipelines/wa/steps/verify_outputs.py build_au_r26_v04 disc5f.sha256
```
Success ends with `0 bad`. The disc image is `build_au_r26_v04/disc/AU_R26_V04_osm.iso` (sha256 `5f628fe6…e182`).

The pre-burn check reports two known street tiles in Melbourne over the factory road-object maximum (Footscray and Deer
Park); Disc 4 and Disc 5 carried the same tiles without trouble. Every other check passes. This profile keeps the
factory limits it was judged by (`DETAIL_LIMITS=factory`), so the check reports the two tiles and the build goes on.
New profiles use the newer limits in [detail_limits.py](/src/core/detail_limits.py), which allow those two tiles.

Next: [preview it](/docs/guide/preview.md), then [burn and check it](/docs/guide/burning.md).

## Western Australia only
[pipelines/wa/](/pipelines/wa/README.md) builds a Western Australia disc in about 30 minutes, but it still produces the
first (Disc 1 era) map without the later size budgets, so its pre-burn check fails. Use the Australia build above.
