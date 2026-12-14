# Make a new map

Do [Rebuild a published map](/docs/guide/rebuild-a-map.md) first: it sets up the work folder and Python, and proves
your setup produces identical output.

A new map is a new **profile**: a small text file that names the inputs and fixes every version string, so the same
profile always rebuilds the same disc. The steps below make an Australia disc from newer data.

## 1. Get the current data, and record it
```sh
cd ~/kiwi-work
kiwi-tools/.venv/bin/python kiwi-tools/pipelines/au/steps/fetch_inputs.py . --inputs kiwi-tools/pipelines/au/inputs.sha256 \
  --mrwa --latest kiwi-tools/pipelines/au/discs/mymap.inputs.sha256
```
This downloads the current OpenStreetMap Australia extract (Geofabrik, saved under its dated name), the newest G-NAF
GDA2020 release (data.gov.au), the ABS 2021 packs and the Main Roads WA layers, and writes their sha256 to
`mymap.inputs.sha256` (and the Main Roads WA list to `mymap.inputs.mrwa.sha256`). It prints the `PBF_FILE` and
`GNAF_FILE` names for step 2. Keep these files: the profile is tied to their exact bytes, and the sources move on. Update
[pipelines/au/sources/](/pipelines/au/sources) so `/ZSOURCE` lists the new files.

## 2. Write the profile
```sh
cp kiwi-tools/pipelines/au/discs/au_r26_v04.env kiwi-tools/pipelines/au/discs/mymap.env
```
Edit `mymap.env`:

| Setting | Set it to |
|---|---|
| `DISC` | your disc number |
| `VERSION_TEXT` | `'COMMENT=ver.R26_V0N;'`, shown by the unit; a new value for every disc you burn |
| `DATA_VERSION`, `INDEXDAT_STAMP` | today (`yy/mm/dd/nn`, `yyyy-mm-ddT00:00:00`), set once and never changed |
| `PBF_FILE`, `GNAF_FILE` | the input file names from step 1 |
| `INPUTS` | `pipelines/au/discs/mymap.inputs.sha256` |
| `MRWA_SHA` | `pipelines/au/discs/mymap.inputs.mrwa.sha256` (with `USE_MRWA=1`) |
| `USE_MRWA` | `1` to merge Main Roads WA data (needs `opendata/mrwa/`), `0` for OpenStreetMap only |
| `ISO_NAME` | a file name for the image |
| `BBOX` | optional: `west,south,east,north` to build only a test area (for development; never burn it) |
| `DETAIL_LIMITS`, `PREBURN_STRICT` | delete both lines: they keep the published R26_V04's pre-burn verdict (factory limits, report and go on). Without them the pre-burn check uses the newest detail limits ([detail_limits.py](/src/core/detail_limits.py)) and stops the build on any parcel over them. To try a higher limit, set e.g. `DETAIL_LIMITS=car-2026-12,L0.mls=1100`, and check those tiles in the car |
| `COVERAGE_CREDITS` | optional: `0` to show a map inset on the second coverage page instead of the credits page. The credits page prints the version from `VERSION_TEXT` and the date from `INDEXDAT_STAMP`, so leave it on for a disc you share |

Commit the profile: `/ZSOURCE` on the disc records the commit the disc was built from.

## 3. Build
```sh
kiwi-tools/pipelines/au/build_all.sh pipelines/au/discs/mymap.env
```
The `assemble` stage must end with the audit saying `CLEAN` and the pre-burn checks passing (or only the tiles you have
decided to accept). For every tile over a limit, look at it before burning: [preview](/docs/guide/preview.md). Then
[burn and check in the car](/docs/guide/burning.md).

## 4. Record it, so it can be rebuilt
```sh
kiwi-tools/.venv/bin/python kiwi-tools/pipelines/wa/steps/hash_outputs.py build_mymap routing/link_ids.tsv levels/final_ \
  levels/names_L1-6 index/set/ disc/ALLDATA.KWI disc/REGION.KWI disc/INDEXDAT.KWI disc/ | grep -v manifest.json \
  > kiwi-tools/pipelines/au/discs/mymap.sha256
git -C kiwi-tools tag mymap        # the commit the disc was built from
```
A second build into a new, empty folder (`WORK=~/kiwi-work/build_mymap2 ...`) must give the same checksums. Commit
the `.sha256` file and add the disc to [docs/DISC_LOG.md](/docs/DISC_LOG.md).

## Changing what goes on the map
Road classes, labels, scale budgets, search and routing are all code under [src/](/src); see [AGENTS.md](/AGENTS.md)
and the format notes in [docs/format/](/docs/format). Every change ends with steps 3 and 4 and a car check.

