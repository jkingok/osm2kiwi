# Disc log

Every disc that reaches the car gets a row here, a git tag `discN`, and a frozen image in `$KIWI_WORK/build/discs/`.

## Rules (the owner, 2026-11-28)
- **Each disc that goes into the car gets a new version.** VERSION.TXT `COMMENT=ver.R26_Vnn;` goes up by one per
  car disc (Disc 1 = V00, Disc 2 = V01, ...). The ALLDATA data version is `DATA VERSION yy/mm/dd/nn` with the build
  date and the same nn (Disc 1 was the exception: /02). Also refresh the INDEXDAT build stamp. The unit shows
  VERSION.TXT as the map version label (confirmed on Disc 1).
- **Volume ID / label doesn't matter** to the unit (it never appears; Disc 0 and Disc 1 used different ones and both
  loaded). Leave it as it is; no need to bump it.
- Car check before driving (every new disc, parked, engine running, factory disc at hand): zoom through every scale at home and over Perth CBD, tap a street, then run the search checks S1-S5 (address) and P1-P3 (POI) from [DISC3_PLAN.md](/docs/history/DISC3_PLAN.md) and note the step where each stops; any fault = factory disc back in, no driving. Detail in [DISC2_PLAN.md](/docs/history/DISC2_PLAN.md).
- RULE (the owner, 2026-11-28): routing works on Disc 1 (route, recalculation, ETA). Keep later discs to visual and metadata changes; do not change REGION, link IDs or route tables beyond Disc 2 without the owner's say-so. Disc 2 check: REGION identical to Disc 1; L0 navigable links 184,088 -> 184,160 (+216 service links Disc 1 had lost to overflow, -27 navigable service links thinned in inner-Perth tile 285321664; v4 restores those 27, never drops navigable); only routing-adjacent changes are service-road class 7 -> 6 and L1-L4 link IDs.
- Before burning: [`preburn_check.py`](/src/disc/preburn_check.py) ALL PASS, image sha256 recorded here, then tag the commit `discN`.
- Burn the image to DVD-R with the computer's own burner, checked after burning ([burning.md](/docs/guide/burning.md)).

| Disc | Date | Image (build/discs/) | sha256 | VERSION.TXT | Data version | Media | Result |
|---|---|---|---|---|---|---|---|
| 0 | 2026-11-27 | DISC0_R24_V13_unsafe.iso | 7ff2d4a8…7caf3 | R24_V13 (unchanged) | 26/11/27/01 | DVD+R | **Unsafe, destroyed.** Read, coverage BMPs OK, no map drawn, very laggy, old label; needed an older disc to flush. ALLDATA lacked Denso recs 4/6/7/21/27. |
| 1 | 2026-11-28 | DISC1_R26_V00.iso | 970c23b4…caa2 | R26_V00 | 26/11/27/02 | DVD-R (macOS hdiutil) | **Loads; map draws.** See below. |
| 2 | 2026-11-28 | DISC2_R26_V01.iso | 7507fd11…2210 | R26_V01 | 26/11/28/01 | DVD-R (macOS hdiutil) | **Loads, fast; names on tap and A= suburbs work.** One crash while panning; label clutter at some scales; search -> route still broken. See below. |
| 3 | 2026-11-29 | DISC3_R26_V02.iso | f313fb92…0162 | R26_V02 | 26/11/29/02 | DVD-R (macOS) | **Loads; coverage/credits OK.** Search->route still fails except two plain "BP" POIs; city lists show ",,,,". See below. |

## Disc 1 (tag `disc1`)
Inputs (sha256): ALLDATA `build/denso/ALLDATA_WA_denso.KWI` a5bc50b8… (from `build/display/ALLDATA_full.KWI` a9147cfa…
via kiwi_compact without --drop-tail) · REGION `build/routing/REGION_WA_OSM.KWI` e9066828… · IDX
`idx_build/wa_set/wa_full/IDX` · INDEXDAT `build/denso/INDEXDAT.KWI` 8150c748… · COVERAGE `build/coverage` ·
volume id 464210-9926 · recipe [BUILD_R26.md](/docs/history/BUILD_R26.md).

