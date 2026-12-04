- .
Directory
Root of the DVD

- ./LOADING.KWI
KIWI 1.22-compatible
Contains Programs
Must not be modified

- ./ALLDATA.KWI
KIWI 1.22-compatible
Contains main map data, visuals
Will be reconstructed
Pointer-based structure makes any patching that changes layout or affects sorting infeasible

- ./REGION.KWI
KIWI 1.22-compatible
Contains routing
Referenced by ALLDATA.KWI
Will be reconstructed
Yet to be examined

- ./DICVCE56.KWI
KIWI 1.22-compatible
Contains voice data
Referenced by ALLDATA.KWI
Not an initial priority

- ./METADATA.KWI
KIWI 1.22-compatible
Contains version information

- ./SPEC.KWI
KIWI 1.22-compatible
Contains format information
Must not be modified

- ./VERSION.TXT
ASCII text, with no line terminators
User-visible version of the disc
Must be modified so we know which is which

- ./COVERAGE.TXT
ASCII text, with CRLF line terminators
Contains a list of relative paths to bitmaps
Used by the Map Info function on the car display
This example display 2 pages on the screen (2 lines/bitmaps)

- ./COVERAGE.BIN
Unknown
Encoded list of relative paths to bitmaps
Presumed to be a mapping table for different systems to find the best bitmap

