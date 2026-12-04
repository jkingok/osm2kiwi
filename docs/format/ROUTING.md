# Routing — model, findings, plan

Two tiers in KIWI routing:

## Tier 1 — In-parcel topology (Main Map road node records)  [DECODED, buildable]
Each MultiLink carries N **node records** (8 B) at its topological nodes (start, end,
intersections — fewer than shape points). Connectivity is encoded by cross-reference:
  node attr = [type:2 (0 mid,1 start,2 end)][xDC:4][xML:12][xNode:9]
A node at an intersection points to the OTHER MultiLink it meets via (display-class,
ML-index, node-index); the other link points back (reciprocal — verified in parcel 280
DC2 link0↔link1). Invalid = xDC=0xf, xML=0xfff, xNode=0x1ff (what clean-room uses now →
roads drawn but disconnected).
**Buildable from OSM:** wherever two OSM ways share a node id, that's an intersection →
emit node records there and wire reciprocal (xDC, xML, xNode). Open item: exact
node-record ↔ shape-point index mapping (node count < shape count; via addl_node_offset).

## Tier 2 — Route Planning Data (REGION.KWI, 1.37 GB)  [DECODED 2026-11-27, see bottom]
Separate hierarchical region network (spec §3.2–3.3): polygonal regions, subdivided per
level; main-map parcels linked to route-planning links/nodes by region numbers. Likely
the actual pathfinding input for the car. REGION.KWI's Data Volume header does NOT parse
as standard KIWI (format ver = 0xFF…, nonsensical counts) → obfuscated or padding-heavy;
needs dedicated RE (entropy scan, locate real data vs padding).

## Plan (cheapest-informative first)
1. **Build Tier-1 topology** from OSM shared nodes for the Lakelands parcels (wire crossing
   refs + navigable flags). Cheap, uses what we have.
2. **Driveway route test**: burn + ask the car to PLAN a route within the connected parcels.
   This answers the key question: does the car route on main-map topology alone, or does it
   require REGION.KWI? Determines whether Tier 2 is even needed for local routing.
3. If Tier 2 needed: decode REGION.KWI (separate milestone), then encode OSM routing graph
   (osm2mp already produces a routable network: 36743 nodes, turn restrictions).

## Known good input
osm2mp --routing already yields a full routable network from our OSM (nodes, one-ways,
turn restrictions) — the source graph for either tier.

## REGION.KWI RE-READ (2026-11-27) — NOT obfuscated
Earlier "garbage" was a parse error (read as Data Volume; it's a management FILE that
starts with the region-related data management frame). Actual structure:
- @0: 130-B region mgmt distribution header.
- @54: route-planning Level Management Records, 16 B each, lvl bytes 0x20,0x18,0x10,0x08
  (levels 2048/1536/1024/512 — matches Level Mgmt Info type-3 = 4 levels) + 0x00 terminator.
  Record: 00 0c 00 03 00 03 00 07 00 01 00 02 [lvl 96][tail]; tails 0x651e/00e3/0163/01fe.
- Remainder (1.37 GB) = route-planning graph data (regions -> links/nodes); sampled records
  are sequential/incrementing (e.g. ..c4 86 00 dd / c4 87 00 dd..), i.e. real tables.
=> Standards-conforming, fully legible. Tamper-protection theory disproven. Full graph
   decode (region -> link/node) is the remaining routing build; file is open.

