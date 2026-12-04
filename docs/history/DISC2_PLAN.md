# Disc 2 plan (diagnosis of Disc 1, 2026-11-28)

Disc 1 = tag `disc1`, WA_R26_V00_denso.iso sha 970c23b4. See [DISC_LOG.md](/docs/DISC_LOG.md) for car results.
Method: factory 2900 L0 parcels vs ours at the same lat/lon (cmp_parcel.py), spec v1.22. Nothing burned.

## Ranked causes

| # | Car symptom | Cause (confidence) | Evidence | Offline check |
|---|---|---|---|---|
| 1 | Tap on street shows lat/lon | **No Street Address Information on L0 MultiLinks** (high) | Factory: 24 B ML header, mgmt bit 15, node change-flag bit 11 -> address record -> admin name `A=SUBURB, PERTH, WESTERN AUSTRALIA` + street name `1=STREET NAME` in the name frame (spec 7.2.2.1.1.8). Ours: 0 of 155,309 MLs. Our name records are drawing labels only. Code page (Latin-1) is correct. | preburn check 10 (address MLs > 0, every bit-11 node -> valid `A=` record) |
| 2 | Suburb list = rows of commas | Same missing `A=` admin names (high). Row count comes from IDX, text from the link's address record. | Street found by prefix (IDX OK), suburb text empty. | check 10 |
| 2b | | IDX locality keys 2-part only; factory metro keys are 3-part (`LAKELANDS, PERTH, WESTERN AUSTRALIA`) (low) | 622 3-part keys factory, 0 ours | leave for Disc 2 (one variable) |
| 3 | POI / address pick won't route | Destination link has no address info to confirm/locate (medium); LKID lookup mismatch (factory attr bit 6 omits link-ID differential) (low-medium) | | LKID-in-L0 check for POI/SAD IDX (to add) |
| 4 | "Uses private roads" warning | Routable service roads written as road class 7 = Private road (spec 32.2) (high) | 28,779 navigable MLs class 7 | check 10 (class-7 navigable count = 0) |
| 5 | Gap where route joins/leaves trunk roads | L1-L4 MultiLinks have no link IDs, so the route can't be drawn/correlated on coarser levels (medium); route guidance frames dropped; REGION correspondence flags differ (low) | Factory L1+ carry link IDs | to add: L1-L4 link-ID presence |

## Disc 2 contents
- ALLDATA: display thread's new build = Disc 1 + L0 street address info (`1=`/`A=`), service roads class 6, L1-L4 link IDs if ready.
- Everything else = Disc 1 (Denso tail recs, REGION, IDX, coverage, LOADING factory).
- Not included: MRWA augmentation, encoding change, 3-part IDX keys. Each is a separate variable for later discs.
- Identity: `COMMENT=ver.R26_V01;`, `DATA VERSION yy/mm/dd/01`, fresh INDEXDAT stamp.
- Gate: preburn_check ALL PASS incl. check 10 and the DISC_LOG guard, sha recorded, tag `disc2`.

## What the owner should see on Disc 2
Label R26_V01; street name on tap; suburb list shows names; no private-road warning. If address/POI still won't route, next suspect is LKID lookup (#3b); if trunk gaps remain, L1-L4/guidance (#5).

## Update 2026-11-28 04:30Z: Disc 1 crashed the head unit when zoomed out

the owner (driving near Lakelands): zooming out further crashed the unit. It boot-looped, then rejected the map and
restored itself; audio was lost meanwhile. Afterwards map labels appeared switched off. **Disc 2 is on hold.**

### Evidence (offline, factory 2900 ALLDATA vs Disc 1 vs Disc 2, kiwi_levels walker, frame mgmt u4 offsets)
- Largest parcel per level on the factory disc, all 265k parcels of Australia + NZ:
  L0 122,976 · L1 130,176 · **L2 130,880** · L3 130,720 · L4 119,264 · L5 39,072 · L6 7,968 bytes.
  Every factory parcel is under 131,072 B (128 KiB), and three levels sit just below it. The factory compiler
  clearly holds a 128 KiB parcel ceiling, which matches a fixed parcel buffer in the unit.