- ./COVERAGE
Directory
Contains a collection of bitmaps in various formats
Should we want to brand our maps this is how we would do it, by making the same series of bitmaps

    - ./COVERAGE/LEXUS/L_D/AUC.BMP: PC bitmap, Windows 3.x format, 700 x 400 x 8, image size 280002, resolution 2834 x 2834 px/m, cbSize 281080, bits offset 1078
    - ./COVERAGE/LEXUS/L_D/NZC.BMP: PC bitmap, Windows 3.x format, 700 x 400 x 8, image size 280002, resolution 2834 x 2834 px/m, cbSize 281080, bits offset 1078
    - ./COVERAGE/LEXUS/L_N/AUC.BMP: PC bitmap, Windows 3.x format, 700 x 400 x 8, image size 280002, resolution 2834 x 2834 px/m, cbSize 281080, bits offset 1078
    - ./COVERAGE/LEXUS/L_N/NZC.BMP: PC bitmap, Windows 3.x format, 700 x 400 x 8, image size 280002, resolution 2834 x 2834 px/m, cbSize 281080, bits offset 1078
    - ./COVERAGE/TOYOTA_EGA/DO_RO_D/AUC.BMP: PC bitmap, Windows 3.x format, 350 x 200 x 8, image size 70402, resolution 2834 x 2834 px/m, cbSize 71480, bits offset 1078
    - ./COVERAGE/TOYOTA_EGA/DO_RO_D/NZC.BMP: PC bitmap, Windows 3.x format, 350 x 200 x 8, image size 70402, resolution 2834 x 2834 px/m, cbSize 71480, bits offset 1078
    - ./COVERAGE/TOYOTA_EGA/DO_RO_N/AUC.BMP: PC bitmap, Windows 3.x format, 350 x 200 x 8, image size 70402, resolution 2834 x 2834 px/m, cbSize 71480, bits offset 1078
    - ./COVERAGE/TOYOTA_EGA/DO_RO_N/NZC.BMP: PC bitmap, Windows 3.x format, 350 x 200 x 8, image size 70402, resolution 2834 x 2834 px/m, cbSize 71480, bits offset 1078
    - ./COVERAGE/TOYOTA_EGA/SB_TUR_D/AUC.BMP: PC bitmap, Windows 3.x format, 350 x 200 x 8, image size 70402, resolution 2834 x 2834 px/m, cbSize 71480, bits offset 1078
    - ./COVERAGE/TOYOTA_EGA/SB_TUR_D/NZC.BMP: PC bitmap, Windows 3.x format, 350 x 200 x 8, image size 70402, resolution 2834 x 2834 px/m, cbSize 71480, bits offset 1078
    - ./COVERAGE/TOYOTA_EGA/SB_TUR_N/AUC.BMP: PC bitmap, Windows 3.x format, 350 x 200 x 8, image size 70402, resolution 2834 x 2834 px/m, cbSize 71480, bits offset 1078
    - ./COVERAGE/TOYOTA_EGA/SB_TUR_N/NZC.BMP: PC bitmap, Windows 3.x format, 350 x 200 x 8, image size 70402, resolution 2834 x 2834 px/m, cbSize 71480, bits offset 1078
    - ./COVERAGE/TOYOTA_VGA/DO_RO_D/AUC.BMP: PC bitmap, Windows 3.x format, 700 x 400 x 8, image size 280002, resolution 2834 x 2834 px/m, cbSize 281080, bits offset 1078
    - ./COVERAGE/TOYOTA_VGA/DO_RO_D/NZC.BMP: PC bitmap, Windows 3.x format, 700 x 400 x 8, image size 280002, resolution 2834 x 2834 px/m, cbSize 281080, bits offset 1078
    - ./COVERAGE/TOYOTA_VGA/DO_RO_N/AUC.BMP: PC bitmap, Windows 3.x format, 700 x 400 x 8, image size 280002, resolution 2834 x 2834 px/m, cbSize 281080, bits offset 1078
    - ./COVERAGE/TOYOTA_VGA/DO_RO_N/NZC.BMP: PC bitmap, Windows 3.x format, 700 x 400 x 8, image size 280002, resolution 2834 x 2834 px/m, cbSize 281080, bits offset 1078
    - ./COVERAGE/TOYOTA_VGA/SB_TUR_D/AUC.BMP: PC bitmap, Windows 3.x format, 700 x 400 x 8, image size 280002, resolution 2834 x 2834 px/m, cbSize 281080, bits offset 1078
    - ./COVERAGE/TOYOTA_VGA/SB_TUR_D/NZC.BMP: PC bitmap, Windows 3.x format, 700 x 400 x 8, image size 280002, resolution 2834 x 2834 px/m, cbSize 281080, bits offset 1078
    - ./COVERAGE/TOYOTA_VGA/SB_TUR_N/AUC.BMP: PC bitmap, Windows 3.x format, 700 x 400 x 8, image size 280002, resolution 2834 x 2834 px/m, cbSize 281080, bits offset 1078
    - ./COVERAGE/TOYOTA_VGA/SB_TUR_N/NZC.BMP: PC bitmap, Windows 3.x format, 700 x 400 x 8, image size 280002, resolution 2834 x 2834 px/m, cbSize 281080, bits offset 1078
    - ./COVERAGE/AUC.BMP: PC bitmap, Windows 3.x format, 350 x 200 x 4, image size 35202, resolution 2834 x 2834 px/m, 11 important colors, cbSize 35300, bits offset 98
    - ./COVERAGE/AUC_ETG.BMP: PC bitmap, Windows 3.x format, 350 x 200 x 8, image size 70400, cbSize 71478, bits offset 1078
    - ./COVERAGE/AUC_ETO.BMP: PC bitmap, Windows 3.x format, 350 x 200 x 8, image size 70400, cbSize 71478, bits offset 1078
    - ./COVERAGE/AUC_VLB.BMP: PC bitmap, Windows 3.x format, 700 x 400 x 8, image size 280000, cbSize 281078, bits offset 1078
    - ./COVERAGE/AUC_VLD.BMP: PC bitmap, Windows 3.x format, 700 x 400 x 8, image size 280000, cbSize 281078, bits offset 1078
    - ./COVERAGE/AUC_VTG.BMP: PC bitmap, Windows 3.x format, 700 x 400 x 8, image size 280000, cbSize 281078, bits offset 1078
    - ./COVERAGE/AUC_VTO.BMP: PC bitmap, Windows 3.x format, 700 x 400 x 8, image size 280000, cbSize 281078, bits offset 1078
    - ./COVERAGE/NZC.BMP: PC bitmap, Windows 3.x format, 350 x 200 x 4, image size 35202, resolution 2834 x 2834 px/m, 11 important colors, cbSize 35300, bits offset 98