Car results (the owner, 2026-11-28):
- Loads with no issues from DVD-R; a bit slower than the pressed disc.
- Coverage BMPs correct. Map version label correct (R26_V00).
- Road lines match TomTom in width and colour, so road classes are right. Building outlines and detail correct; UI responsive.
- Major street names and locality names draw correctly on the map at zoomed-out levels, same as factory (the owner, 2026-11-28 drive). So display name records work; only the L0 address records (`1=`/`A=`) are missing.
- **CRASH (2026-11-28 ~04:30Z, driving): zooming further out crashed the head unit. It boot-looped for a while, then rejected the map and restored itself; audio was lost meanwhile.** Disc 1 must not be driven with; Disc 2 (built, not burned) is ON HOLD until the coarse-level cause is found.
- Route (the owner): entered from the west over the Narrows, parked Bulwer St south of Hyde Park, no crash at street level (Disc 1 L0 tiles there 66-80 KB, none oversized). **Crash = zooming out approaching Bull Creek.** Zoomed-out tiles in view there: L3 109,568 B (Perth north, 2,419 roads vs factory ~700 max per L3 tile), L2 93,472 B (local) and the 140,416 B L2 tile 30 km south (116.0-116.5 E, 32.33-32.67 S). Both suspects (tile size, object count) are capped in Disc 2 v3.
- Field report 2026-11-28 ~16:25 Perth (the owner): routing to a coordinate works, ETA/distance within 2 min / 1 km of Apple Maps; junction guidance and voice (British female) work; no further crashes while avoiding zoom-out; all view features work. **Junction-guidance street signs show `**********`.** Cause: factory ALLDATA has 104,446 L0 route guidance parcels (PMI route-guidance list); ours have none. Disc 2 adds `1=` street names to every link (may fill the next-road name); direction signboards need generated route guidance data (later disc, OSM destination=* tags).
- **Tap on a street shows lat/lon instead of the street name.**
- **Routing patchy:** start and end legs routed, but a gap where the route joins/leaves major trunk roads; "this route
  uses private roads" warning; distance plausible. The factory disc recalculated the same route perfectly.
- **POI:** top-level categories and items listed, but choosing one doesn't lead to routing.
- **Address:** street prefix search finds named streets; the suburb stage lists rows of commas (`,,,,,,`) instead of
  e.g. `LAKELANDS,WA`; choosing one doesn't lead to routing.

## Disc 2 (tag `disc2`)
Inputs: ALLDATA from `build/display/safe/ALLDATA_full.KWI` (display v4: L0 street address `1=`/`A=` records, service roads
class 6, L1-L4 link IDs, every parcel <= 90% of the factory per-level max, never drops navigable links) · REGION
e9066828 (= Disc 1) · IDX and INDEXDAT as Disc 1 (restamped) · `build/disc2/inputs.sha256`. Preburn ALL PASS incl. check 12.

Car results (the owner, 2026-11-29 ~09:40 Perth):
- Tap on street / locality shows names: `1=`/`A=` records work. Still quick to load.
- Label clutter only at some scales: 800 m few labels; **1.6 km, 13 km and 26 km bad clutter** (unit uses miles internally).
- **One crash while panning the map.**
- **Address and POI search still won't route.** Index previews streets, suburbs and POIs (POIs only in Near Here); a street
  lists suburbs but does not zero in, and the reverse; a POI gives no route option. Cursor / lat-long routing works.
- "Private roads" warning still shows, probably for the driveway he starts on (real private road, class 7 non-navigable).
- ETA uses three road classes (residential / regular / highway) with menu speeds; residential max 40 km/h vs real 50,
  so ETAs run long. Link speed data probably not read.
