# Make a new map

Do [Rebuild a published map](/docs/guide/rebuild-a-map.md) first: it sets up the work folder and Python, and proves
your setup produces identical output.

A new map is a new **profile**: a small text file that names the inputs and fixes every version string, so the same
profile always rebuilds the same disc. The steps below make a Western Australia disc from newer OpenStreetMap data.

## 1. Get newer data
Download the current Western Australia extract from [Geofabrik](https://download.geofabrik.de/australia-oceania/australia.html)
into the work folder and give it a dated name, for example `western-australia-270115.osm.pbf`. Keep the file: the
profile is tied to its exact bytes. A newer [G-NAF](https://data.gov.au/data/dataset/geocoded-national-address-file-g-naf)
release works the same way.

## 2. Record the inputs
```sh
cd ~/kiwi-work
shasum -a 256 "464210-2900 Aus 24 NZ 13.iso" western-australia-270115.osm.pbf \
  g-naf_nov26_allstates_gda2020_psv_120.zip > kiwi-tools/pipelines/wa/discs/mymap.inputs.sha256
```

## 3. Write the profile
```sh
cp kiwi-tools/pipelines/wa/discs/disc2.env kiwi-tools/pipelines/wa/discs/mymap.env
```
Edit `mymap.env`:

| Setting | Set it to |
|---|---|
| `DISC` | your disc number (1, 2, 3 ...) |
| `VERSION_TEXT` | `'COMMENT=ver.R26_V0N;'`, shown by the unit; use a new value for every disc you burn |
| `DATA_VERSION`, `INDEXDAT_STAMP` | today's date (`yy/mm/dd/nn` and `yyyy-mm-ddT00:00:00`), set once and never changed |
| `ISO_NAME` | a file name for the image |
| `PBF_FILE`, `GNAF_FILE` | the input file names from step 1 (add the lines) |
| `INPUTS` | `pipelines/wa/discs/mymap.inputs.sha256` (add the line) |
| `EXPECTED` | leave empty for now |

## 4. Build
```sh
WORK=~/kiwi-work/build_mymap kiwi-tools/pipelines/wa/build_all.sh pipelines/wa/discs/mymap.env check factory osm assemble
```
The `assemble` stage must end with the audit saying `CLEAN` and the pre-burn checks passing. Then
[preview](/docs/guide/preview.md), [burn and check in the car](/docs/guide/burning.md).

## 5. Record it, so it can be rebuilt
```sh
kiwi-tools/.venv/bin/python kiwi-tools/pipelines/wa/steps/hash_outputs.py build_mymap > kiwi-tools/pipelines/wa/discs/mymap.sha256
```
Set `EXPECTED=pipelines/wa/discs/mymap.sha256` in the profile, then build once more into a new, empty folder with
all stages (`WORK=~/kiwi-work/build_mymap2 ... mymap.env`). It must end with `0 bad`. Commit the profile and the two
`.sha256` files.

## Changing what goes on the map
Road classes, labels, scale budgets, search and routing are all code under [src/](/src); see [AGENTS.md](/AGENTS.md)
and the format notes in [docs/format/](/docs/format). Every change ends with steps 4 and 5 and a car check.

## Whole of Australia
The current car map covers all of Australia. Its step scripts are in [pipelines/au/](/pipelines/au) (Discs 4 and 5,
see [docs/DISC_LOG.md](/docs/DISC_LOG.md)); they are not yet a one-command profile like the Western Australia build.
