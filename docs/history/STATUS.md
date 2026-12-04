# Prado KIWI Project — Status & Roadmap

_Last updated: 2026-11-26 (overnight unattended session)_

## Goal
An open, Mac-native pipeline: **OSM (Geofabrik WA) → ALLDATA.KWI** (and eventually the
whole DVD), with comprehensive Markdown + Kaitai Struct docs. One car (Denso/Prado),
one language (English/Latin-1), one region (Lakelands/Mandurah WA).

## The pipeline, end to end (current reality)

```
WA pbf ──osmium clip──> lakelands.osm ──customize_osm.py──> (renames + trap street)
        ──osm2mp --routing──> lakelands.mp   [ROUTABLE: 36743 nodes, 9321 roads, 6943 restr]
        ──[Format Explorer "Create New Map"]──> ALLDATA2.KWI   ← display+buildings ONLY
```

### Proven facts
- **osm2mp produces a fully routable `.mp`** from our OSM (nodes, RouteParams, turn restrictions). ✓
- **Format Explorer's converter only overlays buildings/house-numbers** and *transfers the
  original 2017 road + routing network verbatim*. Verified: **0 of 364** OSM-new roads
  appear in its output. It CANNOT add roads or routing. → For roads/routing there is **no
  trickle-down**; they must be written into KIWI by our own code.
- **No checksums** anywhere in the map data (only LOADING.KWI firmware CRC, which we never touch).
- ALLDATA is **pointer/offset-linked and sorted** → patching in place is infeasible;
  parcels must be **regenerated** (confirmed in [DVD Structure.md](/docs/format/DVD_STRUCTURE.md)).

## MAJOR MILESTONE THIS SESSION — M1: parcel (de)serializer, byte-identical

[`kiwi_parcel.py`](/src/core/kiwi_parcel.py) parses a full parcel into a model and re-serializes it **byte-for-byte
identical, recomputing every offset and size from content** (not reusing parsed values).
Tested on parcel 6/51/9/280 (56,672 B): 6 display classes, 395 MultiLinks, 227 names →
round-trip `diff == 0`. **This is the writer's layout engine, proven.**

## Parcel format — FULLY MAPPED (container level)

A parcel = **Main Map Data Frame**. All offsets are in **SWS (2-byte words)**.

```
Main Map Distribution Header            (§7.1.1)  124 B
  off 0x00  u2   header_size (SWS)            = 0x3e → 124 B
  off 0x02  8B   Lower-Left Reference PID     → decodes to WGS84 (parcel 280 = -32.5, 115.75) ✓
  ...            location/mgmt/source/real-length/geomagnetic (not individually pinned)
  @ fm_start     Basic Data Frame Mgmt Records: 6B each = [0000][offset_sws][size_sws]
                 → road, background, name  (0xffff terminates)
Road Data Frame                         (§7.2)   tiles [124 .. 124+road_size]
  Road Distribution Header                       84 B
    u2 header_size; u2 total_intersections(0xffff=none); u1 num_dc(16); u1 count_add(3);
    u2 route_planning_packed(level=bits15-10); 16× DisplayClass rec (u2 off_sws, u2 count&0xfff);
    3× additional-data rec (passage code etc.)
  Road Data List: per display class @ road_frame + off_sws*2:
    [u2 display_scale_flag = 0xe000][ MultiLink chain ]
    DCs contiguous in ascending index; verified DC2,3,4,7,10,12 (11,1,2,373,6,2 polylines)
  Additional data (passage/composite-node) after last DC chain
Background Data Frame (buildings)                tiles next   [OPAQUE - not yet decoded]
Name Data Frame                                  tiles next
  66 B container header + sorted name records + trailing
  Name record (road):  u2 size_sws; u2 class(0xc520 local/0xe520 main); u2 attr(0x0213);
    u2 0; u2 coord_x; u2 coord_y; u2 link_ref(0x16xx); u2 name_len_sws; name(Latin-1, even-pad)
  Name record (locality 0x04xx): size; class; 0201; 0201; link_ref(ffff); 0; name_len; name
Trailing pad to parcel size
```

### MultiLink Header (24 B observed) — DECODED
```
u4 mgmt: delete/temporal/exp flags; size(bits27-16, SWS); street_addr(bit15); hdr_size(bits7-0, SWS)
u2 node_info: node count (bits10-0)
u2 shape_info_mgmt_size ; u2 addl_node_mgmt_size ; u2 altitude_mgmt ; u2 passage_mgmt
10 B tail: 0x68c0, a 4-B incrementing ref (0x002b61dc...), then 2×u2  [street-addr ref, semantics TBD]
```