- No voice choice in this car at all: drop all voice work.
- Crash location (the owner): **panning south from Ellenbrook.** The street tile just east of Ellenbrook (116.00-116.03 E, 31.73-31.75 S, The Vines/Upper Swan) held 7,709 road shape points on Disc 2, above the factory maximum of 6,070 (any tile, WA/Sydney/Melbourne). Disc 3: 5,436 (cap 5,460). Every other tile in 115.9-116.1 E, 31.7-32.0 S is within the factory envelope on both discs; the 111 KB L2 tile over the area is 85% of the factory L2 maximum.
- the owner: keep the factory state picker (it showed WA on Discs 1 and 2); forcing the default to WA is also fine.

## Disc 3 (tag `disc3`)
WA only. The owner chose to burn it 2026-11-29 instead of waiting for the full-Australia build. The next disc is Disc 4 =
R26_V03, data version yy/mm/dd/03.
Inputs (`build/disc3/inputs.sha256`): ALLDATA from `build/display/safe/ALLDATA_full.KWI` 425a9c0c (display commit 61828a3:
v3 label thinning, L0 shape points <= 5,460, L2 MultiLinks <= 1,390, G-NAF house-number address records) ·
REGION e9066828 (= Discs 1 and 2, routing untouched) · IDX `idx_build/wa_set/wa_full_9zone_lkidsplit` (idx 4d7cbcb:
factory layout, 9 zones, 34 POI-info records, `--lkid-split postcode-parity`) · coverage_v3 (map page + credits page).
Audit CLEAN, preburn ALL PASS (checks 12 and 13). An earlier unburned build (sha 51ad8797, no split) is in
`build/disc3_v1_superseded/`.

Built-in search test (link-ID split):
- Addresses: even postcodes keep a link ID, odd postcodes have none (unit should fall back to lat/long, spec 11.A).
  Compare **Mandurah 6210** (link; e.g. Smart St, numbers 3-13 odd) with **Lakelands 6180** (no link).
- POIs: **fuel** keeps a link ID, **supermarkets** have none.

Car checks (parked, engine running, factory disc at hand, zoom through every scale first; note where each one stops):
- Crash check: pan south from Ellenbrook and zoom out across 1.6 / 13 / 26 km; check label clutter at those scales.
- P0 Near Here, pick a POI, press OK: does the preview appear? Do it for a fuel station and for a supermarket.
- S1 street, S2/S2b suburb then OK (preview?), S3 house-number prompt, S4 number accepted with a route option,
  S5 start guidance. Do it for a 6210 address and for a 6180 address.
- P1-P3 POI name search, then route option, then guidance (fuel and supermarket).
- Intersection search: does it reach "Set destination"? (Intersection records carry no link ID.)
- Coverage screen: map page plus credits page, with the car's "Detailed map coverage" label clear.
Readout: no-link items preview/route but linked ones don't = link IDs (drop them next disc); neither = area-code
dictionary or record format (national alphabetical dictionary in the Australia build); both = fixed.

Car results (the owner, 2026-11-29 driveway, ~19:00 Perth; burn VERIFY assumed OK, loads):
- Coverage + credits pages display properly.
- Address: street index good, but the city lists show ",,,,,,,,,," entries; "cities near me" / "5 nearest cities"
  always says no cities within 30 km. Odd-postcode (no link ID) address not tried.
- POI: Domino's, Kmart, Ampol fail. Two plain "BP" entries route (one at Silver Sands; INFO says suburb BALLA BALLA,
  map position right). "BP KARNUP" (same category) fails. Turn list not offered while parked in the driveway.
- Intersection: every street appears in both lists; a non-crossing pair correctly says "There is no intersection";
  a real crossing fails like every other failure (DVD seeks, menu goes back a step).
- Little zooming/panning: no conclusion on labels or crashes.
Checklist run (the owner, 2026-11-29 ~20:00 Perth):
- Loads, coverage/credits fine; map good from Parklands outwards.
- **Still reboots zooming out from Ellenbrook**; glitchy at high zoom; approaching the city from the south, anything
  above 800 m is unstable (resets to current location).
- Address: Smart St -> asks for area -> 2 results, both ",,,,,,,,"; "Enter city name" accepts no letters. Same for a
  known street. Never reaches house numbers.
