# WA disc R26_V00: OSM map + restored Denso tables (2026-11-27)

Second car candidate, after the first burn drew no maps ([ISO_COMPARE.md](/docs/history/ISO_COMPARE.md)). Not burned yet: the owner compares it in KFE first.

**Image:** `build/iso/WA_R26_V00_denso.iso` · 1,087,504,384 B · 531,008 sectors (DVD+R SL spare 1,764,096)
· sha256 `970c23b4132c3c1744c68d650da0c682176cede965d86e75e4c7edda3deacaa2` · [`iso_audit.py`](/src/disc/iso_audit.py) CLEAN · [`preburn_check.py`](/src/disc/preburn_check.py) ALL PASS (16 checks; the first burn fails 5 of them).

## What changed from the first burn (WA_final_candidate.iso)
1. **ALLDATA keeps the Denso tail.** `kiwi_compact.py build/display/ALLDATA_full.KWI build/denso/ALLDATA_WA_denso.KWI --data-version 26/11/27/02`
   (no `--drop-tail`). Records 4, 6, 7, 21, 27 (KFE: Parameters, Graphic, Voice, Management 21, Ext Picture) are back:
   549,973,152 bytes copied byte for byte from the factory 2900 ALLDATA (sha256 8727ed45…), moved by one uniform shift,
   same offset mod 2048, same spacing between records as the factory. Parcels, PMIs and the parcel management frame are
   byte-identical to ALLDATA_WA.KWI (that build reproduces from ALLDATA_full.KWI with `--drop-tail`, sha 36dca995).
   Walk check: 595,128 parcel slots over L0-L6, all end before rec 4 (99,920,544); every record lies inside the file.
2. **New identity, same formats** (a factory release changes all four together):

| Field | First burn | Now | Why |
|---|---|---|---|
| VERSION.TXT | `COMMENT=ver.R24_V13;` | `COMMENT=ver.R26_V00;` | Same 20-byte format, no newline. R26 is above every real (R24) and forged (R25) release, so it can't be mistaken for one; V00 = no NZ data. |
| ISO/Joliet/UDF volume id (7 fields) | `464210-2900` | `464210-9926` | Factory releases change it (2410 -> 2900). Same NNNNNN-NNNN shape; 99xx stays far from real part numbers. |
| ALLDATA data version | `26/11/27/01` | `26/11/27/02` | Build date + serial. |
| ALLDATA media version | `V 17.10.10` | `V 17.10.10` (kept) | The firmware's conformability check reads it; keep a value it accepted. |
| INDEXDAT build stamp (bytes 12-19, BCD) | `2017-03-31 15:28:00` | `2026-11-27 15:45:00` | Release stamp, UTC like the factory one. |
| LOADING.KWI | factory | factory (unchanged) | Never touch the loader. |

3. Everything else as the first burn: REGION_WA_OSM.KWI, idx_build/wa_set/wa_full (Denso genre menu kept), build/coverage BMPs.
   All inputs re-hashed against the burned image: unchanged.

## Rebuild
```
python3 kiwi-tools/src/display/kiwi_compact.py build/display/ALLDATA_full.KWI build/denso/ALLDATA_WA_denso.KWI --data-version 26/11/27/02
python3 kiwi-tools/src/disc/iso_build.py layout "464210-2900 Aus 24 NZ 13.iso" -o build/denso/layout_ref.json
python3 kiwi-tools/src/disc/set_identity.py layout build/denso/layout_ref.json build/denso/layout_R26.json --volume-id 464210-9926
python3 kiwi-tools/src/disc/set_identity.py indexdat idx_build/wa_set/wa_full/INDEXDAT.KWI build/denso/INDEXDAT.KWI --stamp 2026-11-27T15:45:00
T=kiwi-tools LAYOUT=build/denso/layout_R26.json ALLDATA=build/denso/ALLDATA_WA_denso.KWI \
  REGION=build/routing/REGION_WA_OSM.KWI IDX_DIR=idx_build/wa_set/wa_full/IDX INDEXDAT=build/denso/INDEXDAT.KWI \
  COVERAGE_DIR=build/coverage VERSION_TEXT='COMMENT=ver.R26_V00;' OUT=build/iso/WA_R26_V00_denso.iso \
  bash kiwi-tools/scripts/build_wa_iso.sh
python3 kiwi-tools/src/disc/iso_audit.py build/iso/WA_R26_V00_denso.iso "464210-2900 Aus 24 NZ 13.iso"
```
[`iso_audit.py`](/src/disc/iso_audit.py) now exempts the Denso tail only when it matches the factory span's sha256 and sits at or after the
candidate's own rec 4; any factory block elsewhere still fails the audit.

