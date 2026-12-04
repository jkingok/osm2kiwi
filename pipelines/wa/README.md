# Reproducing a WA KIWI disc image

This rebuilds a Western Australia nav disc for the 2010 Prado (Denso DVD, KIWI format) **bit for bit**
from public data, your own factory disc image, and the scripts in this repository. Once the inputs are on
disk, no AI, no network and no hand steps are involved. One command runs the whole pipeline and then checks
every intermediate and the final image against recorded sha256 values.

The reference machine is **Ubuntu 24.04 on an x86-64 PC**. macOS works too (section 8).

| Disc | Profile | Image | sha256 |
|---|---|---|---|
| 1 (car-tested 2026-11-28, tag `disc1`) | [`pipelines/wa/discs/disc1.env`](/pipelines/wa/discs/disc1.env) | `WA_R26_V00_denso.iso`, 1,087,504,384 B | `970c23b4132c3c1744c68d650da0c682176cede965d86e75e4c7edda3deacaa2` |
| 2 (next) | [`pipelines/wa/discs/disc2.env`](/pipelines/wa/discs/disc2.env) | `WA_R26_V01_disc2.iso` | recorded after its first clean build |

Each disc that goes into the car gets its own profile and a new version ([`DISC_LOG.md`](/docs/DISC_LOG.md)): Disc N is
`COMMENT=ver.R26_V(N-1);`, with its own ALLDATA data version and INDEXDAT stamp. All of these are fixed strings
in the profile, never the clock, so a profile always rebuilds the same image.

## 1. What you need on the Ubuntu PC

Put these in one folder, the work folder (`$KIWI_WORK`, for example `~/kiwi-work`), and clone this repo into it as `kiwi-tools/`. The build stops if any checksum differs.

| File | sha256 | Where it comes from |
|---|---|---|
| `kiwi-tools/` (git repository) | tag `repro-1` | Copy it from the build machine as a git bundle (section 2) |
| `western-australia-261124.osm.pbf` (116,536,776 B) | `09c54ecc28d4f9fb09471e34c00bbbd18548ce5caf9f07f6b909f1729ad2939a` | Geofabrik daily extract of 2026-11-24 (`https://download.geofabrik.de/australia-oceania/australia/western-australia-261124.osm.pbf`). Geofabrik deletes old daily extracts, so copy yours from the build machine and keep it. © OpenStreetMap contributors, ODbL |
| `g-naf_nov26_allstates_gda2020_psv_120.zip` (1,729,231,139 B) | `38b947538a6af8112f41228c37f54b317a41e6ae088f85fd884e02c269cead31` | G-NAF November 2026, GDA2020, PSV, from data.gov.au ("Geocoded National Address File"). © Geoscape Australia, CC BY 4.0 |
| `464210-2900 Aus 24 NZ 13.iso` (5,138,743,296 B) | `52c6105903e6b84a952f6dd246b3efae6a906d4eb25dbeb17912189736acd7b2` | Your own factory disc. Keep it under your control: copy it only between your own machines (USB drive or your LAN), never to a cloud service |
| optional: `opendata/mrwa/` | [`pipelines/wa/mrwa.sha256`](/pipelines/wa/mrwa.sha256) | Main Roads WA open data (CC BY 4.0) and the augmented extract `statewide/wa_mrwa.osm.pbf` (`2d305c35…1090`). Only used by a profile with `USE_MRWA=1` |

Disk: about 15 GB free. Memory: 16 GB with the default `JOBS=3`; with 8 GB set `JOBS=1` (same output, slower).
Time: about 25 minutes on a 4-core PC.

## 2. Bring the files over from the build machine

On the build machine:

```sh
cd $KIWI_WORK
git -C kiwi-tools bundle create ~/kiwi-tools.bundle repro --tags
shasum -a 256 ~/kiwi-tools.bundle
# copy to a USB drive: kiwi-tools.bundle, western-australia-261124.osm.pbf,
#   g-naf_nov26_allstates_gda2020_psv_120.zip, "464210-2900 Aus 24 NZ 13.iso"  (and opendata/mrwa/ if wanted)
```

On the Ubuntu PC:

```sh
mkdir -p $KIWI_WORK && cd $KIWI_WORK
cp /media/$USER/<usb>/{kiwi-tools.bundle,western-australia-261124.osm.pbf,g-naf_nov26_allstates_gda2020_psv_120.zip} .
cp "/media/$USER/<usb>/464210-2900 Aus 24 NZ 13.iso" .
git clone -b repro kiwi-tools.bundle kiwi-tools
git -C kiwi-tools checkout repro-1          # the tagged release
sha256sum -c kiwi-tools/pipelines/wa/inputs.sha256 # all three must say OK
```

## 3. Toolchain (once)

```sh
sudo apt update
sudo apt install -y git curl ca-certificates          # build
sudo apt install -y growisofs dvd+rw-tools           # burning only (BURN.md)
curl -LsSf https://astral.sh/uv/0.13.4/install.sh | sh   # puts uv in ~/.local/bin
exec $SHELL -l                                        # pick up ~/.local/bin
cd $KIWI_WORK && kiwi-tools/pipelines/wa/setup_env.sh
```

[`setup_env.sh`](/pipelines/wa/setup_env.sh) makes `$KIWI_WORK/.venv-kiwi`: CPython 3.13.16 (downloaded by uv) and exactly these wheels,
each pinned by sha256 in [`pipelines/wa/requirements.lock`](/pipelines/wa/requirements.lock). It ends by printing the versions and stops if any differs.

| Tool | Version |
|---|---|
| CPython | 3.13.16 (python-build-standalone, via uv 0.13.4) |
| pyosmium | 4.3.2 (libosmium 2.23.1) |
| shapely | 2.2.0 (GEOS 3.14.1, bundled in the wheel) |
| numpy | 2.5.3 |
| protobuf | 7.36.2 |

The system Python is not used. After this step the build needs no network.

## 4. Build

```sh
cd $KIWI_WORK
kiwi-tools/pipelines/wa/build_all.sh pipelines/wa/discs/disc1.env        # rebuild Disc 1
```

The output goes to `$KIWI_WORK/rebuild_disc1/`; set `WORK=...` to use another, empty folder. The script runs
these stages in order and stops at the first error:

| Stage | What it does |
|---|---|
| `check` | sha256 of the inputs; toolchain versions |
| `factory` | extracts the template files below from the factory ISO and checks them against [`pipelines/wa/factory_files.sha256`](/pipelines/wa/factory_files.sha256); exports the parcel box lists (grid geometry) |
| `osm` | open data only: shared road link IDs, REGION (routing), all seven map levels, names, routable street-level roads, G-NAF addresses, OSM POIs, address/POI-to-road snapping, junction cache |
| `assemble` | ALLDATA, the /IDX search set (validates itself, must say `VALIDATE PASS`), INDEXDAT stamp, WA coverage pictures, the ISO with the profile's version and volume id, the TomTom audit (must say `CLEAN`) and the pre-burn structure gate |
| `verify` | compares every output with the profile's `EXPECTED` file (79 entries for Disc 1) |

Single stages work too, for example `kiwi-tools/pipelines/wa/build_all.sh pipelines/wa/discs/disc1.env assemble verify`.

### Success looks like

```
OK       iso/WA_R26_V00_denso.iso
79 checked, 0 bad
```

and `sha256sum $KIWI_WORK/rebuild_disc1/iso/WA_R26_V00_denso.iso` prints `970c23b4…caa2`.

## 5. Make the next disc