- POI from the list (sort by distance works): BP and others such as Reddy Express Lakelands route with the right
  locality and phone. 7-Eleven (sort by name) fails. Same-name POIs show the right locality each but fail to route.
  Name + category: all show as Shopping and fail.
- Intersection: no. Cursor routing still works.
Crash cause (offline, 2026-11-29): background frames far above the factory envelope. L1 tile 116.0-116.125 E,
31.83-31.75 S (just east of Ellenbrook): 77,700 B, 1,317 park polygons / 29,575 points vs factory 17,930 B, 40 parks /
991 points (factory L1 max 42,442 B). 18 L1 tiles over, most along the 116.0 E Darling Range strip, incl. south of the
city. 195 L0 tiles over (max 20,020 B), e.g. Perth CBD 53,950 B = 2,623 buildings. Preburn now fails on this (check 14).
Analysis: [DISC3_PLAN.md](/docs/history/DISC3_PLAN.md) "Disc 3 car result" (area-code dictionary B-tree is single-level; factory never is).


## Disc 4 (AU_R26_V03_disc4.iso, full Australia) - car results
the owner, 2026-12-02: whole country mapped, no crashes at any zoom in the driveway, label clutter much reduced, routing
mostly works. Issues:
- Regional NSW/Vic: no roads, just white, at the 100 km scale (photo IMG_1769; "high zoom" = zoomed out). L5 has no road
  frame; highways are 0x0210 background lines, and budget_au.py's 70-record L5 cap was filled by 68 un-merged state-border
  pieces + land + sea in the 138-154 E / 39.3-28.7 S parcel, so every highway was dropped. Same squeeze in SA (4 roads).
- Every locality banner read "SUBURB, WESTERN AUSTRALIA" (e.g. DARLINGHURST in Sydney). Cause: L0 hidden admin records
  hard-coded `A=%s, WESTERN AUSTRALIA` (osm_l0_roads ADMIN_FMT). IDX FMCDT already had the right states.
- Thornlie Square Pharmacy previews but "no route could be found" from Parklands. Cause (from Disc 3+4 cases): POIs route
  only when their LKID is a link in REGION (AU REGION = tertiary and above); the pharmacy, BP Karnup and Kmart sit on
  service links that REGION does not have.

## Disc 5 candidate (tag none yet): R26_V04, data version 26/12/02/04
`build/au/AU_R26_V04_disc5.iso` (sha256 8639ee2d10241e1f...), ALLDATA `build/au/disc5/ALLDATA.KWI` (7cf4fc41...),
REGION = Disc 4 (routing untouched), IDX `idx_build/au_set/au_v04`, volume id/layout = Disc 4.
- ALLDATA: Disc 4 + L0 admin records restated with the real state ([l0_admin_state.py](/src/display/l0_admin_state.py), pack11,
  build/au/assemble_v04.sh incl. the pack7 p_* parcels and the 28 de-integrated slots). Only name frames and Street
  Address Information D offsets change (semantic diff vs Disc 4: 486,227 slots changed-ok; 60 slots in 6 parcels have
  a background frame +-200 B because the bg budget depends on the name frame size).
- ALLDATA L5: [l5_roads.py](/src/display/l5_roads.py) (pack12) merges the border pieces (68 -> 20 records) and rebuilds the
  highways from the L4 code-3 roads: NSW/Vic parcel 0 -> 48 highway lines, SA 4 -> 7. Preview build/au/preview/L5_disc4_vs_disc5.png.
- IDX: POI LKIDs moved to the nearest REGION link by network path ([src/index/poi_region_resnap.py](/src/index/poi_region_resnap.py),
  idx_build/au/zones_v04; 283,713 POIs moved, median 200 m). Only POIDT001-007 differ from Disc 4. validate PASS z1-z7.
