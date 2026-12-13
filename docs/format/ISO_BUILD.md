# Building the disc image from scratch ([iso_build.py](/src/disc/iso_build.py))

**Status (2026-11-27): proven.** `iso_build.py build` with no replacements regenerates the
factory image `464210-2900 Aus 24 NZ 13.iso` **byte-for-byte** (2,509,152 sectors, `verify` →
IDENTICAL). Nothing is copied from the factory image's metadata: every descriptor, directory,
path table and allocation is generated. The factory image only supplies (a) the payload of
files we do not replace and (b) the identity values recorded in `layout_ref.json`.

```
python3 iso_profile.py REF.iso out.json         # dump every field (diagnostics)
python3 iso_build.py layout REF.iso -o build/iso/layout_ref.json
python3 iso_build.py build build/iso/layout_ref.json OUT.iso \
    --put /ALLDATA.KWI=... --put /REGION.KWI=... [--put-dir /IDX=dir --prune] [--version-text ...]
python3 iso_build.py verify A.iso B.iso
./build_wa_iso.sh                                # WA disc from current build outputs
./burn_dvd.sh OUT.iso [--go]                     # see BURN.md
```
`layout_ref.json` and all images stay in `$KIWI_WORK/build/iso/` (never in git, never off your machine).

## The reference disc, field by field
Filesystem: **UDF 1.02 bridge** = ISO 9660 (level 1, 8.3 names) + Joliet + UDF 1.02 (NSR02),
one partition, read-only. Premastered by **SmartStor** ("Smart Storage, Inc."), 2017-09-19.
Pressed DVD-9 (dual layer, 5.14 GB); ours is single layer, so the layer break does not exist.

