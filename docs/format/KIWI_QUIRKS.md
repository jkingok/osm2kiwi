# KIWI spec appendix: quirks, deviations and limits (Denso AU/NZ DVD, Prado 2010)

Living document, started 2026-11-29. **Every thread appends here** when it finds a limit,
a deviation from the spec or a firmware behaviour; keep one row per fact, with evidence and status.

Spec referenced: KIWI-W Consortium, *Input for ISO Physical Storage Format*, document **V1.22, 30 May 2000**
(from the KIWI-W Consortium: [kiwi-w.org documents](https://kiwi-w.org/documents_eng.html); not redistributed here). Section numbers are the spec's own. Byte-level map of the spec onto the disc:
[`KIWI_format_map.md`](/docs/format/KIWI_format_map.md). Disc results: [`DISC_LOG.md`](/docs/DISC_LOG.md).

Status legend:
- **CAR** = confirmed in the car (a burned disc showed it).
- **OFFLINE** = measured on disc images (factory or ours) but not separately tested in the car.
- **HYP** = hypothesis, not yet tested.
- **MANUAL** = stated in the owner's manual (LC150 Navi (AE), OM60J41E; proprietary: page refs and short facts only, notes kept outside the repo).

Factory reference discs: `464210-2900` (R24_V13, 2017, "factory"), `464210-2410` (R21_V10, 2014), `V25 Modified`
(not ours, never burned). Our car discs: Disc 1 R26_V00, Disc 2 R26_V01. Disc 3 image R26_V02 exists, unburned.

---

## 0. Where we stand against the spec (2026-11-29)

**"1.06 vs 1.22" are two different numbers, not two competing specs.** The disc's Data Volume says
`FORMAT VERSION KIWI01-06-00` (§5.1 item 4: format version `aa-bb-cc`). Our PDF is *document* revision V1.22; it never
says which format version it describes. By §5.1(4), `aa` (01, unchanged) is the only number that breaks
applications; `bb` (06) adds data "to enhance the function" with compatibility kept. So no field in the spec should
mean something different on the disc. Additions go into RESERVED space and the "extended" record ranges, which is
exactly where we find them (section 3). One real contradiction exists (STFG bit order, 2.1).

**Yes, we are past the spec.** None of our car failures so far traces to a mis-read spec field:

| Car failure | Cause | Spec says | Layer |
|---|---|---|---|
| Disc 0: no map, laggy | Denso tail records 4/6/7/21/27 dropped | records 17-32 RESERVED ("extended part 1") | Denso extension (3.1) |
| Disc 1: crash on zoom-out | parcel 140,416 B (L2) / 237,856 B (L0), above 128 KiB | sizes are u2 SWS / u4, no ceiling | firmware limit (1.1) |
| Disc 2: crash panning south of Ellenbrook | 7,709 shape points in one L0 tile vs factory max 6,070 | no count limit | firmware limit (1.2) |
| Disc 1/2: label clutter at 1.6/13/26 km | label density 2-6x factory | no density rule | renderer behaviour (4.3) |
| Disc 1/2: junction signs `**********` | no route guidance parcels | ch. 8, optional | content gap (4.5) |
| Disc 1/2: search previews but won't route | **open**. Fails *before* routing: OK on a result does nothing, no "Set destination" map (4.13). The result record does not resolve to a position; candidates: index manifest/zone layer (3.8), LKID/RLXY resolution (3.10). REGION not involved at this step | ch. 11 + Denso extensions | Denso extension (3.3/3.8/3.10) |

So the remaining search-to-route problem most likely lives in the Denso extension layer (index manifest/zones, REGION
ext tables), not in a 1.22 field. Disc 3 already copies the factory index layout (9 zones, 34 POI-info records).

---

## 1. Firmware limits (not in the spec)

| # | Limit | Value | Evidence | Status |
|---|---|---|---|---|
| 1.1 | Max parcel (main map data frame set) size | **< 131,072 B (128 KiB)**. Factory max per level: L0 122,976 · L1 130,176 · L2 130,880 · L3 130,720 · L4 119,264 · L5 39,072 · L6 7,968 B. Our rule: every parcel <= 90% of factory level max (`PARCEL_CAP` L0 110,000 · L1-L3 117,000 · L4 107,000 · L5 35,000 · L6 7,168) | All 265k factory parcels < 128 KiB. Disc 1 had 13 parcels > 128 KiB; crashed (boot loop, then map rejected) zooming out where a 140,416 B L2 parcel came into view; no crash at street level where L0 was 66-80 KB. Disc 2 (all <= 90%) never crashed on zoom. [DISC2_PLAN.md](/docs/history/DISC2_PLAN.md) | **CAR** (crash + fix) |
| 1.2 | Max road objects per parcel (MultiLinks / nodes / shape points) | Factory max L0 919 / 3,430 / **6,070** · L1 1,593 / 4,807 / 5,392 · L2 1,548 / 5,336 / 5,935 · L3 1,729 / 4,229 / 6,573 · L4 1,190 / 2,783 / 3,895. Rule: <= 90% (preburn check 13, [`road_objects.py`](/src/display/road_objects.py)); L0 non-navigable shape cap 5,460 | Disc 2 crash panning south from Ellenbrook: tile 116.00-116.03 E, 31.73-31.75 S held 7,709 points; every other tile there within envelope. Disc 3: 5,436 | **CAR** (crash), fix OFFLINE |
| 1.3 | Frame size field | u2 in SWS -> max 131,070 B per frame | §7 frame mgmt; also caps REGION frames (1.6) | OFFLINE (spec-derived) |
| 1.4 | Background (area) detail per parcel | Factory frame max L0 ~20 KB, L1 ~42 KB; ours were 111 / 117 KB on Disc 1 without a crash. Budget: [`budget.py`](/src/display/budget.py) REC_MAX / BGPT_MAX / RING_MAX | Disc 1 drew buildings fine; caps kept as headroom | OFFLINE (no crash seen) |
| 1.5 | L3 roads per parcel | factory ~700 per L3 tile; Disc 1 had 2,419 (Perth north) in view at the crash. Budget ROAD_MAX L1 800 · L2 1,390 · L3 700 · L4 480 | Co-suspect for Disc 1 crash, capped since | OFFLINE |
| 1.6 | REGION corridor frames | A national corridor frame exceeds the u2/128 KiB frame limit -> `--no-corridors` (AU REGION 36.8 MB, WA 6.7 MB). Corridors are an optional Denso cache (tree alone is valid per §9) | full-Australia build thread | OFFLINE |
| 1.7 | Parcel order / IDs within a MultiLink | Link IDs inside one MultiLink must be sequential (§7.2.2.1.1); our per-way numbering forces one ML per way at L1-L4, so the densest upper parcels overflow and keep plain frames | display build v2 | OFFLINE |
| 1.8 | National limits (full Australia build, 2026-11-29) | **Tiles:** factory parcel grid covers AU with 145,785 L0 + 10,763 L1-6 parcels. Raw OSM content overflows the 128 KiB parcel limit at L1-L4 and in 243 L0 parcels; after caps ([budget.py](/src/display/budget.py) + L1 EST 95 KB, background frames <= 90% FMAX, name frames <= 90% FMAX, L0 names capped inside osm_l0_roads) every level fits except **3 L0 parcels up to 146,784 B**. All 3 are factory *integrated* parcels (several slots merged where TomTom was sparse) that now hold dense suburbs (Geelong south 144.31E 38.25S, Pakenham 145.38E 38.17S, + 1). Fix = de-integrate/redivide (auto-redivide). **Link IDs:** national routable IDs 1..2,665,202 (> WA's 2,000,001 start for non-routable links, which collided): non-routable now 3,000,001..4,221,171; ID fields are u4, no format limit hit. **REGION:** 4 levels, 164/49/27/12 regions; corridors overflow the u2 frame (row 1.6), so `--no-corridors`, 36.8 MB. **Sizes:** ALLDATA_AU 1,130,002,432 B (559 MB map + 550 MB Denso tail); IDX 725 MB; total image est. ~2.24 GB (+1.21 GB ZSOURCE = ~3.45 GB) vs DVD-R 4.70 GB. **Build RAM/time:** every national OSM step peaks 7.5-10.7 GB (one at a time on 16 GB); L0 content needs per-region runs (13.3 GB in one process), L0 roads 12 longitude bands (~7 min, 10 GB each); L1 content 49 min; Mac VM (3 GB) assembles in ~15 min in 1,500-parcel chunks. | aucode/au_sizes.py, check_au.py on build/au/ALLDATA_AU.KWI; full-Australia build thread | OFFLINE |

Pre-burn gates for these: [`preburn_check.py`](/src/disc/preburn_check.py) checks 12 (bytes) and 13 (objects), against a
named limit set in [`detail_limits.py`](/src/core/detail_limits.py) (`factory` = the factory disc's per-level maxima;
`car-2026-12` adds L0 MultiLinks up to 1,014, carried in the car on Discs 4 and 5).

## 2. Deviations from the V1.22 text

| # | Item | Spec | Disc | Evidence | Status |
|---|---|---|---|---|---|
| 2.1 | Index STFG/SEFG storage-flag bit order | §11.A.1.7.1: MSB-first | **LSB-first** within each byte | all factory IDX records decode only LSB-first; [docs/format/index/INDEX_FORMAT.md](/docs/format/index/INDEX_FORMAT.md) | OFFLINE (our IDX loads and previews in car: CAR for reading) |
| 2.2 | Management Header Table roles | basic-part records have fixed roles by index | roles not fixed: each record is internal (DSA, no name) or external (file name) | [KIWI_format_map.md](/docs/format/KIWI_format_map.md) §5.2 | OFFLINE |
| 2.3 | Divided sub-parcel lower-left PID | (implies own LL) | sub-parcel carries the PARENT slot's LL PID; geolocate by grid slot | kiwi-alldata-levels walker | OFFLINE |
| 2.4 | Compressed index fields (CMUL/CMP6/CMCH) | allow short forms | factory always stores full width | ITSDT001 122,116 records | OFFLINE |
| 2.5 | Link-ID differential per node | may be omitted (attr bit 6) | factory omits; we sometimes write it. Spec 8-1-4 allows both | DISC3_PLAN round 2 | OFFLINE |
| 2.6 | One-way code 1 | direction ambiguous in text | = with shape direction | routing works in car | **CAR** |
| 2.7 | Level of a block set | | comes from its own Block Set Mgmt Header bits 15-10, not position | §6.1.2 | OFFLINE |
| 2.8 | Index record coordinates (RLXY/GDXY, type `P6`) | §11.5.2 BN = 8-B PID | **6 B: 24-bit lat + 24-bit lon, sign-magnitude, 1/8 arc-second**. Volume/POI-info bboxes stay 8-B PID (1/2048") | Mandurah Forum / Police / Peel Health and Smart St decode to true position; [docs/format/index/SAD_FORMAT.md](/docs/format/index/SAD_FORMAT.md), [POI_FORMAT.md](/docs/format/index/POI_FORMAT.md) | **CAR** (previews land in the right place, Disc 1/2) |
| 2.9 | Variable-length count prefix `UH` (4-bit) | count type declared, layout unstated | count in the **high nibble**, field then padded to the byte | all 9 zones' POIDT/SADDT re-pack byte-identical | OFFLINE |
| 2.10 | `MC` multilingual name lists | language order from META | distinct strings stored **once, sorted by bytes**, per-language offset table points into them; ARGSR name lists padded to **odd** length | ARGSR001 / POISR rebuild byte-identical (genre_write --proof) | OFFLINE |
| 2.11 | List chains (NXST/NEXT) | next offset | last record of a chain has next-size **0** | [sad.py](/src/index/sad.py) check on all zones | OFFLINE |
| 2.12 | INDEXDAT `D` offsets | displacement | in **SWS** from the frame top (as elsewhere); records are 104 B | [dctr.py](/src/index/dctr.py) round-trips INDEXDAT byte-identical | OFFLINE |

## 3. Denso extensions beyond the spec (format `KIWI01-06-00`, system id `AFAU:2.3D,AGAU:2.3D`)

| # | Item | What we know | Status |
|---|---|---|---|
| 3.1 | ALLDATA tail records 4, 6, 7, 21, 27 (Parameters, Graphic, Voice 549 MB, rec 21 grid, Ext Picture) | Not described in V1.22 (records 17-32 RESERVED). Byte-identical 2014/2017/V25 except rec 21. **Required**: Disc 0 without them drew no map. Kept verbatim (Denso static, not TomTom map data). | **CAR** |
| 3.2 | Rec 21 = 63,744 B availability grid over the coverage box | 64x64 index, 2-bit cells, per-column fill; kept as 2017. Revisit only if map edges misbehave | OFFLINE |
| 3.3 | Index `DCTR 2.30_AU` | ch. 11 base plus DFM2 extension (`FMCDT001` area-code dictionary), DCTF self-describing field records, 9 zones (1 WA ... 7 TAS, 8/9 NZ), 34 POI-info records. Factory POI-info positions SAD 1, ITS 10, FWY 19, POI 26 | OFFLINE; Disc 1/2 previews work (CAR), handoff to route does not |
| 3.4 | REGION Denso ext slot-0 tables T1/T2/T3 and L8 corridor regions | 1.2 GB of OD-pair corridors on factory; T1/T2/T3 not generated by us (would change REGION: needs the owner's OK) | HYP; **ruled out for the search failure** (it fails before routing, 4.13); still a candidate for other routing quality |
| 3.5 | Name records | road code 2 attr1 0x8520 (factory also 0xc520/0xe520 at L0, 0x4520 coarse); place code 14 0xc120/0x8120/0x4120; hidden address names `A=SUBURB, WESTERN AUSTRALIA` and `1=ROAD NAME` | **CAR** (tap shows names on Disc 2) |
| 3.6 | Street address info on L0 MultiLinks | mgmt bit 15, node change flag 0x800 -> address record; flags 0xe000; house-number types 1/3 on factory (we wrote 0 until Disc 3) | **CAR** (names), house numbers OFFLINE |
| 3.7 | Rec 30 language table, `COVERAGE.BIN` selector, coverage BMPs | unit picks a BMP per model via COVERAGE.BIN; keep factory header/size/palette | **CAR** |
| 3.8 | Index cross-file references | Search files name their data file by **1-based position of its POI-info record in INDEXDAT** (PINR words, POISR default serials, ARSSR `POIG`). Factory zone-1 positions SAD 1, ITS 10, FWY 19, POI 26. Disc 2 used a trimmed 4-record manifest (positions 1-4): previews work, route handoff does not | OFFLINE; trimmed manifest = **HYP** for the handoff failure, Disc 3 tests the factory 34-record layout (`--factory-layout`, idx 3a47c92) · CAR (4.13): result record does not resolve to a position, failure is before routing |
| 3.9 | Zone layer | ZONESEL zone codes 0x0bb9.. (WA=zone 1), default zone `DESL`=5 (NSW/ACT). Per-family ZN*SRC lists; zones may be missing per family (factory has no FWY 002/007). Disc 2 shipped zone 1 only and search loaded | **CAR** (1-zone load + preview, Disc 2); effect on handoff HYP |
| 3.10 | `LKID` in SADDT/POIDT/FWYDT | 4-B main-map absolute link ID (same space as ALLDATA MultiLinks and REGION link-cost A=). Factory never 0 (range 0x1A9340-0x4686A4). ITS records carry none; `GDXY` guide point never present on factory. Ours from the shared OSM link list (link_snap, by (way_id, seg)); **93%** resolve to a navigable L0 link in the parcel at RLXY vs factory **99%** | OFFLINE; Disc 2 POI/street → route handoff fails (**CAR**), cause open (3.8/3.4 candidates). Disc-test flag `--lkid-split postcode-parity` planned · CAR (4.13): result record does not resolve to a position, failure is before routing |
| 3.11 | POISR size | each POI stored as a full ~75-B search record per name word, in 4 menus (name, category, city, city+category), cities also under parent region: ~18 records/POI → WA 167 MB. Format allows full-name-only (`--slim`) and one city level | OFFLINE |
| 3.12 | ARSSR001 nearby mesh | one file for all zones; 32" meshes numbered from the INDEXDAT mesh-volume origin (-50.0, 106.25); entries point straight into the zone's POIDT (`POIG` = its POI-info position) | OFFLINE; "Near Here" shows our POIs (**CAR**, Disc 2) |
| 3.13 | IDs shared across index files | street ID = one per street **name** (not per locality), shared SAD ↔ ITS; locality codes 0x1E000000+serial shared SAD ↔ FMCDT001 (national area-code dictionary, DFM2 chain in INDEXDAT expansion) ↔ POI ARCD | OFFLINE (validator cross-checks) |
| 3.14 | SAD house-number flags | per point: first/last number (all 0xFF = none); side/parity 1/2 = odd/even side A, 4/8 = odd/even side B; 0x80 seems to mark a street's representative point in a locality; which way "A" faces unknown (we use left of link = A) | OFFLINE; 0x80 and side meaning HYP |
| 3.15 | POI genres: no Supermarket category | Denso's 44-genre menu (ARGSR001) has one Shopping leaf, 0x2100–0x217f; the factory WA POIDT uses only 0x2100 for all 15,221 shopping POIs. Supermarkets, malls and other shops all live under Shopping, and the unit offers no finer shop category. We map OSM shop=* (incl. supermarket) to 0x2100 to match | **CAR** (Disc 3: supermarkets appear only under Shopping), OFFLINE (factory code census) |

## 4. Car (firmware) behaviour

| # | Behaviour | Evidence | Status |
|---|---|---|---|
| 4.1 | Map version label = `VERSION.TXT` (20 B, no newline, `COMMENT=ver.R26_Vnn;`) | Disc 1 showed R26_V00 | **CAR** |
| 4.2 | Volume id is ignored | Disc 0/1 had different ids, both loaded | **CAR** |
| 4.3 | Zoom scale ladder -> level + scale flag (0x8 finer / 0x4 coarser): 400 m L1/8, 800 m L1/4, 1.6 km L2/8, 3.2 km L2/4, 6.4 km L3/8, 13 km L3/4, 26 km L4/8, 51 km L4/4. Labels are drawn as stored; density is ours to control | Disc 2 clutter matched 6x factory at 1.6 km, 5x at 26 km | **CAR** |
| 4.4 | After a crash on load the unit boot-loops, then rejects the map and resets map display settings (labels off) | Disc 1 | **CAR** |
| 4.5 | Junction signboards need route guidance parcels (factory 104,446 at L0); without them signs show `**********` | Disc 1/2 | **CAR** |
| 4.6 | ETA uses three road classes with menu speeds (residential max 40 km/h), not link speeds | Disc 2 | **CAR** |
| 4.7 | No voice choice and no street-name TTS (unit probably TD/TE model) | The owner | **CAR** |
| 4.8 | Unit keeps state keyed to the disc; bad data may need an older disc to flush. Keep the factory disc to recover | Disc 0 | **CAR** |
| 4.9 | Burned DVD-R loads, slightly slower than pressed | Disc 1/2 | **CAR** |
| 4.10 | Cursor / lat-long destinations route; local streets route on main-map topology (REGION holds arterials only, §10) | Disc 1/2 | **CAR** |
| 4.11 | Media Version `Vaa.bb.cc` is checked (`*` evades, §5.1(8)); we keep the factory's `V 17.10.10` | spec + all discs loaded | OFFLINE |
| 4.12 | LOADING.KWI must stay factory; V25's loader has a different header (0x0e -> 0x11) | | HYP (never tested, by design) |
| 4.13 | Search result -> OK does nothing: no "Set destination" map (manual p66), no house-number prompt (p49-51); no hang, Back works. Map/Coordinates destinations reach that screen and route | Disc 2, the owner 2026-11-29 | **CAR** |

## 5. Disc filesystem (ISO 9660 + Joliet + UDF 1.02 bridge)

| # | Item | Evidence | Status |
|---|---|---|---|
| 5.1 | Firmware opens files by name through a CD filesystem driver (`/dev/cd/cd1/slot0/COVERAGE.TXT`, `ALLDATA.KWI`, `Version.TXT` mixed case in LOADING.KWI strings) | strings in LOADING.KWI | OFFLINE |
| 5.2 | The unit does not need the factory file set: Disc 1/2 had 66 of 134 files and loaded | DISC_LOG | **CAR** |
| 5.3 | Factory discs already carry unused entries (Lexus and other-model coverage BMPs, NZ zones); V25 adds FORD and SUBARU folders | iso listing | OFFLINE |
| 5.4 | Extra trailing folder (`/ZSOURCE`) after all factory entries: offline test build of Disc 3 + ZSOURCE kept all 134 factory-set files at identical LBAs and bytes; UDF order root `... VIRTUAL1.DAT, IDX, ZSOURCE`; data after the last IDX file. Full national source set (1.21 GB) on Disc 3 = 2.311 GB image, same result | `build/selfdesc_test`, see [docs/design/SELF_DESCRIBING_DISC.md](/docs/design/SELF_DESCRIBING_DISC.md) | OFFLINE (not burned) |
| 5.5 | Premaster quirks kept: zero-padded volume ids, ASCII '0' tz byte, USD leftover bytes, 148-sector tail gap then 16 AVDP sectors | [ISO_BUILD.md](/docs/format/ISO_BUILD.md) | OFFLINE (byte-exact rebuild) |

## 6. Tooling quirks

- KFE (KIWI Format Explorer) does not render name labels: only the car shows label density.
- KFE-written ALLDATA puts the parcel mgmt at 0x2000 (factory 0x1800): always follow Mgmt Header rec 1.
- Device VM cannot delete files or pip install; git worktrees point at session paths (commit from the main repo).

- KFE (map editor) draws national builds unreliably: parcels at L1-L4 sometimes draw with no roads, white sea, or not at all, and come good after more zooming/panning. Evidence: Disc 4 candidate (AU) in KFE 2026-11-30; an independent decode ([kiwi_preview.py](/src/preview/kiwi_preview.py)) of the same ALLDATA shows those parcels complete (L2 Melbourne, L3/L4 national). Pending: same views on the Disc 3 WA image. Status: HYP (KFE, not data).
- KFE has its own per-parcel caps when it writes ("Parcel L/bs/blk/n too many buildings!", "too many names!") and runs an "Update Adjacent Parcel Info" pass per level; it also copies Management tables 4/6/7/21/27 (rec 7 = 549 MB, the junction-view tail) and has a target-platform switch ("DENSO (US cars)"). Evidence: the owner's old KFE log, building import (lakelands.mp), 2026-11-30. Status: OFFLINE.
- Every factory parcel carries divided/integrated id bit13 = 1 ("no adjacency information"): 247,696 L0 ... 1 L6, zero 8-neighbour adjacency blocks. Our writer sets the same, so no neighbour DSAs exist to go stale after relocation. Evidence: adj.py over factory ALLDATA, 2026-11-30. Status: OFFLINE.

## 7. Owner's manual facts (OM60J41E)

| # | Fact | Page | Bears on | Status |
|---|---|---|---|---|
| 7.1 | Search area picker has 9 areas: WA, NT, SA, QLD, NSW+ACT, VIC, TAS, NZN, NZS; Address screen defaults to "NSW,ACT" | p46-48 | corroborates 3.3 zones (WA = 1, DESL = 5) | MANUAL |
| 7.2 | Scale bar 14 steps: 50, 100, 200, 400, 800 m, 1.6, 3, 7, 13, 26, 50, 100, 200, 400 km; scale jump disabled while driving | p43 | user names for the 4.3 ladder (3.2 km = "3", 6.4 = "7", 51 = "50") | MANUAL |
| 7.3 | ETA from 3 menu speeds Residential / Main streets / Freeways (screenshot 40/55/90), cap 99h59; off route shows straight-line distance and arrow | p76-77, 288 | 4.6: the lever is which bucket each link class falls in | MANUAL |
| 7.4 | Every destination method (incl. Map and Coordinates) goes through the same "Set destination" map, then "Go to". Setting a destination coarser than 800 m forces 800 m; the nearest road to the point becomes the destination | p66-67 | search -> route: Map/Coordinates route on our discs (4.10), so route search and nearest-road snap work; the fault is what the search record hands over (LKID/RLXY or manifest/zone). Rules out 3.4 (REGION ext) for the search failure: it fails before the Set destination screen (4.13) | MANUAL |
| 7.5 | Route toggles: Freeways, Toll roads, Restricted roads, Seasonal roads, Ferries; 3-routes screen shows toll/freeway/ferry km per route | p84, p68 | candidate home for OSM access=private and seasonal closures (factory link flags: HYP) | MANUAL |
| 7.6 | Limits: 100 previous destinations, 100 address book entries, 10 avoid areas, POI near cursor ~32 km, route trace 200 km and only finer than 50 km scale, detour 1/3/5 km (5/15/25 km on freeway), U-turn if opposite one-ways < 50 m apart, list counts > 9,999 show asterisks, list auto-opens at <= 5 matches | p31, 37, 56, 60, 75, 79-80, 89, 105 | UI limits, not data limits | MANUAL |

## How to append

Add a row to the right table: what, value, evidence (file or disc + date), status. When a HYP is tested in the car,
change its status and add the disc number. Do not delete rows; strike through superseded values.