## Open questions
- Recs 4, 6, 7, 27 are identical on the 2014, 2017 and V25 discs. Only rec 21 (a 2-bit cell mask, 912 bytes differ 2014 -> 2017) varies; ours is the 2017 one. Decoded in [ISO_COMPARE.md](/docs/history/ISO_COMPARE.md) §6: a per-column availability grid over the coverage box, not map geometry, so it stays as is.
- If KFE or the car dislikes the new volume id, rebuild with `build/denso/layout_ref.json` (keeps 464210-2900) and change nothing else.

## KFE check and follow-ups
- 2026-11-27 23:58 Perth: the owner's KFE check of WA_R26_V00_denso.iso (sha256 970c23b4…) found nothing concerning. It is the burn candidate.
- Follow-up after a successful car test: tighten the coverage to WA (Data Volume coverage box, table 21 grid,
  COVERAGE.BIN/TXT) instead of the factory AU/NZ box. Left at factory values on purpose for this attempt.

## Burning on DVD-R / DVD-RW (no DVD+R left, 2026-11-28)
- Fits either: the image is 531,008 sectors; DVD-R SL holds 2,298,496 (DVD+R 2,295,104).
- [`burn_dvd.sh`](/scripts/burn_dvd.sh) now reads the media type from `dvd+rw-mediainfo`:
  - DVD-R (11h): no book type step (DVD-R has none; drives already report DVD-ROM), burns Disc-At-Once
    (`growisofs -dvd-compat -use-the-force-luke=dao`), one session, closed, same VERIFY read-back.
  - DVD-RW (14h, sequential): same as DVD-R plus a warning. DVD-RW reflects less light and older car drives
    may misread it, so use DVD-R. A used or restricted-overwrite (13h) DVD-RW stops with:
    `dvd+rw-format -blank=full /dev/sr0` (then run the script again).
  - Speed: the slowest speed the media offers (1x requested; DVD-R usually offers 2x or 4x).
- Steps on Ubuntu are unchanged: `sha256sum WA_R26_V00_denso.iso` (970c23b4…caa2), dry run
  `bash burn_dvd.sh WA_R26_V00_denso.iso` (check the `media:` line says 11h), then
  `DEV=/dev/sr0 bash burn_dvd.sh WA_R26_V00_denso.iso --go` and look for `VERIFY OK`.
- Copy the updated [`burn_dvd.sh`](/scripts/burn_dvd.sh) to Ubuntu (the earlier copy assumes DVD+R).

## Burning on macOS to DVD-R (2026-11-28, the owner has 10 DVD-R SL)
[`burn_dvdr_mac.sh`](/scripts/burn_dvdr_mac.sh) uses the built-in `hdiutil burn` (no Homebrew needed). DVD-R has no
book-type step. From the work folder ($KIWI_WORK), with a blank DVD-R in the LG BP50NB40:
```
export EXPECT_SHA=970c23b4132c3c1744c68d650da0c682176cede965d86e75e4c7edda3deacaa2
bash kiwi-tools/scripts/burn_dvdr_mac.sh build/iso/WA_R26_V00_denso.iso          # checks only
bash kiwi-tools/scripts/burn_dvdr_mac.sh build/iso/WA_R26_V00_denso.iso --test   # simulated, disc stays blank
bash kiwi-tools/scripts/burn_dvdr_mac.sh build/iso/WA_R26_V00_denso.iso --go     # burn + verify
```
`--go` runs `hdiutil burn -speed 1 -forceclose -noeject` (one closed session; the drive picks its slowest
speed at or above 1x; hdiutil verifies), then reads the disc back with `sudo dd` from the raw device and
requires `VERIFY OK` (sha256 equal to the image). Tested with stubbed drutil/hdiutil only, not a real drive.
Refuses DVD+R (use [burn_dvd.sh](/scripts/burn_dvd.sh)), DVD-RW and non-blank discs.
The 2410 control image (2,294,816 sectors) also fits DVD-R SL (2,298,496).

## Next discs: `build_disc.sh N` (2026-11-28)
From the work folder ($KIWI_WORK): `bash kiwi-tools/scripts/build_wa_disc.sh 2`. It applies the DISC_LOG version rule (Disc N =
`R26_V{N-1}`, data version `yy/mm/dd/{N-1}` with today's date, fresh INDEXDAT stamp), regenerates the identity layout
(volume id 464210-9926), builds `build/iso/WA_R26_Vnn_discN.iso` (refuses to overwrite), records input hashes in
`build/discN/inputs.sha256`, then runs [`iso_audit.py`](/src/disc/iso_audit.py) and `preburn_check.py --disc N`. Inputs default to Disc 1's;
override with `ALLDATA_SRC` (uncompacted display ALLDATA), `REGION`, `IDX_DIR`, `INDEXDAT_SRC`, `COVERAGE_DIR`.
Pipeline test with Disc 1 inputs (moved to `build/disc2_pipeline_test/`, not a disc): audit CLEAN, all identity and
disc-log checks pass; only the three Disc 1 data checks fail (L0 street address info, A= refs, routable class 7), as
expected until the display thread's new ALLDATA is passed as `ALLDATA_SRC`.