| Structure | LBA | Values (all reproduced) |
|---|---|---|
| System area | 0-15 | all zero (not bootable) |
| ISO PVD | 16 | system id: 32×00 · **volume id `464210-2900`** zero-padded (not space) · volume set, publisher, copyright/abstract/biblio: all 00 · **preparer `Prepared by SmartStor Premastering System.`** · **application `Session Offset : 0 VTC Sector Offset: 0`** · set 1/seq 1 · block 2048 · created `2017091911312600` + byte `0x30` (ASCII '0', a premaster quirk where the tz byte should be) · modified/expires/effective `0000000000000000`+`0x30` · fs version 1 · app use all 00 |
| Joliet SVD | 17 | escape `%/@` (UCS-2 level 1) · same fields in UCS-2BE, zero padded |
| VD terminator | 18 | |
| UDF VRS | 19-21 | BEA01, NSR02, TEA01 |
| Main VDS | 32-37 | PVD(vdsn0) · LVD(1) · PD(3) · IUVD(3) · USD(4) · TD (the vdsn gaps are the master's) |
| Reserve VDS | 48-53 | identical copy |
| LVID + TD | 64-65 | closed (type 1) · next unique id 2147483646 · free 0 · size = partition length · 134 files / 16 dirs · min/max UDF rev 0x0102 |
| AVDP | 256 | main (32768 B @32), reserve (32768 B @48) |
| Partition | 257 … N-2 | starts 257, length N-258, access 1 (read-only), contents `+NSR02` |
| FSD + TD | 257-258 (lb 0-1) | ilevel 3 · FS id = LV id = UDF volume id = `464210-2900` · root ICB lb 2 · domain `*OSTA UDF Compliant` 0x0201 |
| File Entries | lb 2.. | one per file/dir, **DFS pre-order in UDF directory order** · ICB strategy 4, flags 0x230 (short_ad, non-relocatable, archive, contiguous) · uid/gid 0xFFFFFFFF · perm 0x14A5 (r-x all) · links 1 · checkpoint 1 · impl `*Smart Storage, Inc.` · unique ids: root 0, then **BFS order from 16** |
| UDF directories | lb 160.. (LBA 417) | BFS order; FIDs may cross block boundaries; FID tag location = block where it starts |
| ISO/Joliet metadata | 961-1000 | L path, M path (ISO), L, M (Joliet), ISO dirs, Joliet dirs (path-table order), packed to end right before the data |
| File data | 1001.. | **one contiguous extent per file, in UDF DFS order**, shared by ISO, Joliet and UDF. Files > 1 GiB get several UDF short_ads of max 0x3FFFF800 B; ISO uses one extent |
| Tail | | data end, then 148 zero sectors, then the **last 16 sectors (one ECC block) all AVDPs**; image size a multiple of 16 sectors |

Other identity values: UDF PVD impl `*Smart Storage, Inc.`, volume set id empty (all zero),
charset `OSTA Compressed Unicode`; IUVD `*UDF LV Info` 0x0201, LVInfo1/2 `Smart Storage, Inc.`,
LVInfo3 `www.smartstorage.com`.

UDF directory order (= data order) is **not alphabetical**: LOADING, ALLDATA, REGION, DICVCE56,
METADATA, SPEC, VERSION.TXT, COVERAGE.TXT, COVERAGE.BIN, COVERAGE/ (sub-dirs before its own
BMPs), PCT2MNG, PCT2DAT, PCT256D, KPCT2DT, KPCT256, KGRA256, GRA256D, VAR256D, INDEXDAT,
VIRTUAL0, VIRTUAL1, IDX/ (alphabetical). ISO and Joliet directories are sorted as the standards
require. Long dir names become `TOYOTA~1`/`TOYOTA~2` in ISO.

Timestamps: ISO records carry the source time with tz byte 0; UDF carries the same instant +9 h
with type/tz word 0x1D64 (the master was set to JST). Directory times differ per directory.
All are stored per node in the layout and reproduced.

### Premaster quirks kept on purpose
- USD sector: bytes after the 24-byte descriptor hold leftover IUVD bytes (not zero). Kept verbatim.
- FSD copyright/abstract ids are "empty" dstrings written as `08 00… 01`, not all zero. Kept.
- Volume IDs zero-padded instead of space-padded; ASCII '0' in the PVD date tz byte. Kept.

## Rules for a changed file set (judgement calls, noted)
- Replaced files (`--put`) keep the reference file's position in the order and its timestamps,
  so a rebuilt disc differs from the factory one only in sizes and positions. New files go at
  the end of their directory with a sibling's timestamps.
- Volume identity (volume id `464210-2900`, dates, implementation ids) stays the reference's:
  the firmware may check the label, and nothing is gained by changing it. `VERSION.TXT` is the
  user-visible way to tell discs apart (`--version-text`).
- Region starts: FEs at lb 2, UDF dirs at lb 160 and data at LBA 1001 while they fit (they do
  for the same file count). If not: dirs at the next multiple of 32 after the FEs, data right
  after the metadata.
- Tail: 148 zero sectors after the data, then a 16-sector AVDP block, rounded up to 16 sectors.
  This is one observation; the 148 is copied, not derived.
- Size limit enforced at build: DVD+R SL 2,295,104 sectors (4,700,372,992 B).

## Current WA build (structural test)
[`build_wa_iso.sh`](/scripts/build_wa_iso.sh) → `build/iso/WA_261127.iso`: **1,851,792 sectors = 3.79 GB, fits DVD+R SL
with 443,312 sectors (~908 MB) spare.** Contents: ALLDATA = `build/display/ALLDATA_levels.KWI`,
REGION = `build/routing/REGION_WA.KWI`, everything else (incl. /IDX 1.5 GB) from the reference.
It is **not TomTom-clean yet**: ALLDATA_levels still carries the original parcels and /IDX is the
factory one. Re-run with `IDX_DIR=… INDEXDAT=…` and the clean ALLDATA when those threads land.

## Factory-content audit ([iso_audit.py](/src/disc/iso_audit.py))
`python3 iso_audit.py CANDIDATE.iso "464210-2900 Aus 24 NZ 13.iso"` must print `RESULT: CLEAN`
before the one final burn. Files identical to the factory are allowed only for firmware, voice,
pictographs, COVERAGE bitmaps and manifests; map files (ALLDATA, REGION, INDEXDAT, IDX) must
share no 2 KB-aligned block with the factory map files. Baseline 2026-11-27 (REGION_WA_OSM +
wa_full IDX + ALLDATA_levels): REGION and IDX clean (IDX/ARGSR001.IDX, Denso's 44-genre POI menu, is kept
unchanged by choice and allowlisted); ALLDATA 547,664/554,655 blocks factory (cp + append build).

## COVERAGE splash bitmaps ([gen_coverage_wa.py](/src/disc/gen_coverage_wa.py))
`python3 gen_coverage_wa.py "464210-2900 Aus 24 NZ 13.iso" build/display/lv3456.json.gz build/display/wa_boxes_L1-6.json build/coverage --tag "OSM WA 261127"`
then `COVERAGE_DIR=build/coverage build_wa_iso.sh`. All 28 BMPs are redrawn from our level-3 OSM
display content (WA land, water, roads class 3/5): AUC* = all of WA, NZC* = Perth-Peel inset.
Each keeps the factory file's header, palette, size and trailing bytes exactly (only pixels change),
picks colours the factory image itself uses (day/night from `_D`/`_N` or brightness), and is
watermarked with its full path, page, day/night, size and depth so the car shows which file it loaded.
Deterministic: stdlib + numpy, embedded 5x7 font, no clock.
The build pipelines draw them without the watermark and with `--credits --version R26_Vnn --date YYYY-MM-DD`: page 2
(NZC*) is then the data credits and the map's version and build date instead of the inset, below the top fifth that
the unit covers with its "Detailed map coverage" label (first car-tested on Disc 3). The national generator
([gen_coverage_au.py](/pipelines/au/tools/gen_coverage_au.py)) also takes `--mrwa` to credit Main Roads WA when its data
was merged. The version and date come from the build's stamps ([disc_stamps.py](/src/disc/disc_stamps.py)).
