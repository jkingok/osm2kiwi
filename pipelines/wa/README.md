# Reproducing a WA KIWI disc image

This rebuilds a Western Australia nav disc for the 2010 Prado (Denso DVD, KIWI format) **bit for bit**
from public data, your own factory disc image, and the scripts in this repository. Once the inputs are on
disk, no AI, no network and no hand steps are involved. One command runs the whole pipeline and then checks
every intermediate and the final image against recorded sha256 values.

Proven on Linux x86-64 and arm64 and on macOS arm64 (see the proof record below).

| Disc | Profile | Image | sha256 |
|---|---|---|---|
| 1 (car-tested 2026-11-28, tag `disc1`) | [`pipelines/wa/discs/disc1.env`](/pipelines/wa/discs/disc1.env) | `WA_R26_V00_denso.iso`, 1,087,504,384 B | `970c23b4132c3c1744c68d650da0c682176cede965d86e75e4c7edda3deacaa2` |
| 2 (next) | [`pipelines/wa/discs/disc2.env`](/pipelines/wa/discs/disc2.env) | `WA_R26_V01_disc2.iso` | recorded after its first clean build |

Each disc that goes into the car gets its own profile and a new version ([`DISC_LOG.md`](/docs/DISC_LOG.md)): Disc N is
`COMMENT=ver.R26_V(N-1);`, with its own ALLDATA data version and INDEXDAT stamp. All of these are fixed strings
in the profile, never the clock, so a profile always rebuilds the same image.

## Running it
Step by step, from an empty folder: [docs/guide/rebuild-a-map.md](/docs/guide/rebuild-a-map.md). In short, with the
inputs in the work folder:
```sh
kiwi-tools/pipelines/wa/setup_env.sh                                   # uv sync --locked + version check
kiwi-tools/pipelines/wa/build_all.sh pipelines/wa/discs/disc2.env      # all stages: check factory osm assemble release verify
```
Single stages work too, for example `... disc2.env assemble verify`. `release` writes what you may share
([share-a-map.md](/docs/guide/share-a-map.md)). Options (environment): `WORK` output folder,
`JOBS` (1..3, parallel map-content jobs; 3 needs 16 GB), `KIWI_WORK` work folder, `PYTHON` interpreter.

## Make the next disc (see also [make-a-new-map.md](/docs/guide/make-a-new-map.md))