- Disc 1 has **17 parcels above the factory maximum of their level, 13 above 128 KiB**: twelve L0 parcels in
  inner Perth and Geraldton (up to 237,856 B) and **one L2 parcel of 140,416 B covering 116.0-116.5 E,
  32.33-32.67 S**, directly east of Lakelands/Mandurah. It comes into view when zooming out to L2 there.
  L1 tops out at 127,616 B, just under 128 KiB, which fits "zooming out once was fine, further out crashed".
- Disc 2 is worse: 24 over (L2 up to 166,976 B, because link IDs add bytes).
- Frame offsets are 4-byte, so nothing wraps; the size itself is the problem.
- Background (area) frames are far denser than factory: L0 up to 111 KB vs factory 20 KB, L1 117 KB vs 42 KB
  (203 L0 and 18 L1 parcels over the factory frame maximum).
- PMI type is 0 everywhere (no second size field to get wrong), same as factory.

### Ranked hypotheses
1. **Parcel larger than the unit's 128 KiB parcel buffer (high).** Overflow on load crashes the nav task; the
   watchdog reboots, the loader eventually rejects the map. Explains: crash only on zoom-out near Lakelands,
   no crash at street level there (nearby L0 parcels are under 128 KiB), recovery behaviour.
2. **Background detail beyond what the renderer was sized for (medium-low).** Five times the factory polygon
   bytes at L0/L1; drawing time and work memory. Buildings drew fine and the UI was responsive, so not first.
3. **Labels off afterwards (observation).** Likely the firmware resetting map display settings after the
   failed load. No explicit label/detail limit or safe-mode string found in LOADING.KWI (only generic
   error texts). Check the map display settings and turn names back on with the factory disc.

### Pre-burn check 12 (added, [preburn_check.py](/src/disc/preburn_check.py))
- FAIL if any parcel is larger than the factory maximum for its level (table above; all < 128 KiB).
- FAIL if any frame exceeds the 131,070 B KIWI size field; list frames above the factory per-level maximum.
- Disc 1 and the current Disc 2 image both FAIL. No disc burns until it passes.

### Safer Disc 2
- Same fixes as before (street address records, service roads class 6, L1-L4 link IDs), plus:
- Split (divide) or thin every parcel above the factory per-level maximum, with headroom: target each parcel
  <= 90% of the factory level maximum (L0 <= 110 KB, L1/L2/L3 <= 117 KB, L4 <= 107 KB).
- Bring background detail back towards the factory envelope (simplify area polygons at L1-L3; L0 buildings
  only where the parcel stays under target).
- Rebuild as R26_V01 (Disc 2 was never burned), preburn ALL PASS including check 12.

### Car-side checklist before driving with any new disc (the owner's "high detail filter check pre driving")
1. Parked, engine running (not just ACC), handbrake on; factory disc in the car.
2. Insert the disc, wait for the full load and check the version label.
3. At home: step the zoom from the closest to the widest scale and back, one step at a time, waiting for each to
   draw. Repeat over the densest area you plan to drive (Perth CBD) by scrolling the map there.
4. Tap a street, search an address, route to it.
5. Any freeze, reboot or missing map: stop, eject when possible, insert the factory disc, do not drive with it.
6. Only then drive.

## Update 2026-11-28 16:25 Perth: junction signs show **********
- Factory: 104,446 level-0 route guidance parcels, reached through each PMI's route guidance list (level record frames 0x3320 = 2 basic guidance frames at L0). Disc 1 and Disc 2: zero.
- Disc 2 gives every link a hidden `1=` street name, which the unit may use for the next-road name on the guidance screen (untested).
- Direction signboards and lane/exit names come from route guidance data (spec ch. 8). Not in Disc 2. Candidate for Disc 3: generate guidance parcels from OSM motorway_link destination=*/destination:ref tags, after Disc 2 is proven safe.