- ./PCT2MNG.KWI
KIWI 1.22-compatible
Pictograph
Referenced by ALLDATA.KWI

- ./PCT2DAT.KWI
KIWI 1.22-compatible
Unknown contents

- ./PCT256D.KWI
KIWI 1.22-compatible
Unknown contents

- ./KPCT2DT.KWI
KIWI 1.22-compatible
Unknown contents

- ./KPCT256.KWI
KIWI 1.22-compatible
Unknown contents

- ./KGRA256.KWI
KIWI 1.22-compatible
Unknown contents

- ./GRA256D.KWI
KIWI 1.22-compatible
Unknown contents

- ./VAR256D.KWI
KIWI 1.22-compatible
Unknown contents

- ./INDEXDAT.KWI
KIWI 1.22-compatible
Referenced from ALLDATA.KWI
Unknown contents

- ./VIRTUAL0.DAT
KIWI 1.22-compatible
Unknown contents

- ./VIRTUAL1.DAT
KIWI 1.22-compatible
Unknown contents

- ./IDX
Directory
Contains address indexes

./IDX/ARCSR001.IDX: data
./IDX/ARCSR002.IDX: data
./IDX/ARCSR003.IDX: data
./IDX/ARCSR004.IDX: data
./IDX/ARCSR005.IDX: data
./IDX/ARCSR006.IDX: data
./IDX/ARCSR007.IDX: data
./IDX/ARCSR008.IDX: data
./IDX/ARCSR009.IDX: data
./IDX/ARGSR001.IDX: data
./IDX/ARSSR001.IDX: data
./IDX/FMCDT001.IDX: DFM Song
./IDX/FWYDT001.IDX: data
./IDX/FWYDT003.IDX: data
./IDX/FWYDT004.IDX: data
./IDX/FWYDT005.IDX: data
./IDX/FWYDT006.IDX: data
./IDX/FWYDT008.IDX: data
./IDX/FWYDT009.IDX: data
./IDX/FWYSR001.IDX: data
./IDX/FWYSR003.IDX: data
./IDX/FWYSR004.IDX: data
./IDX/FWYSR005.IDX: data
./IDX/FWYSR006.IDX: data
./IDX/FWYSR008.IDX: data
./IDX/FWYSR009.IDX: data
./IDX/ITSDT001.IDX: data
./IDX/ITSDT002.IDX: data
./IDX/ITSDT003.IDX: data
./IDX/ITSDT004.IDX: data
./IDX/ITSDT005.IDX: data
./IDX/ITSDT006.IDX: data
./IDX/ITSDT007.IDX: data
./IDX/ITSDT008.IDX: data
./IDX/ITSDT009.IDX: data
./IDX/ITSSR001.IDX: data
./IDX/ITSSR002.IDX: data
./IDX/ITSSR003.IDX: data
./IDX/ITSSR004.IDX: data
./IDX/ITSSR005.IDX: data
./IDX/ITSSR006.IDX: data
./IDX/ITSSR007.IDX: data
./IDX/ITSSR008.IDX: data
./IDX/ITSSR009.IDX: data
./IDX/POIDT001.IDX: data
./IDX/POIDT002.IDX: data
./IDX/POIDT003.IDX: data
./IDX/POIDT004.IDX: data
./IDX/POIDT005.IDX: data
./IDX/POIDT006.IDX: data
./IDX/POIDT007.IDX: data
./IDX/POIDT008.IDX: data
./IDX/POIDT009.IDX: data
./IDX/POISR001.IDX: data
./IDX/POISR002.IDX: data
./IDX/POISR003.IDX: data
./IDX/POISR004.IDX: data
./IDX/POISR005.IDX: data
./IDX/POISR006.IDX: data
./IDX/POISR007.IDX: data
./IDX/POISR008.IDX: data
./IDX/POISR009.IDX: data
./IDX/SADDT001.IDX: data
./IDX/SADDT002.IDX: data
./IDX/SADDT003.IDX: data
./IDX/SADDT004.IDX: data
./IDX/SADDT005.IDX: data
./IDX/SADDT006.IDX: data
./IDX/SADDT007.IDX: data
./IDX/SADDT008.IDX: data
./IDX/SADDT009.IDX: data
./IDX/SADSR001.IDX: data
./IDX/SADSR002.IDX: data
./IDX/SADSR003.IDX: data
./IDX/SADSR004.IDX: data
./IDX/SADSR005.IDX: data
./IDX/SADSR006.IDX: data
./IDX/SADSR007.IDX: data
./IDX/SADSR008.IDX: data
./IDX/SADSR009.IDX: data
./IDX/ZNARCSRC.IDX: data
./IDX/ZNFWYSRC.IDX: data
./IDX/ZNITSSRC.IDX: data
./IDX/ZNPOISRC.IDX: data
./IDX/ZNSADSRC.IDX: data
./IDX/ZONESEL.IDX: data