## REGION.KWI FULL DECODE (2026-11-27) — tools: [kiwi_route.py](/src/core/kiwi_route.py), [region_trim.py](/src/routing/region_trim.py)
Fully spec-conformant ([KIWI v1.22](https://kiwi-w.org/documents_eng.html) ch.9 Region Data Mgmt Frame + ch.10 Route Planning
Data Frame). Units: DSA as usual; region-table/frame sizes (BS) = 32-B logical sectors;
offsets inside a frame (D) and SWS sizes = 2-B words; lat/lon = 24-bit sign-magnitude 1/8".

**Header @0 (130 B):** type 0, 26979 region records, table @DSA 5 (=160), 24-B records,
common traffic table null, 5 level records (8 words each, @50):
dummy (-32, 1 rec) | L8 25886 | L6 227 | L4 355 | L2 510. Node rec 6 B, link 6 B
(+2 B region no. for boundary nodes), link cost 14 B, restriction 2 B, between-link cost 4 B.

**Region table (9.2):** bbox(4x3 B) up(2) low0(2) nlow(2) DSA(4) size(2). Tree:
dummy -> 8 L8 roots -> 227 L6 -> 355 L4 -> 510 L2 (leaves). File = header + table +
frames packed in table-reverse order (L2 first @647680 ... corridors last), no gaps.

**Frame (10.1/10.2):** hdr 110 B = size, region no., PMC(12000000), ONE basic seq of 9
(node, link, linkcost, upnode, uplink, passage, statcost, nodecoord, roadref) x (D4,SWS2),
6 extended recs (D4,SWS2), 12-B bbox (Denso expansion). Extended frames carry
MID 0f6788003c4722000300 0166 + data-id af10 0T 00:
 - T=1: per-frame Denso data (all frames).
 - T=2 (L6 frames only): [u2 2][u2 n=227][n x u2] = **corridor table** (below).
 - T=3 (corridor frames).
Node table (10.6), link records (10.7.1.1), node coordinates (10.12: reference grids +
12-bit x/y) all decode; node coords land exactly inside the table bbox; links reciprocal.

**The 1.2 GB bulk = Denso OD-pair corridors.** L8 regions 8..25885 are NOT tree nodes
(no parent/children, no boundary nodes). Each is a self-contained highway "corridor"
network between two L6 regions. The L6 T=2 table M[i][k] gives the corridor region no.
for L6 pair (i,k); M is symmetric (51529/51529), 900 entries 65535 (no corridor, e.g.
AU<->NZ), 450 corridor records are null on the factory disc (=> firmware already
tolerates null regions). Not part of the spec tree; a long-distance route cache.

**Trim ([region_trim.py](/src/routing/region_trim.py)):** keeps the table at full length (region/node/link numbering
unchanged -> parcels' region refs and /IDX link IDs stay valid, no remap needed), nulls
frames outside a box (DSA FFFFFFFF, size 0 — spec 9.2.1.1), keeps corridors only when
both L6 endpoints are kept, repacks kept frames verbatim, and sets the spec Link
Delete Flag on boundary links into dropped regions.
 - WA box (N-13.5 S-35.2 W112.9 E129.0): 102 frames, **12.9 MB** (93 links cut).
 - Mandurah box: 13 frames, 2.2 MB (335 links cut).
Output lives in $KIWI_WORK/build/routing/ (TomTom-derived: test-only, never ship/export).

**Open questions / next:**
1. Car/KFE acceptance of null tree regions + deleted boundary links (first disc test).
2. WA has only 2 L6 regions (0 = SW WA/SA, 1 = continental trunk) -> 4 corridors.
3. Clean-room: generate REGION from OSM (osm2mp routable net) with this exact layout:
   tree only is valid per spec; corridors are optional Denso cache (test whether the
   car routes without them). Decode link-cost (10.10), upnode/uplink (10.8/10.9),
   roadref (10.13) next — needed to write, not to trim.

### Cost + correspondence frames (2026-11-27, kiwi_route.linkcosts / upnodes)
- **Link cost (10.10):** hdr 6 B [SWS size][n1 with-time][n2 without]; records 14 B:
  link ID A (u4) + (B-A) (u2) = the MAIN-MAP absolute link ID range (7.2.2.1.1), flags
  (up-level 3b, ease 2b, toll, bypass, lights 9b), attr (fwd/rev passable = one-way,
  centre line, crossable, same-cost, stat, lanes 3b, link class 3b, road class 4b),
  length [mult 3b][12b] in 4^n m, connected node ID, (time only if n1>0).
  Verified: frame size == 6 + 14*(n1+n2) exactly; IDs ascending; link length vs
  straight node-to-node distance median ratio 1.00 (L2/L4). Factory disc: n1 = 0
  everywhere sampled -> **no travel times; router uses length + road class**.
- **Link record cost number** indexes these records (forward/reverse can share one).
- **Up-level node (10.8):** [u2 count][u2 rsvd] + 6-B recs (n_adj, seq_end, has_uplink,
  upper node ID, offset into up-level link frame (10.9: 4x4-bit link record numbers)).
- **Writer implication:** the shared key between REGION and ALLDATA is the absolute
  link ID. OSM build must assign link IDs once (per way segment between junctions) and
  use them in both the main-map MultiLinks and REGION link cost records.

### Encoder ([kiwi_route_write.py](/src/routing/kiwi_route_write.py)) — byte-exact (2026-11-27)
decode(frame) -> model -> encode(model) reproduces all 1100 tree frames + 52 sampled
corridor frames byte-for-byte. Link table per node = link recs (6 B, +2 B region no. if
boundary) + regulation recs (2 B x n_reg) + between-link cost recs (4 B x n_blcost) +
[u2 upper-level node record no. if up_lvl>0] + [boundary-link upper table: SWS size +
8-B recs, if up_tbl]. Node link_off is in words from link frame start. Frames padded to 32 B.

### OSM-built REGION, stage 1 ([osm_region.py](/src/routing/osm_region.py), 2026-11-27)
Clean-room, one route-planning level (code 2) under a dummy root. Factory insight: REGION
levels hold ONLY arterials (road classes 0/3/6; local streets route on main-map Tier-1
node topology). Mapping: motorway(+link)->0, trunk/primary(+link)->3,
secondary/tertiary(+link)->6. Link class: roundabout 0, *_link 5, oneway motorway/trunk 2,
else 1. Link IDs = shared table ranges (A..B consecutive segments of one way).
Regions: recursive median split, <=5000 nodes and <=250 reference grids (1/12 x 1/8 deg).
Result WA (western-australia-261124): 86,520 links, 66,238 nodes, 24 regions, 2.95 MB.
[verify_osm_region.py](/src/routing/verify_osm_region.py): re-decodes with kiwi_route, 24/24 frames encoder-round-trip,
0 non-reciprocal links, 99.6% of nodes in one component, Dijkstra on decoded data:
Mandurah-Geraldton 483 km, Mandurah-Kalgoorlie 654 km, Perth-Broome 2170 km,
Perth-Albany 409 km. The build needs pyosmium.
Not yet: upper levels 4/6/8 + up-level correspondence, Denso ext frames, corridors,
regulation records (turn restrictions), traffic-light/rotary node flags.

### OSM-built REGION, stage 2: four levels (2026-11-27)
[osm_region.py](/src/routing/osm_region.py) now writes the factory's 4-level layout (dummy root, codes 8/6/4/2):
L2 motorway..tertiary, L4 ..secondary, L6 ..primary, L8 motorway+trunk.
- Regions come from ONE recursive-bisection tree; each level's regions are a cut of
  that tree, so every region nests in its parent; numbering = DFS order (children
  consecutive, in parent order, per spec 9.A supplement 2).
- Upper links = chains of lower links merged through non-upper nodes; their link-ID
  range must stay contiguous, so [osm_link_ids.py](/src/routing/osm_link_ids.py) now numbers IDs along ROAD STROKES
  (ways joined end-to-end where exactly two same-highway ways meet), with a `rev`
  column when the stroke runs against the OSM way. This cut L8 from 16k to 5.7k nodes.
- Lower boundary nodes that touch upper-level roads are forced to be upper nodes, so
  boundary-link upper tables (10.7.1.5) are never needed.
- Upper levels keep only their largest strongly connected component (directed).
- Up-level node/link correspondence (10.8/10.9) + node up_lvl + link-cost up_lvl wired.
WA result: L2 86,520 links / 24 regions, L4 32,127 / 7, L6 17,928 / 4, L8 6,858 / 2;
5.5 MB. [verify_osm_region.py](/src/routing/verify_osm_region.py): 37/37 frames encoder-round-trip, 0 non-reciprocal links,
67,817/67,817 up-level records match (coords within grid resolution, n_adj, seq_end),
L4/L6/L8 each one component; Perth-Broome 2170 km (L2) / 2183 km (L8).

### Denso extended frames (partial, 2026-11-27)
Every factory frame's ext slot 0 = MID 0f6788003c4722000300 0166 + data-id af10 0100, then
**ext1 container**: [u2 7][3 x (u2 offset_words, u2 size_words)] (offset FFFF = absent),
tables packed back to back from word 7. Verified on 1,227 frames (0 mismatches).
Present: tree frames T1+T2+T3 (1090) or T1+T3; corridors T3 only (128 sampled).
T1 = sorted 8-byte records [u4 ascending key][u2][u2] (count != node count; key looks
like a main-map parcel/link reference; last 4 bytes may be a node-attr-style
DC/ML/node ref). T3 = small signed byte runs (shape/guidance deltas?). Semantics open.
Test disc: build/routing/REGION_WA_noext.KWI = factory WA trim with ALL ext frames
stripped (re-encoded, 102 frames decodable). If the car routes with it, the OSM REGION
can ship without Denso ext data; otherwise T1/T3 must be decoded and generated.

### Turn restrictions, signals, roundabouts (2026-11-27)
OSM type=restriction (from way / via node / to way; no_* and only_*, motorcar
exceptions skipped) -> regulation records at the via node on every level where it
exists: [in_rec<<4 | out_rec][0xFF] (between-links, unconditional) — byte-identical in
form to the factory's (2,170 sampled factory records are all 0xFF pairs). only_* bans
every other exit. WA: 2,557 bans at L2 (1,675 / 1,141 / 368 at L4/L6/L8).
highway=traffic_signals -> node signal bit; node on junction=roundabout -> rotary bit.

### Corridors from OSM (2026-11-27)
[osm_region.py](/src/routing/osm_region.py) builds the Denso OD corridor cache like the factory: one extra code-8
region per unordered L6 pair (diagonal included), stored after the tree roots in the
L8 table range and last in the file, up/low0 = FFFF, no boundary nodes. Content = L8
roads inside the box enclosing both L6 regions, largest strongly connected part.
Each L6 frame's ext slot 1 carries the factory-format table: Denso MID +
af10 0200 + [2][n][n x corridor region no.]. WA: 4 L6 regions -> 10 corridors
(606-5,712 nodes); REGION_WA_OSM.KWI = 6.76 MB. Verified: table symmetric and valid,
every corridor self-contained and fully reachable, 47/47 frames encoder round-trip.
Not generated: ext slot 0 (Denso ext1 T1/T2/T3) and corridor ext3 — semantics unknown.
