# Map display levels 0-6 (ALLDATA.KWI) — decoded facts and the OSM build

Verified 2026-11-27 against the R24 disc `ALLDATA.KWI` (parcel mgmt @0x1800; the KFE-made
`ALLDATA2.KWI` has it @0x2000 — always follow Mgmt Header Table rec1 @2048).

## Walker fix ([`kiwi_levels.py`](/src/core/kiwi_levels.py))
- A block set's level comes from its **own Block Set Management Header** (bits 15-10,
  signed; spec 6.1.2). Disc level numbers are 0,2,4,…,12 → ordinal 0..6 (0 = street).
  The old walk inferred level from `bsoff` ranges and put everything under one level.
- Parcel slots: grid rows low→high latitude, columns low→high longitude at every tier
  (block set → block → parcel). Origin = coverage (left, bottom) = (90°E, 50°S); coverage
  edges are 3-byte, sign bit 23, units 1/8 arc-second. Span 128° lon × 256/3° lat.
- Regular slot size: L0 1/32°×1/48°, L1 1/8×1/12, L2 1/2×1/3, L3 2×4/3, L4 8×16/3,
  L5 32×64/3, L6 whole coverage.
- **Integrated** parcels: several slots carry the same DSA. Header field @12 = `10xx…`
  with (nlat-1)<<4 | (nlon-1). Coordinates: bits 15-13 = basic-parcel index, bits 12-0 =
  0..4096 inside that basic parcel (empirically confirmed on the disc).
- **Divided** parcels: record size 0 → D offset (SWS from the parcel mgmt info) to a sub-list;
  types 1/2/3 = 2×2, 4×4, 8×8. Sub-parcel coordinates (and LL PID) are in the **parent**
  slot's grid. The repointable entry is the sub-record (`entry`), not the parent (`parent_entry`).
- Unique parcels on the disc: L0 247,696 · L1 16,036 · L2 1,316 · L3 278 · L4 69 · L5 22 · L6 1.
  In WA: L1 2,322 · L2 189 · L3 30 · L4 12 · L5 5 · L6 1.

## Parcel layout (spec 7.1.1)
Header: size, LL PID, location code, divided/integrated id (bit13 = no adjacency info),
practical code, data source, real-length X/Y (= one *basic* slot / 4096), geomagnetic,
route-guidance DSA/size, n regions + 4-B region refs, then **6 frame records positional**
`[road, background, name, ext1, ext2, ext3]` each `[offset u4 SWS][size u2 SWS]`
(`ffffffff 0000` = absent), then optional 8-neighbour adjacency.

## Display classes per level (from the disc, WA)
Road Distribution Header slot *i* = display class code **15-i** (level mgmt expansion lists
codes f,e,…,0). Codes (spec 32.1): 3 freeway A1, 4 A1.5, 5 highway A2, 6 throughway A3,
7 local A4, 8 residential A5, 11 private, 12 walkway, 13 non-navigable, 15 ferry.

| Level | road codes on disc | OSM kept ([osm_levels.py](/src/display/osm_levels.py)) | scale flag |
|---|---|---|---|
| L0 | 3,5,6,7,8,11,12,13 | everything drivable | 0xe000 |
| L1 | 3,5,6,7 (+15) | motorway/trunk, primary, secondary, tertiary, ferry | 0xc000 |
| L2 | 3,5,6 (+15) | motorway/trunk, primary, secondary, ferry | 0xc000 |
| L3 | 3,5 (+15) | motorway/trunk, primary, ferry | 0xc000 |
| L4 | 3 | motorway/trunk | 0xc000 |
| L5/L6 | no road frame | trunk roads as background lines 0x0210 | — |

Background (slot, type): park 0x7300 s0 · sea 0x0121 / lake 0x0122 / river 0x0123 s2 ·
state land 0x0132 s16 (polygon) · state border 0x0132 s6 (line, L5/6) · roads 0x0210 s15 (L5/6).

## MultiLink shape (corrects earlier notes)
Shape = runs of `[flag][x][y]` + `flag&0xff` × `(int8 dx, int8 dy)` delta points. One node
record per **absolute** point (not per vertex). Earlier `decode_shape` returned the deltas as
"refs"; [`kiwi_preview.py`](/src/preview/kiwi_preview.py) decodes them properly.

## Build pipeline
1. Cloud/any box (open data only): `osm_extract_display.py WA.pbf` → features.pkl;
   `osm_coast.py WA.pbf features.pkl` → wa_land.pkl;
   `osm_levels.py boxes.json out.json.gz <levels> [k/n]` → per-parcel content in grid units.
   (boxes.json = `kiwi_levels.parcel_geometry` export: level, key, anchor, unit, box only.)
2. Mac: `cp ALLDATA.KWI OUT` then
   `kiwi_build_levels.py ALLDATA.KWI OUT content.json.gz… [--l0-from Lakelands2026/ALLDATA.KWI]`
   — encodes parcels, appends them, repoints every slot / divided sub-record.
3. `kiwi_preview.py OUT <level> <bbox> out.png` — independent read-back render.

## First build (2026-11-27) — `$KIWI_WORK/build/display/ALLDATA_levels.KWI`
Base: R24 disc ALLDATA.KWI. Levels 1-6 rebuilt from OSM for every parcel touching WA
(L1 2,322 · L2 189 · L3 30 · L4 12 · L5 5 · L6 1 = 13.4 MB, disc had 13.1 MB), plus the 16
clean-room Mandurah level-0 parcels transplanted from Lakelands2026/ALLDATA.KWI.
37,318 slot entries repointed. Read-back: every WA parcel at L1-L6 points at new data and
decodes without error. One dense Perth L2 parcel (an existing 2x2 sub-parcel, 115.75-116E 32-31.83S)
overflowed the 128 KiB road-frame limit (spec field widths: u2 SWS offsets/sizes). Fixed with
[`kiwi_redivide.py`](/src/display/kiwi_redivide.py): that L2 slot (115.5-116E, 32-31.67S) re-divided from type 1 (2x2) to
type 2 (4x4) — 16 sub-parcels, largest 57 KB, secondary roads kept. The PMI was relocated
(6,208 -> 6,336 B) because divided info sits inside it; block record repointed.
Recipe: [osm_levels.py](/src/display/osm_levels.py) on the sub-boxes (keys 'div2:r,c', parent anchor/unit), then
`kiwi_redivide.py OUT 2 77398 2 perth_l2_div4.json.gz`.
File is 1,135,900,672 B — 13.7 MB larger than the disc's ALLDATA extent, so it can be opened in
KFE directly but cannot go through iso_sub until the trim/compact step.

## Known gaps
- Names (coarse-level town/road labels) not written yet: name frame null.
- No link IDs / node crossing refs at coarse levels (display only); routing thread's
  `build/link_ids.tsv` is the shared numbering to adopt.
- Parcels outside WA keep disc content until the trim/compact step; relocation leaves the old
  bytes in place (file grows ~10 MB).