---

## ALLDATA.KWI — internal structure (reverse-engineered)

> Added by overnight RE session 2026-11-26. See [`STATUS.md`](/docs/history/STATUS.md) for the full roadmap and
> [`kiwi_parcel.py`](/src/core/kiwi_parcel.py) for the working (de)serializer. All offsets are in **SWS (2-byte words)**.

### File skeleton
`data_volume (2048 B)` + `management_header_table (2048 B)` → external files
(REGION.KWI, INDEXDAT.KWI, DICVCE56.KWI voice, PCT2MNG.KWI pictograph, …) and internal
record #1 → the §6 Parcel Data Management hierarchy
(Level → BlockSet → Block → Parcel-mgmt → **DSA of each parcel's Main Map Data Frame**).

### Parcel = Main Map Data Frame  (VALIDATED: byte-identical round-trip of 6/51/9/280)
```
Main Map Distribution Header (124 B): header_size; Lower-Left Reference PID (-> WGS84);
    Basic Data Frame Mgmt Records [0000][offset_sws][size_sws] -> road / background / name
Road Data Frame      : Road Distribution Header (84 B) + per-display-class road lists
    display class @ road_frame + offset_sws*2 : [scale_flag 0xe000][MultiLink chain]
    verified DC2/3/4/7/10/12 = 11/1/2/373/6/2 polylines, contiguous
Background Data Frame : buildings (polygons)   [not yet decoded; round-trips as opaque]
Name Data Frame      : 66-B container + sorted Latin-1 name records (road & locality)
Trailing pad
```
The three sub-frames **tile the parcel contiguously**; sizes/offsets are self-consistent
and fully recomputed by the serializer (so new/edited/longer content re-lays correctly).

### Why patching is infeasible / regeneration is required
Names are **sorted** and reached **by offset**; display-class data is offset-indexed; the
parcel size and frame-mgmt pointers all move when any record changes length. A change
therefore requires re-laying the parcel (the serializer does this) and, if the parcel's
size changes, **reflowing parcel DSA addresses in the §6 management hierarchy** (next milestone).

### Conversion reality (important)
Format Explorer's "Create New Map" only overlays **buildings + house numbers** from the
`.mp`; it **transfers the original 2017 road + routing network verbatim** (verified: 0 of
364 OSM-new roads appear). New roads and routing must be **written by our own code**, not
obtained from the converter. Routing data lives in **REGION.KWI** (to be reversed).

### PID ↔ WGS84 (confirmed)
`lat_sec = ((w0 & 0x7fff)<<5)|(w1>>11)`, `lat_8th=(w1>>8)&7`,
`lat = ±(lat_sec + lat_8th/8)/3600` (south = w0&0x8000). Longitude analogous.

---

## Whole-DVD first-pass survey (2026-11-27)

Common KIWI container magic = `0f 67 88 00 3c 47 22 00` then `03 00 <ver> <SystemID>`.

| File | Size | Magic/kind | Identity |
|---|---|---|---|
| LOADING.KWI | 340 MB | `0001 DENSO AS01…` | Firmware: 14 DENSO program modules + resources. **Do not modify.** |
| ALLDATA.KWI | 1.12 GB | `0f678800` KIWI | Main map. `KIWI01-06-00`, DATA VERSION **17/03/31** (2017), format Ver 2.3, denso. |
| ALLDATA2.KWI | 592 MB | `0f678800` | Our build (DATA VERSION 26/11/26) — display+buildings, old roads. |
| REGION.KWI | 1.37 GB | `0041…` | **Routing network** (route-planning). Reconstruct for real routing. |
| INDEXDAT.KWI | 4.7 KB | ASCII `DCTR2.30_AU` | Address/POI **search index manifest** → points at `IDX\*.IDX`. |
| IDX/*.IDX | large | — | Search+data indices: POI / SAD (street addr) / ARC / FWY / ITS / ZN zones. |
| DICVCE56.KWI | 299 KB | `0f613c00…` `eng` | **Voice** data (English), Denso. |
| PCT2MNG.KWI | 174 B | ASCII manifest | Pictograph manager → lists PCT2DAT/KPCT2DT/GRA256D/KGRA256/PCT256D/KPCT256. |
| PCT2DAT/PCT256D/GRA256D | 2 MB/2 MB/1 MB | `00130001` | Pictograph / graphic raster banks. |
| KPCT2DT/KPCT256/KGRA256 | ~5 KB | `0f678800` | Small graphic index/companion banks. |
| VAR256D.KWI | 128 KB | `003e0004`+embedded KIWI | Variable-graphic container of KIWI sub-blocks. |
| METADATA.KWI | 117 B | ASCII | `LANG::=…; CHCD::=ISO 8859-1; COOR::=WGS84;` — confirms Latin-1 + WGS84. |
| SPEC.KWI | 34 B | ASCII | `SUPERMETA::=AFAU:2.3D, AGAU:2.3D;` — declares system IDs. Do not modify. |
| VIRTUAL0/1.DAT | 448 KB each | all-zero | Padding/reserved placeholder files. |
| VERSION.TXT | — | ASCII | `COMMENT=ver.R24_V13;` |

### COVERAGE (Map-Info splash bitmaps) — which pair OUR car loads
- Firmware reads `COVERAGE.BIN` (system→bitmap map) with `COVERAGE.TXT` (root AUC/NZC) as fallback.
- `COVERAGE.BIN` entry = `[key:1][len:1]["COVERAGE\…BMP"\0]`. Key low-nibble = hardware
  (2=TOYOTA_EGA, 3=TOYOTA_VGA, b=LEXUS); high-nibble = variant/day-night.
- **Our market is AFAU (Australia)** — firmware references AFAU 11×, AGAU 0×.
- Firmware's accepted-key list = `48 4a 4b 50 52 53 58 5a 5b`. It contains **0x53 =
  TOYOTA_VGA/SB_TUR_D** and **0x52 = TOYOTA_EGA/SB_TUR_D**, but NOT 0x73 (DO_RO).
- **Conclusion (high confidence): the Kakadu (VGA) loads
  `COVERAGE/TOYOTA_VGA/SB_TUR_D/{AUC,NZC}.BMP` (day) and `.../SB_TUR_N/{AUC,NZC}.BMP`
  (night)** — 700×400×8, 281,080 B. Two pages = AU + NZ coverage.
- To brand our maps: replace those 4 BMPs (same dimensions/format). First-burn test:
  label all VGA SB_TUR/DO_RO day/night variants uniquely to confirm.

## ALLDATA geometry — CRACKED & VALIDATED (2026-11-27)
MultiLink shape point = `[flag:u2][x:u2][y:u2]` + `(flag & 0xff)` connection-ref words.
Coords are parcel-local 0..4096. All 395 links in parcel 280 decode to 1362 clean points
(max coord exactly 4096). **Ground truth:** DC12 link @0xb0c2 traces Mandjoogoordap Drive —
its polyline passes through the road's name-label coords (at y=3670 decoded x≈2699 vs label
2696). Decoder lives in `kiwi_parcel.py:decode_shape()`. This unblocks generating roads from OSM.
