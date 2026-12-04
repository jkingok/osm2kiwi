# Disc 3 plan (R26_V02), from the Disc 2 car test (2026-11-29)

Rules in force: routing frozen (REGION e9066828, link IDs, navigable links as Disc 2); visual + metadata changes only;
preburn ALL PASS incl. check 12; car zoom check before driving. Voice work dropped (no voice choice in this car).

## 1. Address / POI search does not hand off to routing (priority 1)
Car: index previews streets, suburbs and POIs (POIs only in Near Here); street -> suburb list but no zoom-in; POI has
no route option; cursor and lat/long routing work.

Ruled out offline (2026-11-29):
- **Index link IDs.** For a 3,000-record sample, the LKID of each SADDT/POIDT record is a navigable L0 link in the parcel
  at its RLXY: ours 93% (+1% neighbour parcel, 6% LKID 0), factory 99%. Record layouts (fields, STFG, GLKI, LVXY) match
  the factory's.
- **Suburb consistency.** POI ARCD -> FMCDT name vs the `A=` name on its LKID link: ours 568 exact / 146 different,
  factory 575 / 211. The factory does not require a match either.
- ARCD numbering (factory codes are alphabetical with gaps; ours are a dense serial): no structural rule found.

Remaining candidates, ranked:
1. **Index manifest differs from factory** (medium-high). Our INDEXDAT has 4 POI-info records and 1 zone (factory 34
   and 9), and the zone lists are trimmed. "POIs only in Near Here" points at the zone/volume layer. Fix: factory layout,
   9 zones with empty non-WA files (`dctr.empty_frame_file`), factory volume bboxes. Metadata only.
2. **No house-number ranges on L0 address records** (medium, streets). Factory address records carry house-number
   records (types 1 and 3); ours type 0. The unit may need them to place a street/number destination. Fix: write
   ranges from G-NAF (already in SADDT) into the L0 address records; re-check parcel caps. Metadata only.
3. **Route guidance parcels missing** (low-medium). Factory has 104,446 L0 guidance parcels; ours none. Probably only
   signs, but a destination flow may expect them.
