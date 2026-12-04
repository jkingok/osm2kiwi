# Self-describing disc: `/ZSOURCE` folder (design, 2026-11-29)

Goal (the owner): each car disc carries its own open source data, our scripts and a [README.md](/README.md), in a folder the
firmware never looks at, placed after every required entry. For the full-Australia disc first. Nothing burned.

## Layout on the disc

```
/ZSOURCE/README.md                                  what this disc is, sources, licences, sha256, how to rebuild
/ZSOURCE/KIWITOOL.ZIP                               our scripts + docs (all kiwi-tools branches, git archive)
/ZSOURCE/australia-261127.osm.pbf                   source files copied as downloaded (not re-zipped)
/ZSOURCE/2021_GCP_SAL_for_AUS_short-header.zip
/ZSOURCE/2021_GCP_LGA_for_AUS_short-header.zip
/ZSOURCE/MRWA.ZIP  (or the 28 .geojson.gz as-is)    Main Roads WA layers + MANIFEST.tsv
```

- Name `ZSOURCE` sorts after `VIRTUAL1.DAT` in the ISO 9660 and Joliet directories (which must be sorted),
  and [`iso_build.py`](/src/disc/iso_build.py) appends it last in UDF order, so its data sits after the last `/IDX` file at the end of the disc.
- Only loose scripts are zipped (the owner 2026-11-29); source downloads go on as-is so their sha256 match the publisher's.
  Joliet/UDF keep full names; ISO level-1 names are shortened (`2021_G~1.ZIP`), which no reader on Mac/Windows/Linux shows.
- MRWA is 28 small files: either keep them as-is (+28 entries) or one store-only zip. Default: as-is, it is only 28 entries.

## Will the car ignore it? Evidence

1. The firmware opens files by name through a filesystem driver: LOADING.KWI holds paths like
   `/dev/cd/cd1/slot0/COVERAGE.TXT` and mixed-case `Version.TXT`. Nothing indicates it walks directories.
2. Discs 1 and 2 had 66 of the factory's 134 files and loaded: the unit doesn't check the file set.
3. Factory discs already carry entries this car never reads (Lexus/other-model coverage BMPs, NZ zones);
   the V25 disc adds FORD and SUBARU folders.
4. Offline test (`$KIWI_WORK/build/selfdesc_test/DISC3_SELFDESC_TEST.iso`, Disc 3 + ZSOURCE with a README, KIWITOOL.ZIP
   and one ABS zip): all 134 Disc 3 files keep **identical LBAs and identical bytes**; UDF, Joliet and ISO all list
   ZSOURCE last at root; UDF names are full; LVID counts updated; data starts right after `/IDX/ZONESEL.IDX`.
   The only metadata that moves: ISO/Joliet directory extents (path table gains one level-2 entry, so level-3/4
   directories renumber by one) and UDF unique ids after the new node. The firmware resolves by name, so neither
   should matter.
5. Full-size test (`build/selfdesc_test/DISC3_ZSOURCE_FULL_TEST.iso`): Disc 3 + the whole national source set staged by
   [`stage_zsource.sh`](/scripts/stage_zsource.sh) (30 files, 1.214 GB) = **1,128,432 sectors, 2.311 GB**. Again all 134 Disc 3 files at identical
   LBAs and sizes. Rejoined MRWA road network sha256 matches MANIFEST.tsv; the PBF matches its recorded sha256.

Residual risk (HYP): a firmware that enumerates the root, or that keys a cache on the path table. Low, given 1-3.
Cheapest proof is to carry ZSOURCE on the next disc anyway: if that disc loads, it is proven; ZSOURCE is the only
structural change besides the map data, so a load failure would point straight at it (keep the factory disc to recover).

## Size budget (DVD-R SL cap in iso_build: 2,298,496 sectors = 4.707 GB)