### PID → WGS84 (CONFIRMED, see [kiwi_links.py](/src/core/kiwi_links.py))
```
south = lat_word0 & 0x8000
lat_seconds = ((lat_word0 & 0x7fff) << 5) | (lat_word1 >> 11)
lat_eighth  = (lat_word1 >> 8) & 0x7
lat_deg = ±(lat_seconds + lat_eighth/8) / 3600      (likewise lon; west = lon_word0 & 0x8000)
```

## Key files
- [`kiwi_parcel.py`](/src/core/kiwi_parcel.py)  — **the M1 (de)serializer / layout engine** (round-trips a parcel)
- [`kiwi_read.py`](/src/core/kiwi_read.py)    — independent OO reader (verification path)
- [`kiwi.ksy`](/docs/format/kaitai/kiwi.ksy)        — Kaitai spec (reader; updated with parcel structures)
- [`KIWI_format_map.md`](/docs/format/KIWI_format_map.md) — prose spec/reference
- [`DVD Structure.md`](/docs/format/DVD_STRUCTURE.md)   — whole-DVD map (user-started, extended)
- [`build_mp.sh`](/src/legacy/build_mp.sh) + [`customize_osm.py`](/src/legacy/customize_osm.py) — OSM→.mp pipeline (renames + trap street as code)
- `parcel280.bin`  — reference factory parcel for round-trip testing (in the work folder, not in the repo)

## Roadmap (ranked, honest)

1. ~~MultiLink shape encoding~~ **DONE 2026-11-27** — `[flag][x][y]+refs`, validated vs
   Mandjoogoordap Drive. See [kiwi_parcel.py](/src/core/kiwi_parcel.py):decode_shape(). Link/node *connection* semantics
   (the ref words) still to map for routing, but display geometry is readable AND writable.
2. **File-level parcel reflow.** M1 proves per-parcel layout; next is the §6 management
   hierarchy (Level/BlockSet/Block/Parcel-mgmt DSA addresses) so regenerated parcels of new
   size can be re-placed and re-addressed across the whole file.
3. **OSM → model.** Map OSM ways/nodes into parcel grid (which parcel, parcel-local coords
   via LL PID + extent), build display classes + name records. Then serialize via M1 engine.
4. **Background/buildings frame** decode (so we emit buildings ourselves, FE off critical path).
5. **REGION.KWI routing** — the big one; route-planning network from OSM. Validate by
   driveway route test (no driving needed).