4. REGION Denso ext slot-0 tables (T1/T2/T3) not generated (low; would touch REGION, needs the owner's OK).

Test design: only one variable group per disc. Disc 3 = candidates 1 + 2 (both index/metadata). If search works,
bisect later only if needed.

### Round 2 (2026-11-29, for the next burned disc = full Australia)
New offline checks, all ruled out:
- **MultiLink attribute bits (L0, whole map).** Factory: 0x40 302,542 / 0xC0 1,067,065 / 0xD0 218,296. Ours (Disc 3):
  0x00 96,092 / 0x40 258,721 / 0x80 132,256 / 0x90 51,931 / 0xC0 920,680 / 0xD0 193,173. Bit 7 (navigable) and bit 4
  (in REGION route-planning data) have matching shares (factory 14% bit 4, ours 15%). Bit 6 differs only because some of
  our MultiLinks write per-node link-ID differentials instead of omitting them (spec 8-1-4 allows both).
- **Link-ID order.** Neither disc numbers link IDs by parcel (583/591 vs 584/589 parcels overlap), so the unit cannot
  rely on it.
- Spec 10: REGION and ALLDATA share absolute link IDs; REGION holds arterials only, local streets route on main-map
  topology. Cursor routing to local streets works on our discs, so main-map topology is usable.

Ranking for the next disc:
1. Index manifest / zone layer (already fixed in the Disc 3 build: factory layout, 9 zones). Carry into Australia.
2. House-number ranges on address records (already in Disc 3). Carry into Australia.
3. **LKID resolution.** Spec 11.A: a record with no navigable link ID routes to its lat/long, which is the cursor path
   that works. If 1 and 2 are not enough, our link IDs are what the unit cannot resolve.
3b. **Area-code dictionary (high, from the search thread).** The preview text comes from FMCDT001 via ARCD codes. Ours is
   WA-only with dense serial codes; the factory's is national, alphabetical, with gaps. A positional or binary-search
   lookup over a national set could fail silently, so OK does nothing (Disc 2 symptom: OK never reached the preview, no
   hang). Fix in the Australia build: our own national dictionary, alphabetical codes with the factory gap pattern
   (numbering scheme only, no factory names). Index only.
4. Route guidance parcels, REGION Denso ext tables (low; REGION needs the owner's OK).

**Proposal: test 3 inside the same disc, no extra burn.** The IDX builder writes LKID on some records and omits it on
others, split so the owner can test both near home:
- Addresses: LKID kept for even postcodes, omitted (lat/long fallback) for odd postcodes.
- POIs: LKID kept for fuel, omitted for supermarkets.
Car test: one address and one POI from each half. Readout: both halves route = fixed by 1+2; only the no-LKID half
routes = LKID problem, drop LKID everywhere next time; neither routes = zone/flow layer, look at 4. Index-only, routing
untouched. Needs a per-record predicate in build_idx (today `--no-links` / `--poi-omit-lkid` are all-or-nothing).

**Re-rank after the owner's P0 answer (2026-11-29):** Near Here then OK also failed on Disc 2. Near Here goes straight
from ARSSR to the POIDT record, skipping the search trees, so the trees and the POI-info position are cleared. The fault
is in the record-to-preview step, shared by SADDT and POIDT: 1. LKID resolution (the in-disc split answers it; ship
the next disc with `--lkid-split` on), 2. area text (FMCDT001/ARCD; national alphabetical codes in the Australia
build), 3. INDEXDAT POI-info content (factory layout already). Readout: a no-LKID item previews and an LKID item doesn't
= LKID; neither previews = area text or record format.

**Named search checks for the car test (in order, note where it stops):**
- **P0 Near Here POI:** Near Here, pick a POI, press OK. Does the preview appear? Yes = POI records resolve, so the fault is the search-tree side or its text. No = record to location/text, so FMCDT/ARCD or LKID.
- S1 Street: type a street name, the list shows it (Disc 2: PASS).
- S2 Suburb: pick the street, then a suburb (Disc 2: list shown, but picking did nothing).
- S2b Suburb OK: pick a suburb, press OK. Does the preview appear? (Disc 2: no preview, no hang.)
- **S3 House-number prompt:** after the suburb the unit asks for a number (Disc 2: never reached). Try a G-NAF-numbered street near home, e.g. Smart St, Mandurah (3–13 odd).
- S4 Number accepted: enter a number in range, the map zooms to it with a route option.
- S5 Route: start guidance from the address. Repeat with an odd-postcode address (no LKID) when the lkid split is on.
- P1–P3 POI: name search, then the POI shows a route option, then guidance starts (Disc 2: Near Here only).
House numbers live in two places, and both must be present: SADDT (search index, house-number ranges from G-NAF in factory format on every build since idx da1f1a7) and the L0 MultiLink address records (display, types 1/3, fixed in Disc 3). The Australia index keeps SADDT ranges in the factory layout.

### Disc 3 car result and the fix for Disc 4 (2026-11-29)
Car: address, POI and intersection destinations all fail at the same step (DVD seeks, menu goes back). Exceptions: two
plain "BP" POIs route, but INFO names the suburb BALLA BALLA. City lists show ",,,,,,,," and "cities near me" finds
none. Intersection records carry **no link ID** and still fail, and linked fuel POIs fail too, so the link-ID theory is
out. What every failing path shares is the **ARCD -> area-name lookup in FMCDT001** (POI, SAD city, ITS and ARCSR
records all go through it).

Offline finding: our FMCDT001 (1,710 WA localities) is a **single-level B-tree** (root = one leaf, 1,710 entries,
`first_nopt` 1,710). The factory's is two-level (root with 3 entries over leaves of 6,553), and **no factory SRBT
B-tree is single-level**: the smallest, NT ITSSR002, still has a 2-entry root. A firmware that always reads the root as
an index node lands on a random leaf entry: a valid name sometimes (BP -> BALLA BALLA, route proceeds), garbage
otherwise (",,,," and abort). That fits every Disc 3 symptom with one cause.

**Confirmed root cause (search thread, 2026-11-29, idx_build/diag/fm_arcd.py):** the factory ARCD is a pointer,
0x1e000000 + the SWS offset of the locality's name record in FMCDT001's match data, and the unit reads the name
straight from it. Ours are serials, so only 109 of 1,710 hit a record start. Mandurah's lands on BALLA BALLA, Halls
Head's on AVELEY; the rest land mid-record, the name decode fails, and the preview aborts. Pass/fail follows the ARCD,
not name length. The single-level B-tree is a secondary difference; fix both.

Fix for Disc 4 (index only, routing untouched; ARCD = FMCDT offset in every writer comes first):
1. **FMCDT B-tree with at least two levels** (root index node over leaves), for every SRBT the builder writes.
   The national dictionary (about 15,000 localities, ours alphabetical with our own gap rule) has 3 leaves by itself;
   force the 2-level shape anyway.
2. Check ARCSR (cities near me) separately: mesh origin vs the factory-layout INDEXDAT FMNC volume, and that every
   ARCSR ARCD resolves.
3. Keep the LKID split for one more disc (it costs nothing), but expect no difference now.
4. Group POIs like the factory: one same-name group per (name, category), members sorted by street then suburb;
   ours mix categories (BP: petrol and auto service) and are unsorted. Lower priority.

### Next-disc fix list (after the Disc 3 checklist run, 2026-11-29)
1. **ARCD = FMCDT record offset** in every IDX writer, plus a 2-level FMCDT B-tree (search thread). Expected to fix
   the ",,,," area lists, the failing same-name / category / intersection destinations, and the INFO suburb.
2. **"Enter city name" accepts no letters**: the city keyboard is built from the area/city index; check it after fix 1
   (search thread).
3. **Background frames within the factory per-level max** (display): L1 parks (thin to the factory's ~40 polygons per
   tile: drop small parks, merge, simplify), L0 buildings (drop the smallest until the frame fits 20,020 B). Visual
   only; routing untouched. Preburn check 14 now fails any background frame over the factory max (Disc 3: 18 L1, 195 L0).
4. 7-Eleven / category "all Shopping": re-check after 1; then the per-(name, category) POI groups.
Status 2026-11-29 22:50 Perth: fixes 1, 2 and the POI groups are done (idx dc044d4, c07c751, fbe5b11; every ARCD
lands on an FMCDT record start, B-trees >= 2 levels, Smart St -> MANDURAH by pointer, city keyboard A-Z, 7 ELEVEN one
linked group of 5). Fix 3 is done in the national build (background and L0-L4 name frames capped at 90% of FMAX).
**Next disc uses the plain index (no LKID split):** Disc 3 showed records need a link ID to route (unlinked
supermarkets never routed). Sets: WA `idx_build/wa_set/wa_full_9zone`, national `idx_build/au_set/au_full` (725 MB).
Re-test on the next disc: name + category ("all Shopping"), intersections.

## 2. Crash while panning (priority 2)
One crash, location unknown. Disc 2 passes check 12 (largest L2 111 KB). Next checks: object counts per parcel against
factory per-level maxima (MultiLinks, shape points, name records, background polygons/points), adjacent-parcel
references, and the 196 L0 parcels whose background frame is above the factory frame maximum. Ask the owner where.

## 3. Label clutter at 1.6 km, 13 km, 26 km (priority 3)
800 m is fine. Map scales to levels via the level Display Scale Flags; apply the factory label densities
(road labels ~MRWA hierarchy, coarse-scale 0x4520/0x4120 sets, PLACE_SPACING) proposed for Disc 3 by the zoom-levels
thread.

## 4. Coverage BMPs (the owner)
No filename watermarks. Primary AU BMP = map coverage image. Second page = credits printed into the BMP: OpenStreetMap
contributors (ODbL), G-NAF (Geoscape/PSMA, CC BY), ABS (CC BY), Main Roads WA (CC BY), build date and R26_V02. Keep the
top-right corner clear (car overlays "Detailed map coverage"). Keep factory BMP header, size and palette.

## 5. ETA (low)
Unit uses three classes with menu speeds (residential max 40 km/h). Link speed data apparently ignored; nothing to do.

## Stretch: full Australia (estimate 2026-11-29)
australia-261127.osm.pbf is 978 MB, 8.4x the WA extract (117 MB). Scaling Disc 2's parts by that ratio:

| part | WA Disc 2 | Australia estimate |
|---|---:|---:|
| LOADING + graphics + other factory files | ~340 MB | ~340 MB (unchanged) |
| ALLDATA Denso tail (recs 4/6/7/21/27, static) | ~550 MB | ~550 MB (unchanged) |
| ALLDATA map parcels | ~107 MB | ~0.9 GB |
| IDX (SAD, POI, ITS, ...) | 77 MB | ~0.65 GB (~0.5 GB with --slim) |
| REGION | 6.8 MB | ~60 MB |
| **total** | **1.1 GB** | **~2.5 GB** (DVD-R SL 4.7 GB) |

It fits a single-layer disc with margin. The factory Australia disc needs dual layer mainly because its IDX is 2.3 GB.
Work involved: every stage re-run per state (zones 1-7 + empty NZ), REGION over the whole continent (more regions,
corridors), G-NAF all states (already downloaded, allstates zip), MRWA augmentation stays WA-only. Routing freeze applies
to WA only by its nature; other states are new. Suggest after Disc 3 proves search and stability on WA.

## Coverage BMPs (done 2026-11-29, d0f5f3b)
`gen_coverage_wa.py ... --credits --version R26_V02 --date 2026-11-29`: page 1 = WA map with title + version banner,
no filename watermark; page 2 = credits (OSM ODbL, G-NAF Geoscape CC BY, ABS CC BY, Main Roads WA CC BY, "not an
official Toyota or Denso product", version, build date), starting below the top fifth so the unit's overlay stays clear.
Output: build/coverage_v3 (28 BMPs, factory sizes/palettes).
