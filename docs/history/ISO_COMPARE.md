# Car disc comparison and a conservative path to an accepted disc

Written 2026-11-27. Analysis only, nothing burned.
Tools in [`src/analysis/`](/src/analysis) (read an [`iso_profile.py`](/src/disc/iso_profile.py) JSON plus the image; all data stays on the build machine).

Discs compared:

| Key | Image | Volume id | Sectors | VERSION.TXT | ALLDATA data version / media version |
|---|---|---|---|---|---|
| old | `464210-2410 Aus 21 NZ 10.iso` (WhereIs, came with the car) | `464210-2410` | **2,294,816 (single layer, fits DVD+R)** | `COMMENT=ver.R21_V10;` | `DATA VERSION 14/05/19/01` / `V 14.10.10` |
| new | `464210-2900 Aus 24 NZ 13.iso` (latest official) | `464210-2900` | 2,509,152 (dual layer, does NOT fit) | `COMMENT=ver.R24_V13;` | `DATA VERSION 17/03/31/01` / `V 17.10.10` |
| v25 | `V25 Modified.iso` (public download) | `725894-3824` | 2,410,182 (does NOT fit) | `COMMENT=ver.R25_V14;` | `DATA VERSION 15/03/13/01` / `V 15.10.10` |
| ours | `build/iso/WA_final_candidate.iso` (the burned one) | `464210-2900` | 262,464 (537 MB) | `COMMENT=ver.R24_V13;` | `DATA VERSION 26/11/27/01` / `V 17.10.10` |
| US | not downloaded yet | | | | |

## 1. What changes between two official releases (old -> new)

Same 134 files and 16 directories in both. Nothing added or removed. Same premaster (SmartStor),
same UDF 1.02 bridge layout, same file order.

**Identical (51 files, byte for byte):** `LOADING.KWI` (the loader/firmware module, dated 2014-07-15 on both),
`METADATA.KWI`, `SPEC.KWI`, `DICVCE56.KWI` (voice dictionary), all graphics files
(`PCT2MNG/PCT2DAT/PCT256D/KPCT2DT/KPCT256/KGRA256/GRA256D/VAR256D`), `VIRTUAL0/1.DAT`,
`COVERAGE.TXT`, `COVERAGE.BIN`, all 28 coverage BMPs, and in `/IDX` the genre table `ARGSR001.IDX`
and the six zone files `ZONESEL.IDX` and `ZN*SRC.IDX`.

**Changed (83 files):**
- `ALLDATA.KWI` 1,072,904,992 -> 1,122,191,168 B.
- `REGION.KWI` 1,154,970,944 -> 1,373,181,728 B (header field at byte 4 = region management record count, 26,296 -> 26,979).
- `INDEXDAT.KWI` same size (4,748 B). Only ~95 bytes differ: a BCD build stamp at bytes 14-19 (`14 05 14 21 31 05` -> `17 03 31 15 28 00`) and the per-file sizes of the IDX files.
- `VERSION.TXT` same size (20 B), only the two numbers change.
- 79 `/IDX` data files (ARCSR, FWY*, ITS*, POI*, SAD*, FMCDT). All change size.
- ISO/UDF identity: volume id (`464210-2410` -> `464210-2900`, used in ISO PVD, Joliet SVD, UDF PVD, LVD and FSD), premaster date, sizes and positions.

### Inside ALLDATA (Data Volume + Management Header Table)
Data Volume: same system id `AFAU:2.3D,AGAU:2.3D`, author `denso`, format `KIWI01-06-00`, title, coverage box, sector sizes.
Only the data version, the media version and two parcel counts in the level table change.

Management Header Table, same record numbers on old, new and v25:

| Rec | Where | Size (BS) | old vs new content | Likely role (KFE name, by order) |
|---|---|---|---|---|
| 30 | sector 2 | 3 | identical | language table |
| 1 | sector 3 | 773 | changes | parcel management |
| 2 | `REGION.KWI` | 5 | changes | route planning |
| 3 | `INDEXDAT.KWI` | 4 | changes | index |
| 4 | after parcels | 2 | **identical** (11,296 B) | Parameters Data |
| 6 | after rec 4 | 2 | **identical** (shifted 1,056 B) | Graphic Data |
| 7 | after rec 6 | 11,443 | **identical, all 549,210,112 bytes** (shifted 992 B) | Voice Data |
| 21 | near end | 2 | 912 of 63,744 bytes change (2-bit cell mask; V25 = 2014) | Management 21 |
| 26 | `DICVCE56.KWI` | 2 | identical file | voice dictionary |
| 27 | end | 247 | **identical** (4,704 B) | Ext Picture Data |
| 31 | `PCT2MNG.KWI` | 1 | identical file | pictures |

The 549 MB rec 7 block is byte-identical on the 2014 disc, the 2017 disc and the v25 disc. It is static
Denso system content (not map content that TomTom updates each year). Measured from each record's exact start
(sector + 32-byte unit), recs 4, 6, 7 and 27 are identical on all three discs. **Only rec 21 changes**: a 63,744-byte
table that opens with the coverage box and a 0x40 x 0x40 grid header, then 2-bit-per-cell masks; 2014 -> 2017 turns
some `5555` cells into `ffff`. Probably a per-area detail/coverage mask, so it is the one tail table that should be
generated from our own parcels. (Correction 2026-11-27: earlier spans here started at the sector, not the record.)

### What the version label comes from
Factory release bumps change four identity places together: `VERSION.TXT`, the ISO/UDF volume id, ALLDATA
data version + media version, and the INDEXDAT build stamp. The only one in the `R24_V13` format the unit
shows is `VERSION.TXT`, and it is the one the v25 forger changed. **Best inference: the label is read from
VERSION.TXT.** Not proven; option 2 below proves it.

## 2. Extra evidence: the v25 disc
- Its map data is a real **2015** release (ALLDATA `DATA VERSION 15/03/13/01`, `V 15.10.10`), relabelled
  `R25_V14` in VERSION.TXT, with an invented volume id `725894-3824` and blank application id.
- It carries a **different LOADING.KWI** (372 MB vs 340 MB, header version byte 0x0e -> 0x11) and extra
  FORD and SUBARU coverage BMPs, so it was probably assembled from another brand's Denso disc.
  **Do not burn it**: a different loader may reflash the unit.
- If it really works in cars, the unit does not whitelist volume ids. Unverified.

## 3. Our burned disc against the official ones
1. **ALLDATA had no recs 4, 6, 7, 21, 27** (`kiwi_compact --drop-tail`). That removed Parameters, Graphic
   (palettes, symbols), Voice, Management 21 and Ext Picture data, the same five the owner saw missing in KFE.
   A unit that cannot find its colour tables and symbols plausibly draws nothing and stalls retrying.
   **This is the strongest explanation for "no maps + laggy", and it is our bug, not a rejection.**
2. **Same identity as the 2017 disc, different content.** VERSION.TXT, volume id and media version all said
   `R24_V13` / `464210-2900`. So the label "staying" was expected. But if the unit keeps state keyed on
   that identity (the flush needed an earlier disc), it trusted cached R24_V13 state that did not match.
3. Only 66 files: IDX kept only the `*001` files and the zone files, with a relinked INDEXDAT.
4. 537 MB used only the inner ~11% of the disc. The burn and media were never tested near the outer edge.

## 4. Ranked proposal

| Rank | Disc | Changes vs a factory disc | Hypotheses it tests | What the owner sees |
|---|---|---|---|---|
| **1** | **Byte-exact copy of the 2410 image** | none | Media (MCC 002 DVD+R, booktype DVD-ROM, 4x) reads over the full disc. Our burn pipeline is sound. The unit accepts a burned disc's full map. | Same as the pressed 2410 disc: R21_V10 label, maps draw, routing and voice work. Any fault here is media or burn, so stop map work until it is fixed. |
| **2** | **2410 image, in-place same-size edits** (option b) | `VERSION.TXT` -> `COMMENT=ver.R26_V00;` (20 B, in place), plus one same-length street rename in one L0 parcel near home. No pointer, size or ISO structure changes. | The label comes from VERSION.TXT. The unit does no checksum on map data. Edited parcels are drawn. | Label shows R26_V00, the renamed street shows, everything else as 2410. Maps gone means a hidden integrity check. |
| 3 | 2410 base, our parcels only (option a) | Our WA parcels in ALLDATA, all factory mgmt records and tail recs kept, legacy REGION, IDX, extents and coverage. New VERSION.TXT. | Our parcel encoding is accepted by the firmware with everything else factory. | OSM map drawn for WA, factory elsewhere. Routing may be odd because our link ids do not match legacy REGION. Only ~0.6 MB slack on the 2410 image, so ALLDATA must not grow (or drop the 0.9 MB VIRTUAL padding). |
| 4 | Our full build, fixed | Our ALLDATA with recs 6 and 7 restored byte for byte (Denso static data), recs 4/21/27 regenerated or vetted, full new identity. | The whole OSM pipeline. | The goal disc. |