6. **INDEXDAT.KWI + IDX/** address/POI search indices; **DICVCE56.KWI** voice (later).

## Validation strategy
- Display + layout: byte-identical round-trip (have it) + eventually our own renderer (low priority).
- Routing: burn DVD+R DL, plan a route from the driveway (cheap, no driving).
- Format Explorer stays a *reference* only — off the build critical path.

## Shape-encoding breadcrumbs (frontier #1 — for next session)
In parcel 280, DC7 MultiLink @0x510 (5 nodes, shp=16 SWS=32 B shape block):
- Confirmed (x,y) u16 pairs in the 4096 grid: (834,43), (845,163), (864,297) at
  shape-block byte offsets 8, 20, 28 (non-uniform stride → attribute words interleaved).
- 2-node links (shp=6 SWS=12 B) e.g. @0x5b4: shape `0000 01a0 0000 0000 01ad 006d`.
- Header 24 B tail (10 B after the 6 mgmt words): `0x68c0`, a 4-B incrementing value
  (0x002b61dc, 0x002b6306, 0x002b639d …), then 2 u2 — likely a street-address/name ref.
- Next: decode one link's points, map via LL PID (-32.5,115.75) + parcel extent to WGS84,
  and overlay on the known street (e.g. Mandjoogoordap Dr) to validate the per-point layout.
- Then: link/node connection info (addl=... block) carries node numbers (e.g. 0x02b6/0x02b9)
  used by Passage Code (turn restrictions) — the bridge to routing.

## Which .ksy opens which file in the Web IDE
- [`kiwi.ksy`](/docs/format/kaitai/kiwi.ksy)          → ALLDATA.KWI, ALLDATA2.KWI, and the small `0f678800` banks
                        (KGRA256/KPCT256/KPCT2DT). Parses data_volume + management table
                        + (new) parcel container types.
- [`kiwi_graphics.ksy`](/docs/format/kaitai/kiwi_graphics.ksy) → PCT2DAT.KWI, PCT256D.KWI, GRA256D.KWI (magic 0013 0001).
- [`kiwi_region.ksy`](/docs/format/kaitai/kiwi_region.ksy)   → REGION.KWI (routing; header only, body = next RE target).
- [`kiwi_voice.ksy`](/docs/format/kaitai/kiwi_voice.ksy)    → DICVCE56.KWI (voice; header + opaque payload).
- ASCII (open in any editor): METADATA.KWI, SPEC.KWI, PCT2MNG.KWI, INDEXDAT.KWI,
  VERSION.TXT, COVERAGE.TXT, COVERAGE.BIN.
The graphics/region/voice ksy are FIRST-PASS (header fields + opaque body) — enough to
open and inspect; full field maps are follow-up work.

## Display-pipeline run (2026-11-27 morning)
- `lakelands/ALLDATA.KWI` (591 MB) — copy of ALLDATA2_edit with 4 DC7 roads in parcel
  6/51/9/280 rewritten into an 8-point star via the write path. SAME-SIZE edit (no reflow),
  spliced in place; re-reads identical, 6 DCs / 227 names intact. Open parcel 6/51/9/280 in
  Format Explorer to confirm render. NOTE: this proves the write/render path; true OSM-road
  ADDITION (growing a parcel) still needs the file-level reflow milestone.
- `lakelands/COVERAGE/` — 28 watermarked bitmaps (region road network + relative path +
  dims), exact dimensions, 8-bit. For the burn: whichever appears confirms which COVERAGE
  path the firmware loads. Theory to confirm: TOYOTA_VGA/SB_TUR_D (day) / SB_TUR_N (night).
- `lakelands/_previews/` — PNG previews of the above.
- VIRTUAL0/1.DAT are ~448 KB each (not GB) -> alignment/reserved placeholders, NOT
  dual-layer copy-protection padding; the disc is DL because of real content (IDX indices).

## Writer tooling added
- `kiwi_parcel.py:decode_shape()` + `set_shape_coords` pattern (in [gen_alldata.py](/src/legacy/gen_alldata.py)) — read &
  write MultiLink geometry, validated.
- [`gen_coverage.py`](/src/disc/gen_coverage.py), [`gen_alldata.py`](/src/legacy/gen_alldata.py) — the two pipeline-run scripts.

## FULL ALLDATA road format mapped + validated (2026-11-27 cont.)
MultiLink body = Shape Info -> N x 8-byte Node Records -> Additional Node Records.
- Node Record (8B): attr u4 {type(31-30),boundary(29),parcel-pos(27-25),crossing
  display-class(24-21), crossing MultiLink#(20-9), crossing node#(8-0)} + change_flag u2
  {bit12 street-name, bit6 link-dist, bit5 NAVIGABLE (on route net), bit3 signal,
  bits2-0 link type} + addl_node_offset (D, from road-frame start).
- Validated on parcel 280: node0 START crossing ML#38/node18, node4 END crossing ML#179.
  This IS the routing topology graph. Name offset lives in the Additional Node Record
  (gated by change_flag bit12) = displacement from NAME frame start to the name record.

### Capabilities proven end-to-end (Format Explorer confirmed)
1. Read: parcels, display classes, MultiLink geometry, node graph, names.
2. Write same-size: rename (GARRY/JOSHUA) + reshape (star) -> confirmed in Format Explorer.
3. Add road + reflow: relocation technique (grow parcel 32-aligned, append at file end,
   repoint single §6 DSA) -> straight-line add confirmed in Format Explorer.
4. Georeference: ICP fit grid<->WGS84 (3.5 m), placed Oakmont Ave from OSM at true position.

### Addressing cracked (from spec PDF)
DSA = 3-byte sector addr + 6-bit 32-byte-logical-sector count, byte_off = SA*2048 + LS*32,
relative to file start. §6 parcel nav table = [DSA:4][size_BS:2] records (size in 32B units).

### Remaining to a real map update
- Sorted name insertion: needs updating node Additional-Node name-offsets (now spec-clear).
- Batch add all new-since-2017 OSM roads per parcel (pipeline proven, scale it up).
- Fix neighbour adjacency DSAs after relocation (burn correctness).
- REGION.KWI routing encode (node graph is readable; route-planning net is the big build).

## DVD BACKBONE DECODED (2026-11-27)
- Format KIWI01-06-00; logical sector 32 B, sector 2048 B (DSA = SA×2048 + LSc×32 ✓).
- Data Volume @0: System ID, Format Ver, Coverage(16B @456), **Level Mgmt Info @492**.
- Mgmt Header Table @2048: Rec1 Parcel mgmt -> **@0x2000** (773 sectors); Rec2 REGION.KWI,
  Rec3 INDEXDAT.KWI, Rec4 metadata, Rec7 big (graphics).
- Parcel Data Mgmt Dist Header @0x2000: hdr 24736 B; level-rec size 170 B; **7 levels**;
  block-set rec 10 B; block rec 6 B; 601 block-set records total.
- **7 MainMap levels** (level 0 finest): scales 1/5k–20k (L0) up to 1/40.96M (L6).
  off_bsmr per level: L0=2335 … L6=610 (SWS from 0x2000) -> walk blocks/parcels next.
- Route data: 1 level, 516 block-mgmt-records (routing network, REGION.KWI).