- Preburn: all pass except "road objects per parcel" (same 3 L0 parcels as Disc 4, which ran without crashes).
Car checks: banner in Sydney/Melbourne/Canberra shows the right state; Thornlie Square Pharmacy, BP Karnup and a Kmart
route from Parklands (they did not on Disc 4); NSW/Vic at 100 km shows highways; house-number entry (worked on Disc 4, IMG_1777) still works.
Disc 5b (2026-12-02, supersedes the image above, still R26_V04): `build/au/AU_R26_V04_disc5b.iso` (sha256 7282decbea2ea9fe...),
ALLDATA `build/au/disc5b/ALLDATA.KWI` (38d0d9f7...) = the road-join rebuild of Disc 4 (patch11: integrated-parcel ranking
fix + edge-crossing roads first, ALLDATA_full after .done11_*; Disc 4 rebuild sha 4cc5b2cb...) + the same Disc 5 fixes
via build/au/assemble_v04b.sh (L0 state labels, pack7 p_* + deint redone, L5 highways from pack11/safe_lv3456 L4 roads ->
pack12/l5_roads_b). Versus the road-join Disc 4: L1-L4 and L6 byte-identical, 2 L5 parcels changed, L0 labels only.
IDX = au_v04. Audit CLEAN; preburn only the known road-objects fail.
Disc 5c (2026-12-02, supersedes 5b, still R26_V04, the owner: collapse 5b and the Australia-only trim into one burn):
`build/au/AU_R26_V04_disc5c.iso` (sha256 560b834c44a10ac3...a5843, 116 files). ALLDATA = 5b (38d0d9f7...). IDX
`idx_build/au_set/au_v04au` = au_v04 inputs rebuilt Australia-only: NZ zone files off the disc; INDEXDAT (26 POI-info
records), ZONESEL and ZN*SRC (7 zones, default NSW+ACT) written by [src/index/zone_table.py](/src/index/zone_table.py) from zone_table.json
(proof: rebuilds the factory 9-zone files byte-identically). Versus au_v04 only the position words differ (ITSSR, FWYSR,
POISR, ARSSR POIG). validate PASS z1-z7; audit CLEAN; preburn only the known road-objects fail. Offline check before the
build: ARCD = FMCDT record offset everywhere, FMCDT/ITSSR B-trees 2 levels, all LKIDs routable; addresses are still
mostly on non-REGION links (unchanged from 5b, the owner to decide). Extra car checks: state picker shows 7 states with
NSW default; an address in WA and in NSW previews and routes; "cities near me" and Near Here POIs.
Disc 5d (2026-12-03, supersedes 5c, still R26_V04, the owner chose option A = REGION cut along the street-level tiles):
`build/au/AU_R26_V04_disc5d.iso` (sha256 3feeb91260e10a96...00009). Cause found offline: our L0 tiles listed 2-4
route-planning regions and 14% of route-planning-flagged MultiLinks were only in a later-listed region (factory: 1 region
per tile, 100% in it); Thornlie Square Pharmacy's tile listed [6,7] with its tertiary in 7. Fix: REGION
build/au/disc5d/REGION_AU_TILES.KWI ([osm_region.py](/src/routing/osm_region.py) --tile-atoms, [region_tiles.py](/src/routing/region_tiles.py): regions = unions of L0 tiles, 353 main
roads split where they cross a third region's tile, 743 new REGION nodes; link-ID sets identical at all 4 levels;
verify_osm_region: 250/250 frames round-trip, 0 non-reciprocal, same Mandurah-Geraldton/Kalgoorlie, Perth-Broome/Albany
distances) + ALLDATA build/au/disc5d/ALLDATA.KWI ([region_refs.py](/src/routing/region_refs.py): only parcel-header region refs rewritten, all 156,572
parcels' frames byte-identical to 5b; every L0 tile 0 or 1 region; 354,366/354,366 flagged roads in the tile's region).
IDX = au_v04au (5c). Audit CLEAN; preburn only the known road-objects fail.
Car checklist: Thornlie Square Pharmacy from Parklands routes; BP Karnup routes; a WA address and an NSW address each
preview and route; state picker shows 7 states with NSW default; plus the 5c checks (Near Here, cities near me) and a
long route (Perth-Mandurah) to confirm routing is unchanged.