1. Edit [`pipelines/wa/discs/disc2.env`](/pipelines/wa/discs/disc2.env) (or copy it to `discN.env`): `VERSION_TEXT` = `COMMENT=ver.R26_V(N-1);`,
   `DATA_VERSION` and `INDEXDAT_STAMP` set once to the build date, plus any fix switches. Commit it.
2. `kiwi-tools/pipelines/wa/build_all.sh pipelines/wa/discs/disc2.env check factory osm assemble`
3. Record the result: `.venv-kiwi/bin/python kiwi-tools/pipelines/wa/steps/hash_outputs.py rebuild_disc2 > kiwi-tools/pipelines/wa/discs/disc2.sha256`,
   set `EXPECTED=pipelines/wa/discs/disc2.sha256` in the profile, commit, and tag it (`git tag discN`).
4. A second clean build in a new `WORK` folder must then pass `verify`. Burn only that image ([BURN.md](/docs/guide/burning.md)),
   and add the disc to [`DISC_LOG.md`](/docs/DISC_LOG.md).

Code fixes (for example the street-name, suburb-list and routing fixes after the Disc 1 car test) go in as
commits on the repo; the profile pins the version strings. `USE_MRWA=1` switches the input to the Main Roads WA
augmented extract.

## 6. What is still taken from the factory disc

[`iso_audit.py`](/src/disc/iso_audit.py) checks that no factory map content is left. The build reads the factory ISO only for:

| Taken from the factory ISO | Why |
|---|---|
| Copied unchanged: `LOADING.KWI` (loader/firmware), `DICVCE56.KWI` (voice), pictographs and icons (`GRA256D`, `KGRA256`, `KPCT256`, `KPCT2DT`, `PCT256D`, `PCT2DAT`, `PCT2MNG`, `VAR256D`), `METADATA.KWI`, `SPEC.KWI`, `COVERAGE.TXT`, `COVERAGE.BIN`, `VIRTUAL0/1.DAT` | The head unit's own software, voice and symbols; no map content |
| ISO layout: file order, timestamps, UDF ids (`iso_build.py layout`) | So the image looks like a factory premaster; timestamps come from the factory disc, not the clock. The volume id is replaced from the profile |
| `ALLDATA.KWI` header, management tables and parcel grid; the Denso support tail (records 4, 6, 7, 21, 27: parameters, graphics, voice, availability grid, pictures) copied byte for byte | The format template, and tables the unit needs to draw (Disc 0 without them drew nothing). All factory parcels are dropped |
| `INDEXDAT.KWI`, `IDX/ZONESEL.IDX`, `IDX/ZN*SRC.IDX` as format templates | Search-index volume headers, titles, boxes, mesh origin |
| `IDX/ARGSR001.IDX` unchanged | The Denso POI genre menu (no map content), kept by your choice |
| Header and palette of each `COVERAGE/*.BMP` | Exact size, depth and palette the unit expects; all pixels are new |

## 7. If a checksum differs

`verify` lists every file in pipeline order; look at the **first** `DIFFERS`.

* `check` fails: wrong or damaged input. Copy it again.
* `toolchain mismatch`: run [`setup_env.sh`](/pipelines/wa/setup_env.sh) again; never install packages into the venv by hand.
* `routing/`, `osm/` or `idx/opendata|links` differ: check `git -C kiwi-tools status` is clean and
  `git -C kiwi-tools describe --tags` says `repro-1`.
* Only `display/`, `idx/wa_full/`, `idx/INDEXDAT.KWI` or `iso/` differ: the factory ISO or the profile.

`pipelines/wa/steps/hash_outputs.py WORK` prints a build's hashes in the same format, so two builds can be compared with `diff`.

## 8. How it is kept deterministic, and on which machines it was proven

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

## 9. Keep a copy

Upstream sites remove old releases. Keep `kiwi-tools.bundle`, the pbf, the G-NAF zip and the factory ISO
together on a backup drive (the factory ISO is yours; do not share it). Add `~/.cache/uv` if you want
the toolchain offline too.
