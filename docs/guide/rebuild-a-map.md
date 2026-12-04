# Rebuild a published map

> **Status (2026-12-04): draft.** The one-command build below runs end to end, but it still produces the first
> (Disc 1 era) Western Australia map: the size budgets and label rules added for later discs are not in it yet, so
> its pre-burn gate fails and no checksums are published for it. Do not burn its output. The Australia build is
> being turned into the same kind of command.

This walkthrough rebuilds the published Western Australia map disc from pinned inputs with one command, and checks
every intermediate file and the final image against the checksums recorded in this repo. If the last line says
`0 bad`, your disc image is identical, byte for byte, to the published one. It takes about 30 minutes on a recent
laptop and needs no network once the inputs are downloaded.

## 1. Install uv and git (once)
- uv: follow [the uv installation guide](https://docs.astral.sh/uv/getting-started/installation/)
  (macOS and Linux: `curl -LsSf https://astral.sh/uv/install.sh | sh`, then open a new terminal).
- git: macOS `xcode-select --install`; Ubuntu `sudo apt install git`.

## 2. Make a work folder and get the code
```sh
mkdir -p ~/kiwi-work && cd ~/kiwi-work
git clone <repository URL> kiwi-tools
```
Everything below runs from `~/kiwi-work`. Use any folder you like; the scripts find it because it holds `kiwi-tools/`.

## 3. Put the three inputs in the work folder
| File | Where from |
|---|---|
| `464210-2900 Aus 24 NZ 13.iso` | Your factory disc: [docs/guide/factory-disc.md](/docs/guide/factory-disc.md) |
| `western-australia-261124.osm.pbf` (116,536,776 bytes) | The OpenStreetMap extract of Western Australia from 24 November 2026 ([Geofabrik](https://download.geofabrik.de/australia-oceania/australia.html)). Geofabrik keeps only recent days, so keep your copy |
| `g-naf_nov26_allstates_gda2020_psv_120.zip` (1,729,231,139 bytes) | [G-NAF](https://data.gov.au/data/dataset/geocoded-national-address-file-g-naf), November 2026 release, GDA2020, PSV format |

Check them (macOS: `shasum -a 256 -c`; Linux: `sha256sum -c`):
```sh
shasum -a 256 -c kiwi-tools/pipelines/wa/inputs.sha256
```
All three must say `OK`.

## 4. Set up Python (once)
```sh
kiwi-tools/pipelines/wa/setup_env.sh
```
uv downloads Python 3.13.16 and the exact package versions in [uv.lock](/uv.lock) into `kiwi-tools/.venv`, then
prints the versions. It stops if anything differs from the versions the checksums were made with.

## 5. Build
```sh
kiwi-tools/pipelines/wa/build_all.sh pipelines/wa/discs/disc2.env
```
Everything goes into `~/kiwi-work/rebuild_disc2/`. The stages, in order:

| Stage | What it does |
|---|---|
| `check` | checksums of the inputs, Python and package versions |
| `factory` | copies the template files from your factory disc image and checks them |
| `osm` | open data only: road network and routing, all seven map scales, names, addresses, points of interest |
| `assemble` | the map file (ALLDATA.KWI), the search index, coverage pictures, the disc image, then two checks: no factory map content left (`CLEAN`) and the pre-burn structure checks |
| `verify` | compares every output with [pipelines/wa/discs/disc2.sha256](/pipelines/wa/discs/disc2.sha256) |

## 6. Success looks like
```
OK       iso/WA_R26_V01_disc2.iso
NN checked, 0 bad
```
The disc image is `rebuild_disc2/iso/WA_R26_V01_disc2.iso`. Next: [preview it](/docs/guide/preview.md), then
[burn and check it](/docs/guide/burning.md).

## If something differs
`verify` lists every file in build order; look at the first one marked `DIFFERS`.
- `check` failed: an input is wrong or damaged; download or copy it again.
- `toolchain mismatch`: run `setup_env.sh` again and do not install packages into `.venv` by hand.
- Otherwise make sure `git -C kiwi-tools status` shows no changes and you used a new, empty output folder
  (`WORK=~/kiwi-work/rebuild_try2 kiwi-tools/pipelines/wa/build_all.sh ...`).

More detail on the pipeline, and how it is kept deterministic: [pipelines/wa/README.md](/pipelines/wa/README.md).