## Disc 5e candidate: R26_V04, data version 26/12/04/05, from one command (not burned)
`AU_R26_V04_osm.iso` (sha256 04404c094aa3fc18730a1a0514598641090cd41ba59086916fc787c57f172c65, 2,274,263,040 B), built from
scratch by [pipelines/au/build_all.sh](/pipelines/au/build_all.sh) with
[pipelines/au/discs/au_r26_v04.env](/pipelines/au/discs/au_r26_v04.env): OpenStreetMap Australia 2026-11-27 conflated with Main
Roads WA open data, G-NAF November 2026, ABS 2021, in a clean clone with uv. Same fixes as Disc 5d, applied while the content is
generated instead of patched afterwards: real state in street-level suburb records, sea in every open-ocean tile, L5 highways,
whole-country view rebuilt (connected highways, 8 capitals), labels spaced per car screen with ABS ranking, background / name /
road-object caps, the four over-full merged Melbourne tiles split per basic slot, tile-aligned REGION, POIs re-snapped to
route-planning links, Australia-only index, /ZSOURCE (sources by URL and sha256, scripts at the build commit).
Audit CLEAN. Pre-burn: all pass except road objects in the two known Melbourne street tiles (as Disc 4/5d): Footscray
144.906-144.938 E, 37.771-37.750 S (1,014 MultiLinks vs 919) and Deer Park 144.719-144.750 E, 37.708-37.688 S (924).
Car checklist: the Disc 5d list, plus the whole-country view (zoom fully out: highways joined, 8 capitals), a Main Roads WA
speed or name change on a WA road, and the two Melbourne tiles at 100-400 m.

## Disc 5f candidate: R26_V04, data version 26/12/04/05 (not burned) - supersedes 5e
`AU_R26_V04_osm.iso` sha256 5f628fe6db19002fd681098c32fa1d72d658fd54ceb7ddc93fe5fe23a23de182, tag `disc5f`. Same as 5e
except a deterministic tie-break when street tiles drop minor non-routable lines (5e broke ties by memory address, so a
few dense tiles differed between runs). Two clean builds from scratch on one machine are byte-identical (all 82 recorded
outputs, pipelines/au/discs/au_r26_v04.sha256). Audit CLEAN; pre-burn: only the two known Melbourne tiles. Car checklist = 5e.

### Disc 5f car results (2026-12-11)
- Whole-country view: highways joined, all 8 capitals labelled. Some patchiness remains at intermediate zoom levels.
- State banner in Sydney/Melbourne: correct. Thornlie Square Pharmacy from Parklands: routes.
- Central Melbourne fine; the two flagged tiles (Footscray, Deer Park) and a Main Roads WA change not yet checked.
- Turn list and junction guidance: excellent. Routes are not always the best streets (to check against OSM itself).
- **Route line only partly drawn when zoomed out:** complete at 200 m; at coarser scales only some segments, different
  ones per scale. Cause: the national build writes L1-L4 road frames without link IDs (osm_levels content), so the unit
  cannot match the route to those roads (as on Disc 1, DISC2_PLAN item 5). Fix: L1-L4 routable frames with link-ID ranges.

## Disc 5g candidate: R26_V04, data version 26/12/04/05 (not burned) - 5f + route line when zoomed out
`AU_R26_V04_osm.iso` sha256 4eacc9f0c9278ffde057be899955562e75e38ae1a63cddf793e813efca4efd72, commit 27c701f. L1-L4 road
frames now carry link IDs (osm_l0_roads LEVEL=1..4, within 90% of the factory per-parcel budgets, least important classes
dropped first) on 3,650 of 3,669 L1 parcels with roads, 533/540 L2, 156/165 L3, 30/38 L4; the rest keep plain frames.
Audit CLEAN; pre-burn only the two known Melbourne tiles. Car check: the blue route line at 400 m-3.2 km (should be
complete), 6.4-51 km (mostly), and that routing, turn list and junction guidance are unchanged from 5f.