Recommendation: **do 1, then 2, then 4**. Rank 3 is optional. If only one blank is available, burn rank 2
(it differs from rank 1 by ~30 bytes): success proves media and edits together. A failure would be ambiguous,
but the pressed 2410 disc then flushes the unit.

Option (c) as the owner asked it (an unchanged official disc) is only possible with the **2410** image. The 2900
image needs a dual-layer disc.

## 5. Identity fields to use
- **Rank 1:** change nothing.
- **Rank 2:** only `VERSION.TXT` = `COMMENT=ver.R26_V00;` (exactly 20 bytes, no newline, same as factory). Volume id stays `464210-2410`, so we change one variable.
- **Our builds (3, 4):** a new label each burn so the unit never confuses it with a cached release:
  - `VERSION.TXT`: `COMMENT=ver.R26_V00;`, then `R26_V01`, ...
  - ALLDATA data version `DATA VERSION yy/mm/dd/01` (build date).
  - Media version: keep the base disc's (`V 14.10.10` on a 2410 base, `V 17.10.10` otherwise). The firmware checks this format, and both are values it already accepted.
  - INDEXDAT BCD stamp at bytes 14-19 = build date and time.
  - Volume id: keep the base disc's for rank 3. For rank 4, keep `464210-2900` until rank 2 shows the label source; then consider a fresh `464210-NNNN`.
- Keep `LOADING.KWI` byte-identical to the factory one, always.

## 6. Table 21 decoded (as far as it goes), 2026-11-27
Spec v1.22 §5.2: records 17-32 are "extended part 1" (common to the manufacturer group), all RESERVED in v1.22,
so record 21 is not described there (the disc's format is KIWI01-06-00, later than our spec).

Layout (63,744 B, big-endian):
- Header 44 B = 22 words: `0x0016` (header words) · coverage box, 4 × u32, same as the Data Volume coverage
  (`95f90000 278d0000 0f870000 be670000`) · `6, 64, 64, 2, 16, 16` · `22, 576, 598, 31264, 1540, 512, 0`.
  576 = index size in words, 598 = data start in words (22 + 576), 31264 = data size in words.
- Index: 64 row records × 18 B: u16 data offset in words (`ffff` = empty row), u16 0, 80-bit presence bitmap,
  4 B zero. Rows 2-29 hold 68 entries (bitmap positions 6-73), row 30 holds 50, all other rows are empty.
- Data: 1,954 entries × 32 B (row offsets step 0x440 words = 68 × 32 B), then 20 zero bytes.
- Content: 1,873 entries are all `ff`. The first two and last two entries of every row and the alternate entries
  of row 30 hold the fill pattern `ffff5555…` or `55…`. The 2014 -> 2017 change (all 912 bytes) turns the first two
  entries of every row from `5555ffff…` into all `ff`.

Reading: a rectangular availability grid over the coverage box whose values change per column, never per row.
It does not follow roads or coastline, so it carries no TomTom geometry and there is nothing in our OSM data to
derive it from: our Data Volume coverage box, level table and parcel grid are the factory's, which is what this
grid describes. **Decision: keep the 2017 table as shipped in WA_R26_V00_denso.iso; no regeneration, no rebuild.**
If the car shows a problem only at the edges of the map, this is the table to revisit (the 2014 fill pattern is
the alternative to try).