| Part | Size |
|---|---:|
| Full-Australia disc estimate (DISC3_PLAN: firmware/graphics 0.34 + Denso tail 0.55 + parcels 0.9 + IDX 0.65 + REGION 0.04-0.06) | ~2.50 GB |
| australia-261127.osm.pbf | 0.979 GB |
| ABS 2021 GCP SAL + LGA for AUS | 0.116 GB |
| Main Roads WA (28 layers) | 0.113 GB |
| KIWITOOL.ZIP (7 branches, 462 files) | 0.001 GB |
| *Measured 2026-11-29 (Australia build thread): ALLDATA_AU 1,130,002,432 + IDX au_full 725,135,640 + REGION_AU 36,783,488 + LOADING 339,644,416 + ~12 MB small files* | *~2.24 GB* |
| **AU disc 4 image (AU_R26_V03_disc4.iso, sha be6ca868…7e18): 1,096,528 sectors = 2.246 GB; free on DVD-R 1,201,968 sectors = 2.46 GB** | |
| **With ZSOURCE copied (1.21 GB, ~593k sectors): ~3.46 GB, ~1.25 GB spare. G-NAF (1.73 GB) would also fit alone but not with the rest (2.94 GB > 2.46 GB), so it stays referenced** | |
| **Total without G-NAF (estimate)** | **~3.71 GB (about 1.0 GB spare)** |
| G-NAF Nov 2026 all states (`g-naf_nov26_allstates_gda2020_psv_120.zip`) | 1.729 GB |
| **Total with G-NAF** | **~5.44 GB: over by ~0.73 GB** |

**Rule (the owner 2026-11-29):** if the source files are collectively too large, none go on the disc; the README lists
every source (OSM PBF, ABS zips, each MRWA layer, G-NAF) by URL, download date and sha256. [`stage_zsource.sh`](/scripts/stage_zsource.sh) does
this automatically with `MAP_ISO=<image without ZSOURCE>` (room = DVD-R cap - image - 64 MB) or `FIT_BYTES=`. The
README always carries that list, copied or not. MRWA URLs and dates come from MANIFEST.tsv; other dates are the
file's download time on the build machine.

Earlier note: G-NAF does not fit next to a national map. Previously recommended: README lists its exact file name, URL and sha256 (anyone can
re-download the same release); optionally include our derived house-number table `gnaf_hn.tsv.gz` (10 MB).
The WA-only extras (`western-australia-261124.osm.pbf` 117 MB, WA ABS zips) are not needed once the build is
national with new IDs.

## Licences (redistribution with attribution)

| Source | Licence | Condition we meet |
|---|---|---|
| OpenStreetMap | ODbL 1.0 | Attribution (credits BMP + README). The map is a derived database: §4.6 lets us offer the method/alteration file instead of the database; the PBF + scripts on the same disc do exactly that ([OSM alteration-files guideline](https://wiki.openstreetmap.org/wiki/Open_Data_License/Alteration_Files_-_Guideline)) |
| G-NAF (Geoscape, via data.gov.au) | Open G-NAF EULA (CC BY 4.0 based, plus a use restriction on mail-out address use) | Attribution; restriction passes on to users, so quote it in README ([EULA](https://data.gov.au/data/dataset/geocoded-national-address-file-g-naf/resource/09f74802-08b1-4214-a6ea-3591b2753d30), [use restriction](https://data.gov.au/data/dataset/19432f89-dc3a-4ef3-b943-5326ef1dbecc/resource/9a8f6baa-f790-49a0-84b1-3cb39a6a1b88/download/fact-sheet-open-g-naf-use-restriction.pdf)) |
| ABS Census 2021 | CC BY 4.0 | Attribution |
| Main Roads WA | CC BY 4.0 (`license_id cc-by` in opendata/mrwa/MANIFEST.tsv) | Attribution |

## Data rule

ZSOURCE holds only open data and our own code. `KIWITOOL.ZIP` leaves out `src/index/genre_menu.csv` (text extracted from
Denso's genre menu). Git history was checked: only .py/.md/.sh/.ksy/.csv/.json/.txt/.sha256 files, largest blob
< 300 KB, no disc data.
The rest of the ISO still carries Denso's own files (LOADING.KWI firmware, voice, graphics, ALLDATA tail), so the
ISO itself stays on the owner's machines. For other owners of similar cars the shareable unit is ZSOURCE alone (a "kit"):
they rebuild against their own factory disc.

## Tooling

- [`iso_build.py`](/src/disc/iso_build.py) (kiwi-tools): `--put` now creates missing directories, appended last in their parent
  (`mkdirs()`), timestamps from a sibling. Without new paths the output is unchanged (factory byte-exact proof still holds).
- `scripts/stage_zsource.sh OUTDIR VERSION`: builds KIWITOOL.ZIP from every git branch plus `$KIWI_WORK/docs/*.md`,
  rejoins files we split for transfer (`.part_aa`...), writes [README.md](/README.md) with sizes, sha256, licences and attribution,
  and writes `OUTDIR/puts.txt` for `iso_build.py build ... $(cat puts.txt)`.
- Not committed yet (device git leaves lock files without delete permission): [`iso_build.py`](/src/disc/iso_build.py) (mkdirs) and
  [`selfdesc/`](/scripts/stage_zsource.sh) in kiwi-tools, plus `$KIWI_WORK/docs/`.