1. Edit [`pipelines/wa/discs/disc2.env`](/pipelines/wa/discs/disc2.env) (or copy it to `discN.env`): `VERSION_TEXT` = `COMMENT=ver.R26_V(N-1);`,
   `DATA_VERSION` and `INDEXDAT_STAMP` set once to the build date, plus any fix switches. Delete `COVERAGE_CREDITS=0`
   (it keeps the burned Disc 2's coverage pictures): a new disc gets the credits page, which prints its version and date.
   Delete `DETAIL_LIMITS=factory` too, so the pre-burn check uses the newest detail limits
   ([detail_limits.py](/src/core/detail_limits.py)). Commit it.
2. `kiwi-tools/pipelines/wa/build_all.sh pipelines/wa/discs/disc2.env check factory osm assemble`
3. Record the result: `.venv-kiwi/bin/python kiwi-tools/pipelines/wa/steps/hash_outputs.py rebuild_disc2 > kiwi-tools/pipelines/wa/discs/disc2.sha256`,
   set `EXPECTED=pipelines/wa/discs/disc2.sha256` in the profile, commit, and tag it (`git tag discN`).
4. A second clean build in a new `WORK` folder must then pass `verify`. Burn only that image ([BURN.md](/docs/guide/burning.md)),
   and add the disc to [`DISC_LOG.md`](/docs/DISC_LOG.md).

Code fixes (for example the street-name, suburb-list and routing fixes after the Disc 1 car test) go in as
commits on the repo; the profile pins the version strings. `USE_MRWA=1` switches the input to the Main Roads WA
augmented extract.

## What is still taken from the factory disc

[`iso_audit.py`](/src/disc/iso_audit.py) checks that no factory map content is left. The build reads the factory ISO only for:

| Taken from the factory ISO | Why |
|---|---|
| Copied unchanged: `LOADING.KWI` (loader/firmware), `DICVCE56.KWI` (voice), pictographs and icons (`GRA256D`, `KGRA256`, `KPCT256`, `KPCT2DT`, `PCT256D`, `PCT2DAT`, `PCT2MNG`, `VAR256D`), `METADATA.KWI`, `SPEC.KWI`, `COVERAGE.TXT`, `COVERAGE.BIN`, `VIRTUAL0/1.DAT` | The head unit's own software, voice and symbols; no map content |
| ISO layout: file order, timestamps, UDF ids (`iso_build.py layout`) | So the image looks like a factory premaster; timestamps come from the factory disc, not the clock. The volume id is replaced from the profile |
| `ALLDATA.KWI` header, management tables and parcel grid; the Denso support tail (records 4, 6, 7, 21, 27: parameters, graphics, voice, availability grid, pictures) copied byte for byte | The format template, and tables the unit needs to draw (Disc 0 without them drew nothing). All factory parcels are dropped |
| `INDEXDAT.KWI`, `IDX/ZONESEL.IDX`, `IDX/ZN*SRC.IDX` as format templates | Search-index volume headers, titles, boxes, mesh origin |
| `IDX/ARGSR001.IDX` unchanged | The Denso POI genre menu (no map content), kept by your choice |
| Header and palette of each `COVERAGE/*.BMP` | Exact size, depth and palette the unit expects; all pixels are new |

## If a checksum differs

`verify` lists every file in pipeline order; look at the **first** `DIFFERS`.

* `check` fails: wrong or damaged input. Copy it again.
* `toolchain mismatch`: run [`setup_env.sh`](/pipelines/wa/setup_env.sh) again; never install packages into `.venv` by hand.
* `routing/`, `osm/` or `idx/opendata|links` differ: check `git -C kiwi-tools status` is clean and that you are on
  the commit the profile's checksums were recorded with.
* Only `display/`, `idx/wa_full/`, `idx/INDEXDAT.KWI` or `iso/` differ: the factory ISO or the profile.

`pipelines/wa/steps/hash_outputs.py WORK` prints a build's hashes in the same format, so two builds can be compared with `diff`.

## How it is kept deterministic, and on which machines it was proven

* Every input is pinned by sha256, and so is every factory file the build reads after extraction.
* No step reads the clock or uses randomness. Version, data version, INDEXDAT stamp, volume id and coverage tag
  come from the profile. [`build_all.sh`](/pipelines/wa/build_all.sh) sets `LC_ALL=C`, `TZ=UTC`, `PYTHONHASHSEED=0`.
* The /IDX build uses integer arithmetic only (no libm, explicit tie-breaks), so it is identical on any CPU.
* Map geometry: GEOS returns the same pieces in a platform-dependent order. Profiles with `CANONICAL_CONTENT=1`
  (Disc 2 onwards) sort them ([`pipelines/wa/steps/canonical_content.py`](/pipelines/wa/steps/canonical_content.py)), which makes macOS arm64 and Linux x86-64
  output identical. Disc 1 predates that step, so its profile reproduces bit for bit on x86-64 Linux only.
* gzip intermediates carry a timestamp, so `EXPECTED` files hold the hash of their decompressed content;
  pickles and `.npz` caches are not checked.

Proof record (2026-11-28):

| What | Machine | Result |
|---|---|---|
| Open-data stage (routing 4 files, map content 13, IDX inputs 7) | Linux x86-64, glibc 2.39 (same as Ubuntu 24.04), Python 3.13.16 and 3.13.18 | Identical to the files Disc 1 was built from |
| IDX inputs with the deterministic IDX code | Linux x86-64 and Linux arm64 | Identical |
| Routing, street-level roads, names | macOS arm64 (native) vs Linux x86-64 | Identical |
| Map geometry after canonical ordering | macOS arm64 vs Linux x86-64 | Identical |
| Assembly from those intermediates (ALLDATA, IDX, INDEXDAT, coverage, ISO) | Linux arm64, Python 3.13.16 | `WA_R26_V00_denso.iso` = `970c23b4…caa2`, the burned Disc 1 |

## Keep a copy

Upstream sites remove old releases. Keep the pbf, the G-NAF zip and the factory ISO
together on a backup drive (the factory ISO is yours; do not share it). Add `~/.cache/uv` if you want
the toolchain offline too.
