# Denso DCTR index data (IDX/*.IDX, INDEXDAT.KWI): format notes

AU disc `2.30_AU`, created 2017-03-31, copyright "DENSO CORPORATION". Spec: [KIWI v1.22](https://kiwi-w.org/documents_eng.html) Chapter 11
(a local `pdftotext` extract of the spec, `docs/format/.spec_ch11.txt`, not distributed). Code here: [`dctr.py`](/src/index/dctr.py) (library and INDEXDAT CLI), [`zones.py`](/src/index/zones.py) (zone files),
[`minor.py`](/src/index/minor.py) (schema walker), [`dctf_scan.py`](/src/index/dctf_scan.py) (quick DCTF scan), [`kiwi_idx.ksy`](/docs/format/kaitai/kiwi_idx.ksy) (Kaitai: header and DCTF).

## Conventions that hold across the whole disc
* Big-endian throughout. Every **D** (offset) and **SWS** (size) field counts 2-byte words.
  Offsets in FNME addresses are absolute within the named file.
* **PID** (8 B, used in INDEXDAT bboxes) = lat, lon as int32 in **sign-magnitude** form (bit 31 = S/W),
  in units of 1/2048 arc-second (deg = v/7 372 800). WA bbox = 35.12S 113.10E .. 14.08S 129.00E.
* **P6** (6 B, `RLXY`/`GDXY` in data records) = 24-bit sign-magnitude lat and lon, units of 1/8 arc-second.
* **Representation char list** (§11.2.2 13): UW total size, then one UW offset per language (9 languages on
  this disc, all pointing to one shared English string), then strings as UW size + bytes, NUL-padded.
* **MC** field (§11.5.2): 1-byte offsets per language (SWS units from the table top) pointing at a UB length
  plus chars. Each length byte sits at an even position, distinct strings are stored **sorted by bytes**, and
  a VRBL MC field carries a UB byte-count prefix.
* **FNME address** (§11.A.2.1.2 7): UL offset (SWS) + UW name size (SWS) + name, e.g. `IDX\ZONESEL.IDX`.
  An "address" field in a record holds the SWS offset of that FNME block within the same record.
* **Storage data flags** (`STFG` per record, `SEFG` in a parent for all its options): the bits gate the
  fields that follow **LSB-first**. The data contradicts the MSB-first wording in §11.A.1.7.1.
* **VRBL with a UH count** (`BT+UH`): high nibble = byte count, low nibble = pad, then the bytes.
  `addl` = `CMUL`/`CMP6`/`CMCH` ("compressed" UL/P6/chars), but this disc always stores the full width: all 122 116 ITSDT001 records have 4/4/6 bytes, e.g. STID 1 = `40 00000001`. The full NFRL chain of ITSDT001 walks cleanly with `decode_record`.
* Consecutive UH/BF/NB fields share bytes MSB-first (e.g. `NXKD`(UH)+`NXFN`(UH) = 1 byte).
* `DCSF REAL 0 [N]` inside a DCTF splits it into a parent record and an option (child) record made of
  the next N fields, repeated `SELN` times. `BFRL`/`NFRL` (FDRL) = SWS distance to the previous/next record
  (0 = none). `SFTO`/`SFBO` = SWS offset of the first/last child from the data-frame top.

## INDEXDAT.KWI (§11.A.2.1), 4748 B
| off | field | value |
|---|---|---|
| 0 | 'DCTR', version (8), BCD date (8), copyright (32) | `2.30_AU`, 2017-03-31 15:28, DENSO CORPORATION |
| 52/56 | user field size/offset | 0 / ffffffff (none) |
| 60/64 | expansion size/offset | 0x1e SWS @ 0x8c6 SWS (0x118c) |
| 68..88 | M=8 volume records ×0x34 SWS @0x3e; N=34 POI-info records ×0x34 @0x1de | |
| 92 | title char list | "POI SEARCH" |

Volume record and POI-info record (104 B, same layout): decl, func, 'FNME', exp size/off (0/ffffffff), keyboard
('NORM' / 0), PID min, PID max, management-frame size (SWS) of the target, address (0x28 = byte 80 in the record),
char list "POI_SEARCH", FNME (offset 0, file), zero pad.

| vol | sigs | target | function |
|---|---|---|---|
|0|DSRC FSLZ|ZONESEL.IDX|zone (state) selection|
|1|DSRC FSAD|ZNSADSRC.IDX|street address search|
|2|DSBT FSIS|ZNITSSRC.IDX|intersection search (B-tree)|
|3|DSRC FFRW|ZNFWYSRC.IDX|freeway exit/ramp search|
|4|DSRC FPOI|ZNPOISRC.IDX|POI search|
|5|DFSM FMNC|ZNARCSRC.IDX|surrounding-city mesh search|
|6|DSRC FARG|ARGSR001.IDX|Q-POI genre search (national)|
|7|DFSM FMES|ARSSR001.IDX|mesh / around search (national)|

There are 34 POI-info records, `PINR` + PKSA (SADDT001-009), PKIT (ITSDT001-009), PKFW (FWYDT 001,003,004,005,006,008,009)
and PKNR (POIDT001-009), each with a per-zone bbox. Expansion: `DFDA`(1) -> `DFCF` @0x11c8 -> `DFC1` @0x1228
-> `DFM2` = `IDX\FMCDT001.IDX` (the medium-frequency character frame, i.e. the area-code dictionary). Denso writes the UL
offset in these records unaligned (straight after the name) and pads the record to a multiple of 4.
`dctr.IndexDat` parses and writes all of this, and **round-trips byte-identically (cmp OK)**. `python3 dctr.py wa OUT`
produces the WA-only manifest: 8 volumes and the 4 `*001` POI-info records, 1628 B, with expansion offsets recomputed.

## Frame files (*.IDX)
Header (16 B): sig (`DFSR` search, `DFSA` zone list, `DFSM` mesh search, `DFM2` character frame, `PINR` POI info),
G, detail record size (SWS), offset (8 SWS). Detail record:
* `SRxx` (§11.A.2.2.1.2, 92 B fixed + char list + FNMEs): category def @16, category data @24, parent/option/first-level
  sizes, option count @44, keyboards @28/@52, matching def @60, matching data @68, matching record size/count @72/@76,
  next-level frame @88 (a nested DFSR, as in ARCSR/FWYSR). Variants: SRSZ, SRZN, SRME, SRNC, SRFW, SRRP, SRBT, SRMX, SRAG.
* `DPOI` (§11.4.1.2, 36 B fixed): def frame @16, data frame @24, max record size @28, record count @32.
`dctr.FrameFile`/`Detail` parse these, and all 88 files round-trip their management frames byte-identically.

### Zones: ZONESEL.IDX and ZN*SRC.IDX (fully decoded, writer byte-identical for all 6)
ZONESEL data has a parent `{VDID=0, DESL=5 (default zone), SFTO, SFBO, SELN=9}` and children `{BFRL,NFRL,SZCD,VDID,NAME(MC),TPNM(MC)}`:

| SZCD | VDID | name | | SZCD | VDID | name |
|---|---|---|---|---|---|---|
|**1**|**0x0bb9**|**WA**| |6|0x0bbe|VIC|
|2|0x0bba|NT| |7|0x0bbf|TAS|
|3|0x0bbb|SA| |8|0x0bc0|North Island (NZN)|
|4|0x0bbc|QLD| |9|0x0bc1|South Island (NZS)|
|5|0x0bbd|NSW,ACT| | | | |

ZN*SRC: `{SELN}` plus 26-byte records `{SZCD, DCFN, NXKD|NXFN, NXST, NXFM 'IDX\xxxSR00n.IDX'}`. The file number equals the SZCD.
**Non-WA zone files can be omitted.** The original disc already does this: ZNFWYSRC lists only zones 1,3,4,5,6,8,9,
and FWY*002 and FWY*007 do not exist on the disc or in INDEXDAT. No file references another file by name except itself
and INDEXDAT/ZN*, and the `NXFN` numbers are zone-local (ARCSR002 uses NXFN=1). `python3 zones.py wa OUT` writes
WA-only ZONESEL (452 B, DESL=1) and ZN* files (360 B each).

### Minor indexes
| files | menu / meaning | schema (DCTF) | WA needs |
|---|---|---|---|
| ARCSR00n (DFSM/SRME, nested SRNC) | "surrounding city" mesh search: mesh -> list of localities with centroids, used to pick a city near which to search | L0 `FNST,FNCT,SELN,{KYME,NXKD,NXFN,NXST,NXSZ}`; match `SMEN,SMEL,NX*`; SRNC `SELN,{CTGY,CTG2,FNST,FNCT}`; match `ARCD,RLXY(P6)` (1872 entries in WA) | keep ARCSR001 |
| FWYSR00n (DFSR/SRFW -> SRRP) | freeway search: KBA2 keyboard over freeway names (13 in WA), then ENTRANCE/EXIT lists | `BFRL,NFRL,FGFZ,KYCH,NAME,NX*`; SRRP: `SFTO,SFBO,SEFG(2),SELN,{BFRL,NFRL,KYCH,LGNO,NAME,RLXY,NX*,NXSZ}` | keep 001 |
| FWYDT00n (PINR/DPOI, PKFW) | exit/ramp records (521 in WA) | `BFRL,NFRL(WD),RLXY,STFG,GLKI,ARCD,LKID(CMUL),GDXY,LGNO,NAME` | keep 001 (LKID = map link id) |
| ITSSR00n (DFSR/SRBT) | intersection search: B-tree keyed by (street id, cross-street id) | `SELN,{STID,SIDC,NXKD,NXFN,NXST}` | keep 001 |
| ITSDT00n (PINR/DPOI, PKIT) | intersection records (122 116 in WA) | `BFRL,NFRL,STID,SIDC(CMUL),ARCD,ZIPN,RLXY(CMP6)` | keep 001, or rebuild together with SAD (STID = street id) |
| FMCDT001 (DFM2/SRBT) | "AREA CODE DICTIONARY": ARCD -> "MANDURAH, PERTH, WESTERN AUSTRALIA" (19 258 entries, national) | B-tree `{ARCD,NX*}`; match `BFRL,NFRL,NAME` | keep (referenced by INDEXDAT expansion) |

Minimal empty version: `dctr.empty_frame_file()` (or `dctr.py empty IN OUT`) keeps the header, detail and DCTFs. It gives PINR 0 records
and search frames a zeroed parent with `SELN=0`, and drops the matching-data and next-level frames. The result re-parses cleanly
(FWYDT 272 B, ITSDT 224 B, ITSSR 318 B, FWYSR 550 B, ARCSR 518 B, ZN* 334 B). These versions are **untested on the head unit**.
For WA-only, dropping the files is preferred.

## Size table and WA-only plan
| file | zone | bytes | WA-only action | content |
|---|---|---:|---|---|
| ARCSR001.IDX | WA | 32,770 | KEEP | nearby-city mesh search (ARCD+centroid) |
| ARCSR002.IDX | NT | 7,938 | DROP | nearby-city mesh search (ARCD+centroid) |
| ARCSR003.IDX | SA | 30,768 | DROP | nearby-city mesh search (ARCD+centroid) |
| ARCSR004.IDX | QLD | 52,178 | DROP | nearby-city mesh search (ARCD+centroid) |
| ARCSR005.IDX | NSW/ACT | 68,026 | DROP | nearby-city mesh search (ARCD+centroid) |
| ARCSR006.IDX | VIC | 44,678 | DROP | nearby-city mesh search (ARCD+centroid) |
| ARCSR007.IDX | TAS | 12,164 | DROP | nearby-city mesh search (ARCD+centroid) |
| ARCSR008.IDX | NZ-N | 23,214 | DROP | nearby-city mesh search (ARCD+centroid) |
| ARCSR009.IDX | NZ-S | 20,526 | DROP | nearby-city mesh search (ARCD+centroid) |
| ARGSR001.IDX | all | 4,948 | REBUILD/prune to WA (POI agent) | Q-POI genre search (national) |
| ARSSR001.IDX | all | 19,573,842 | REBUILD/prune to WA (POI agent) | POI mesh/around search (national) |
| FMCDT001.IDX | all | 814,864 | KEEP | area-code dictionary ARCD->locality name (DFM2) |
| FWYDT001.IDX | WA | 21,556 | KEEP orig (LKID = old map link IDs); rebuild later | freeway exit/ramp data (PKFW) |
| FWYDT003.IDX | SA | 17,254 | DROP | freeway exit/ramp data (PKFW) |
| FWYDT004.IDX | QLD | 107,910 | DROP | freeway exit/ramp data (PKFW) |
| FWYDT005.IDX | NSW/ACT | 117,140 | DROP | freeway exit/ramp data (PKFW) |
| FWYDT006.IDX | VIC | 244,236 | DROP | freeway exit/ramp data (PKFW) |
| FWYDT008.IDX | NZ-N | 132,412 | DROP | freeway exit/ramp data (PKFW) |
| FWYDT009.IDX | NZ-S | 17,596 | DROP | freeway exit/ramp data (PKFW) |
| FWYSR001.IDX | WA | 16,944 | KEEP orig (LKID = old map link IDs); rebuild later | freeway name->exit search |
| FWYSR003.IDX | SA | 14,262 | DROP | freeway name->exit search |
| FWYSR004.IDX | QLD | 82,912 | DROP | freeway name->exit search |
| FWYSR005.IDX | NSW/ACT | 89,178 | DROP | freeway name->exit search |
| FWYSR006.IDX | VIC | 177,870 | DROP | freeway name->exit search |
| FWYSR008.IDX | NZ-N | 88,838 | DROP | freeway name->exit search |
| FWYSR009.IDX | NZ-S | 13,558 | DROP | freeway name->exit search |
| ITSDT001.IDX | WA | 2,931,008 | KEEP orig, or REBUILD with SAD (STID link) | intersection data (PKIT) |
| ITSDT002.IDX | NT | 208,784 | DROP | intersection data (PKIT) |
| ITSDT003.IDX | SA | 2,749,904 | DROP | intersection data (PKIT) |
| ITSDT004.IDX | QLD | 4,224,848 | DROP | intersection data (PKIT) |
| ITSDT005.IDX | NSW/ACT | 5,196,032 | DROP | intersection data (PKIT) |
| ITSDT006.IDX | VIC | 6,287,072 | DROP | intersection data (PKIT) |
| ITSDT007.IDX | TAS | 578,816 | DROP | intersection data (PKIT) |
| ITSDT008.IDX | NZ-N | 2,224,568 | DROP | intersection data (PKIT) |
| ITSDT009.IDX | NZ-S | 1,425,944 | DROP | intersection data (PKIT) |
| ITSSR001.IDX | WA | 1,527,758 | KEEP orig, or REBUILD with SAD (STID link) | intersection B-tree (STID,SIDC) |
| ITSSR002.IDX | NT | 104,374 | DROP | intersection B-tree (STID,SIDC) |
| ITSSR003.IDX | SA | 1,334,854 | DROP | intersection B-tree (STID,SIDC) |
| ITSSR004.IDX | QLD | 2,258,294 | DROP | intersection B-tree (STID,SIDC) |
| ITSSR005.IDX | NSW/ACT | 2,849,466 | DROP | intersection B-tree (STID,SIDC) |
| ITSSR006.IDX | VIC | 3,333,250 | DROP | intersection B-tree (STID,SIDC) |
| ITSSR007.IDX | TAS | 325,628 | DROP | intersection B-tree (STID,SIDC) |
| ITSSR008.IDX | NZ-N | 1,205,346 | DROP | intersection B-tree (STID,SIDC) |
| ITSSR009.IDX | NZ-S | 738,852 | DROP | intersection B-tree (STID,SIDC) |
| POIDT001.IDX | WA | 8,283,314 | REBUILD from OSM (POI agent) | POI data (PKNR) |
| POIDT002.IDX | NT | 772,800 | DROP | POI data (PKNR) |
| POIDT003.IDX | SA | 5,976,904 | DROP | POI data (PKNR) |
| POIDT004.IDX | QLD | 15,264,990 | DROP | POI data (PKNR) |
| POIDT005.IDX | NSW/ACT | 27,543,142 | DROP | POI data (PKNR) |
| POIDT006.IDX | VIC | 21,254,970 | DROP | POI data (PKNR) |
| POIDT007.IDX | TAS | 2,171,722 | DROP | POI data (PKNR) |
| POIDT008.IDX | NZ-N | 9,735,070 | DROP | POI data (PKNR) |
| POIDT009.IDX | NZ-S | 3,549,840 | DROP | POI data (PKNR) |
| POISR001.IDX | WA | 166,807,572 | REBUILD from OSM (POI agent) | POI search |
| POISR002.IDX | NT | 16,292,838 | DROP | POI search |
| POISR003.IDX | SA | 124,404,884 | DROP | POI search |
| POISR004.IDX | QLD | 305,661,550 | DROP | POI search |
| POISR005.IDX | NSW/ACT | 550,444,566 | DROP | POI search |
| POISR006.IDX | VIC | 409,627,280 | DROP | POI search |
| POISR007.IDX | TAS | 40,090,844 | DROP | POI search |
| POISR008.IDX | NZ-N | 204,405,122 | DROP | POI search |
| POISR009.IDX | NZ-S | 76,795,156 | DROP | POI search |
| SADDT001.IDX | WA | 7,523,872 | REBUILD from OSM (SAD agent) | street address data (PKSA) |
| SADDT002.IDX | NT | 595,408 | DROP | street address data (PKSA) |
| SADDT003.IDX | SA | 6,249,232 | DROP | street address data (PKSA) |
| SADDT004.IDX | QLD | 12,859,072 | DROP | street address data (PKSA) |
| SADDT005.IDX | NSW/ACT | 17,105,848 | DROP | street address data (PKSA) |
| SADDT006.IDX | VIC | 19,848,448 | DROP | street address data (PKSA) |
| SADDT007.IDX | TAS | 2,274,208 | DROP | street address data (PKSA) |
| SADDT008.IDX | NZ-N | 8,589,448 | DROP | street address data (PKSA) |
| SADDT009.IDX | NZ-S | 4,236,640 | DROP | street address data (PKSA) |
| SADSR001.IDX | WA | 17,232,356 | REBUILD from OSM (SAD agent) | street address search |
| SADSR002.IDX | NT | 1,540,938 | DROP | street address search |
| SADSR003.IDX | SA | 13,630,392 | DROP | street address search |
| SADSR004.IDX | QLD | 27,639,056 | DROP | street address search |
| SADSR005.IDX | NSW/ACT | 34,596,286 | DROP | street address search |
| SADSR006.IDX | VIC | 36,049,034 | DROP | street address search |
| SADSR007.IDX | TAS | 4,144,834 | DROP | street address search |
| SADSR008.IDX | NZ-N | 15,824,388 | DROP | street address search |
| SADSR009.IDX | NZ-S | 9,119,196 | DROP | street address search |
| ZNARCSRC.IDX | all | 568 | REBUILD WA-only ([zones.py](/src/index/zones.py) wa) | zone list: nearby-city mesh |
| ZNFWYSRC.IDX | all | 516 | REBUILD WA-only ([zones.py](/src/index/zones.py) wa) | zone list: freeway |
| ZNITSSRC.IDX | all | 568 | REBUILD WA-only ([zones.py](/src/index/zones.py) wa) | zone list: intersection |
| ZNPOISRC.IDX | all | 568 | REBUILD WA-only ([zones.py](/src/index/zones.py) wa) | zone list: POI |
| ZNSADSRC.IDX | all | 568 | REBUILD WA-only ([zones.py](/src/index/zones.py) wa) | zone list: street address |
| ZONESEL.IDX | all | 926 | REBUILD WA-only ([zones.py](/src/index/zones.py) wa) | zone select menu |
| INDEXDAT.KWI | all | 4,748 | REBUILD ([dctr.py](/src/index/dctr.py) wa) | data management frame |

Total on disc: 2,289,482,062 bytes; kept/rebuilt for WA-only (original sizes): 224,779,266 bytes

## Open questions
1. **ANSWERED (see [MINOR_FORMAT.md](/docs/format/index/MINOR_FORMAT.md)): yes.** Detail word @80 of the ITSSR/FWYSR/SAD-range frames is the 1-based index of their PINR file among INDEXDAT's POI-info records (WA-only: SAD 1, ITS 2, FWY 3, POI 4). Original question: are POI-info records ever referenced by **global index** (the order in INDEXDAT)? The evidence says no: NXFN is zone-local and WA is
   first in every list either way. If the unit misbehaves, the fallback is to keep all 34 records and 9 zones and use `empty_frame_file()`
   for the non-WA files.
2. FWYDT `LKID` (and possibly `GLKI`/`GDXY`) are link IDs and guide points in the *original* map. If the map is rebuilt from OSM they may
   point to wrong or non-existent links. Does the unit use them, for route snapping, or only RLXY?
3. ITSDT/ITSSR `STID`/`SIDC` probably share the street-ID space of SADDT/SADSR. If SAD is rebuilt, ITS must be rebuilt in the same ID space.
   Leaf `NXKD|NXFN|NXST` in ITSSR looks like a 40-bit packed record pointer and is not yet decoded.
4. ARCD (`0x1eXXXXXX`) codes are national. FMCDT001 could be pruned to WA ARCDs (it is about 800 KB, so this is not needed).
5. ARGSR001/ARSSR001 are national (all zones) and are the POI agent's job. They must be pruned to WA so that nothing points into dropped POIDT/POISR files.
6. Volume bboxes span AU+NZ. `dctr.py wa OUT 1 --bbox` shrinks them to WA, but whether the unit uses them for zone auto-select is untested.
7. `DESL` (default zone) was 5 (NSW). The WA-only writer sets 1. With a single zone the unit may skip the zone menu (§11.A.2.2: "On media
   which allows just a single-zone handling, this frame is not set").

## Area codes (ARCD) and FMCDT001, factory structure vs. our rule (2026-11-29)
Facts from the reference disc, structure only. No codes or names are copied.
* **One national code space.** FMCDT001 is a single file for all 9 zones, with 19,258
  entries. Every code has the 0x1e prefix and runs from 0x1e000000 to 0x1e04be71. Codes
  increase in strict byte order of the full display string, e.g. "LOCALITY, STATE NAME" or
  "LOCALITY, REGION, STATE NAME", with 0 inversions. The state is spelled out, including
  "AUSTRALIAN CAPITAL TERRITORY", and NZ entries ("..., NORTH ISLAND" / "..., SOUTH ISLAND")
  are interleaved alphabetically in the same sequence.
* **Gaps.** Neighbouring codes differ by 10-21 (mean 16.1, irregular), so the codes look like
  serials from a larger master list, not a fixed stride.
* **POIDT ARCD is the same code space.** Every POIDT record's ARCD in zones 1, 2 and 7
  (117,867 + 11,253 + 31,251 POIs) resolves to an FMCDT entry. It is the locality's own
  code, not a parent-region code. The SAD city lists, SRT1 ranges, ITS, FWY and ARCSR use
  this same space.
* **STIDs** are national too. Every zone's SADSR STIDs lie in 1..~255k.

**ARCD is a pointer (root cause of the Disc 3 failures, found 2026-11-29).** In the factory
FMCDT001, every ARCD = 0x1e000000 + the SWS offset of that locality's name record in the FMCDT
match data (leaf NXST == ARCD & 0xffffff, 19,258/19,258). The "gaps" are just the record
lengths. The firmware dereferences the ARCD, so a serial or stride code points into the middle
of another record. That gave the wrong locality (BALLA BALLA), blank city names and aborted
previews.

**Our rule now** (`minor_write.fmcdt_codes`): sort the FMCDT names, i.e. the full display
string ("LOCALITY, WESTERN AUSTRALIA" in the WA build, "LOCALITY, STATE NAME" in the national
build), lay out the match records, and set ARCD = 0x1e000000 + record offset. This one mapping
(`build/sad_ids.tsv`) feeds SAD (`sad_write.assign_ids`), POI, ITS, FWY, ARCSR and FMCDT.
`build_fmcdt` asserts the identity. The validators ([`build_idx_wa.py`](/src/index/build_idx_wa.py), [`build_idx.py`](/src/index/build_idx.py),
`minor_write.py check`) check NXST == ARCD & 0xffffff and that every ARCD in every file is
0x1e000000 + an FMCDT record start. Names come from G-NAF; OT Jervis Bay localities are
"..., JERVIS BAY TERRITORY". STID is still the serial of the sorted full street names.

**SRBT depth.** Factory B-trees (FMCDT, ITSSR) always have >= 2 levels with root fanout >= 2.
`minor_write.btree` splits a set that would fit one leaf into two leaves; otherwise leaves are
filled to (65534-4) // option size (FMCDT 6,553, ITS 4,680) and the last leaf is partial.
