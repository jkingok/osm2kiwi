# Minor indexes: ARCSR, FMCDT, ITSSR/ITSDT, FWYSR/FWYDT

Code: [`minor_write.py`](/src/index/minor_write.py) (codecs, layout, disc self-test) and [`minor_osm.py`](/src/index/minor_osm.py) (open-data models,
build, check). Common DCTR rules (big-endian, D/SWS = 2-byte words, FDRL, STFG LSB-first, P6,
SRSZ detail record, FNME) are in [`INDEX_FORMAT.md`](/docs/format/index/INDEX_FORMAT.md) and [`SAD_FORMAT.md`](/docs/format/index/SAD_FORMAT.md).

**Proof.** `python3 minor_write.py selftest ../../IDX 1,2,3,4,5,6,7,8,9` parses each disc file
into a plain model, rebuilds the **whole file** from that model and compares it byte for byte.
All **42** files are IDENTICAL: FMCDT001, ARCSR001-009, ITSSR/ITSDT001-009, and FWYSR/FWYDT
001,003-006,008,009. Run time is about 20 s. The open-data build goes through the same builders.

## Shared detail-record facts
* The frame order in a file is catdef, matchdef, catdata, matchdata, then the nested frame. The
  `next` size is only the nested frame's management part (16 + detail). FMCDT writes next
  addr = 0, where the other files write 0xffffffff.
* Detail word @40 ("first") = root table size. In SRBT B-trees it is the **largest node** instead.
  Word @44 = the root table's SELN.
* **Detail word @80 = 1-based index of the PINR data file among INDEXDAT's POI-info records.**
  On the disc this is SADDT 1-9, ITSDTz = 9+z, and FWYDT 19-25. The SAD range frame's "default
  POI 1" follows the same rule. This answers INDEX_FORMAT open question 1: **POI-info records ARE
  referenced by global index.** With the WA-only INDEXDAT (`dctr.py wa` order SADDT, ITSDT,
  FWYDT, POIDT) the indexes are SAD=1, ITS=2, FWY=3, POI=4. These are the defaults
  (`--its-pinr/--fwy-pinr`), and the POI writer must use 4.

## SRBT B-tree (ITSSR, FMCDT)
A node is `SELN.UL` followed by SELN options `{key fields, NXKD.UH|NXFN.UH, NXST.LG}`, each padded
to even. Leaves are filled to capacity, (65534-4) // option size: 4680 for ITS and 6553 for FMCDT.
An upper entry's key is the **last** key of its child, with NXKD=1 and NXST = SWS offset from the
catdata top. The root comes first, then each level in turn. Leaf NXKD: FMCDT 2 (own match data),
ITSSR 3 (PINR file, NXFN 0).

## ITSSR / ITSDT (intersections)
* ITSDT record (24 B): `BFRL NFRL STID(VRBL UH=4) SIDC(4) ARCD.UL ZIPN(len 0) RLXY(UH=6)`.
* Each street pair is stored **once**, with STID < SIDC. Records are sorted by (STID, SIDC, ARCD).
  A pair can have several records (several crossings or localities; the disc has up to 51).
* An ITSSR leaf holds one entry per distinct (STID, SIDC), pointing at the **first** record of
  its run (SWS offset in the ITSDT data frame).
* **STID is the SAD street-name serial.** The 46,851 WA ITS ids equal SADSR's 47,262 primary
  STIDs (national alphabetical serial, max 255,422). `sad_write.assign_ids()` provides the same
  space (1..n, one ID per full street name), and `sad_write.py ids|build` writes `sad_ids.tsv`.

## FMCDT001 (area-code dictionary, national on the disc)
The match record is `BFRL NFRL NAME` (e.g. "ABBA RIVER, WESTERN AUSTRALIA"), ordered by ARCD.
On the disc ARCD order = name order across all states (19,258 names, 1,732 in WA). The keyboard
is `ARCD`. The build writes only sad_write's WA ARCDs (`0x1e000000 + serial`) as
"LOCALITY, WESTERN AUSTRALIA".

## ARCSR (surrounding-city mesh search)
* **Search mesh number** (§11.9.1): a basic mesh is 32" (256 P6 units), counted from the
  PID-min of the INDEXDAT **FMNC volume** (-50.0, 106.25). The x/y bits are interleaved in
  N-order, **bit 0 = latitude**. Level 5 = 32x32 basic meshes, so the low 10 bits are 0
  (`mesh_number`). All 15,489 disc points lie in their own mesh. **If the FMNC volume bbox is
  changed (`dctr.py wa --bbox`), the build must use `--origin` with the new minimum.**
* Top `DFSM/SRME` matchdata: `{SMEN, SMEL=5, NXKD 4, NXFN 1, NXST}` per mesh, sorted. The catdata
  is a byte trie on SMEN, top byte first. A group of more than 256 meshes gets a sub-table
  (NXKD 1); otherwise the entry points straight at its match range (NXKD 2, NXST/NXSZ in SWS).
  The 256 limit is inferred from all 9 zones. Tables are laid out breadth-first.
* Nested `SRNC`: one 14-byte table per mesh, `{SELN=1 | CTGY=CTG2=0xaf80, FNST, FNCT}`, then
  10-byte `{ARCD, RLXY}` entries ordered by level-2 Morton number.
* One locality appears in **every mesh it covers** (one locality appears 110 times on the disc),
  each time with a point inside that mesh. The build covers the meshes holding the G-NAF centroid
  or any street point, using the centroid if it falls in the mesh, otherwise the nearest street
  point.

## FWYSR / FWYDT (freeways)
* Main `SRFW` (KBA2): the category is the SAD keyboard trie (`sad_write.build_tree`, a parent
  only while 1024 or fewer). The match record is `BFRL NFRL FGFZ KYCH NAME NXKD=4 NXFN=1 NXST`.
  There is one record per key:
  * Keys are the name, plus a **rotation at every word start, where words are separated by ' '
    or '-'**: `name[i:] + ' ' + name[:i-1]`.
  * FGFZ = 0x80 for the primary, OR the common-prefix length with the previous key of the same
    name in sorted order.
  * This rule matches all 7 zones. It also matches 47,244 of the 47,262 SAD names, where
    `sad_write.rotations`/FGFZ (space-only, max-lcp) match 46,850 and 43,445: **a SAD fix
    candidate**.
  * Numeric route refs ('2', '4' …) are freeways too.
* Nested `SRRP` (NORM/KBPL), one tree per freeway in key order:
  * The root table is `{SFTO=7, SFBO, SEFG=d7 03, SELN}` + `{BFRL NFRL KYCH(0x80 ENTRANCE /
    0x81 EXIT) NAME NXKD=1 NXST NXSZ}`, followed by its two list tables
    `{SEFG=f3 03}` + `{BFRL NFRL NAME RLXY NXKD=3 NXST NXSZ}`, sorted by NAME.
  * SFBO = offset of the last child. NXSZ = full size (the last record's NFRL is 0).
* FWYDT (PKFW): `BFRL.WD NFRL.WD RLXY STFG(0x26) ARCD LKID(UH=4) NAME="FREEWAY,ITEM"`. There is
  one record per list item, depth first. The disc never has GLKI/GDXY/LGNO.

## LKID
LKID is a road-link ID, and link IDs come from the routing thread. FWYDT therefore writes
**LKID = 4 zero bytes** (`--lkid-null`), as `sad_write` does in SADDT. ITS has no LKID.
How the unit behaves with LKID 0 is untested.

## Open-data build ([`minor_osm.py`](/src/index/minor_osm.py))
* `extract` makes one PBF pass: named highway ways, motorway_junction nodes, then the coordinates
  of the needed nodes. It writes `osm_cache.pkl` in about 6 s.
* `build` runs in about 2 s.
* ITS: named non-link roads that share a node. Both names must be G-NAF street names (93.5% of
  junction names are). Nodes of the same pair within 150 m are clustered. ARCD = the locality
  of the nearest G-NAF street point, preferring localities that hold both streets.
* FWY: motorway names and route refs with at least 5 ways. A ramp is a motorway_link/trunk_link
  chain leaving (EXIT) or joining (ENTRANCE) the freeway. The item is the G-NAF-named road (or
  freeway) at the far end, plus the junction `ref`. The point is the node on the freeway.
* `check OUTDIR` re-parses every file, rebuilds it from the parsed model (identical), and checks
  sorting and STID<SIDC, ARCD present in FMCDT, STIDs present in `sad_ids.tsv`, and points
  inside their meshes.

| file | disc WA | open-data build | content |
|---|---:|---:|---|
| FMCDT001 | 814,864 (national) | 72,100 | 1,710 WA localities |
| ARCSR001 | 32,770 | 72,564 | 1,282 meshes / 4,031 entries (disc: 526 / 1,872) |
| ITSSR001 | 1,527,758 | 1,318,040 | 94,096 pairs |
| ITSDT001 | 2,931,008 | 2,322,608 | 96,766 intersections (disc 122,116) |
| FWYSR001 | 16,944 | 26,288 | 19 freeways, 31 keys (disc 8 / 13) |
| FWYDT001 | 21,556 | 30,964 | 678 ramps (disc 521) |
