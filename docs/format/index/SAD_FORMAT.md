# Street address search (SAD): ZNSADSRC / SADSRnnn / SADDTnnn

These are [KIWI v1.22](https://kiwi-w.org/documents_eng.html) ch.11 "DCTR" index files, with the AU 2.30 extensions. The tools are
[`dctr_sad.py`](/src/index/dctr_sad.py) (a generic DCTF codec), [`sad.py`](/src/index/sad.py) (the reader and checker) and [`sad_write.py`](/src/index/sad_write.py)
(the writer and self-test). All integers are big-endian. **D** is an offset in 2-byte words
(SWS) and **SWS** is a size in 2-byte words. Every structure below has been checked
against the disc. `sad_write.py selftest` re-encodes the disc's records and headers,
and every one comes out byte-identical (0 of ~65k differ). `sad.py check` passes on the
disc's SADSR001.

## Zone files
* Zone 001 is **WA**. This comes from the content (Mandurah, Carnarvon, "…, WESTERN AUSTRALIA"),
  and from the INDEXDAT PINR coverage of SADDT001, which spans 35.12S–14.08S, 113.09E–129.0E.
  Zone 002 is NT. Zones 001–009 are states and territories.
* `ZNSADSRC.IDX`: a `DFSA` header, then one `SRZN` record ("SEARCH ZONE"), then a category
  table: `SELN.LG` = number of zones, and one option per zone
  `SZCD.UL | DCFN.UB | NXKD.UH NXFN.UH | NXST.LG | NXFM.CH16 ('IDX\SADSRnnn.IDX')`.
  SZCD is 1..9, the file number. `build_znsadsrc()` rebuilds the disc file byte-identically.
* INDEXDAT.KWI refers to `IDX\ZNSADSRC.IDX` (volume record `DSRC/FSAD/FNME`). It also has
  one PINR/`PKSA` record per SADDTnnn, holding a coverage PID box (§11.A.2.1.3).

## Common rules (DCTF definitions, §11.5)
* A definition record is `[app 4][descriptor 4][type 2][count 2 | count-type 2][addl 4]`.
* Fields of one byte or more are byte-aligned. UH/UQ/BF are packed MSB-first and padded to
  the next byte. For example, `NXKD.UH NXFN.UH` share one byte, and in `STAD.VRBL.BT.UH` the
  length sits in the high nibble of a padding byte, followed by the bytes.
* VRBL: the count-type (UB/UH) is the length prefix. For CH/BT the length is in bytes.
  For UL it is a count of items.
* **STFG** (storage flag, UB×n): bit *i*, counted **LSB-first** within each byte, says
  whether the *i*-th field after STFG is present. The spec (§11.5.10/§11.A.1.7.1) says
  MSB-first, but the disc is LSB-first.
* FDRL `BFRL/NFRL.UB` hold the SWS size of the previous record and of this record. Records
  are padded to an even length. **The last record of a list has NFRL = 0.**
* FNME address: a D value, counted from the top of the SRSZ record, points to the entry
  `[LG offset SWS from file top][UW name len SWS = 8]['IDX\SADSR001.IDX']`.
* Representation label (ML): `[size][9× D=10][len SWS][text, padded to even]`.
* Category frame (§11.A.1.1/§11.5.6, def `FNST.OFST.LG FNCT.UL FNLT.UL SELN.UB | DCSF(addl=3) |
  KYCH.UB NEXT.OFST.LG NTSZ.UW`):
  * The parent record is 13 B, padded to 14. Each of the SELN options is 7 B, padded to 8.
  * FNST is the SWS offset of the first matching record in the matching-data frame.
    FNCT is the number of matching records. FNLT is the number of distinct STIDs.
  * NEXT and NTSZ give the SWS offset and size of the child table, counted from the top of
    the category frame. Tables are laid out breadth-first.
  * This is a per-character keyboard trie. It includes ' ', '-', ''' and '.'. A node is
    split while FNCT > ~1024: on the disc, the largest leaf is 1021 and the smallest split
    node is 1058.

## SADSRnnn.IDX layout (WA disc offsets)
| off | frame |
|---|---|
| 0x0 | `DFSR` G=2, rec 0x77 SWS. SRSZ#1 `SRMX` "STREET ADDRESS", KBA2. SRSZ#2 `SRHA` "CITY" |
| 0x1ec/0x27c/0x3ec/0x581c | SRMX catdef / matchdef / catdata / matchdata (99,404 recs) |
| 0x404bdc… | SRHA catdef / matchdef / catdata / matchdata (3,894 localities) |
| 0x44d6e8 | `DFSR` `SRMX` "STREET ADDRESS / CITY": per-locality street lists (SRHA.next) |
| 0xab9eec | `DFSR` `SRT1` "ADDRESS RANGE", KBST, no category, default POI 1 (SRMX.next of both) |
| 0x105dac0 | `DFSR` `SRAL`: same-name list. Used only by the RP fields of a single record ('1') |

SRSZ (§11.A.2.2.1.2) is a 92-byte fixed part, then the ML label, then FNME entries in the
order catdef, catdata, matchdef, matchdata, next. An absent frame has size 0 and address
0xffffffff. `match_rec_size` is the maximum record size in SWS.

### SRMX street match record
`BFRL NFRL FGFZ.UB STFG.UB×3 | STID.UL NXKD/NXFN.UH NXST.LG NXCT.UL KYCH.VRBL.CH(UB) LGNO NAME.VRBL.CH
RPLV RPAT.BF8 RPCN RPLN RPST RPSO RPNK/RPNF RPNS RPNC`
* Each street name has one primary record (`FGFZ` bit 0x80, KYCH = the full name, no NAME,
  STFG 3f0000). It also has one record per rotation that starts at each later word, e.g.
  `KYCH '1 ROAD MILL NO'`, `NAME 'MILL NO 1 ROAD'`, STFG bf0000. The records are sorted by
  KYCH in ASCII order.
* `FGFZ & 0x7f` is the longest common prefix of KYCH with the street's other rotations.
  For example, AVERY AVENUE → 3 and BALLA ROAD BALLA → 6. This is inferred from data.
* **Writer rule (adopted from the FWY decode):** the keys are the name plus one rotation at every
  word start, where words are separated by ' ' or '-' (`name[i:] + ' ' + name[:i-1]`), and
  FGFZ = 0x80 for the primary | the common-prefix length with the previous key of the same name in
  sorted order. This matches 47,244 of the 47,262 disc names, where the old space-only/max-lcp rule matched 43,445
  (`sad_write.py selftest` prints the count).
* STIDs are serials in alphabetical order of the primary name. NXKD=5, NXFN=1.
  NXST/NXCT give the SWS offset and count of the street's SRT1 range records. Ranges are
  sorted by STID, then ARCD.
* The street type is spelled out in full (ROAD, DRIVE). The suffix is spelled out too
  (EAST). Text is upper-case ASCII. The `CMCH` addl appears to be plain text.

### SRHA city (locality) record
`BFRL NFRL MXSG.SG='ARCD' MXKY.UL(=ARCD) FGFZ KYCH STFG.UB | NXKD/NXFN NXST LGNO NAME RLXY.VRBL.BT(UH,6)`
* KYCH is `'MANDURAH, PERTH, WESTERN AUSTRALIA'`. The disc also has keys for the
  sub-localities of a regional city: `'ALBANY, WESTERN AUSTRALIA, BAYONET HEAD'` with NAME
  `'BAYONET HEAD, ALBANY, …'`.
* NXKD=4, NXFN=1. NXST is the SWS offset of the locality's root category table in the
  per-locality frame. RLXY is the locality's centre.
* **ARCD** = `0x1e000000 | serial`. The serial is a locality number in alphabetical
  order, with gaps, and the numbering spans all states (NT uses 0x1e too).
  ARCD connects localities to ranges.

### Per-locality frame (DFSR "STREET ADDRESS / CITY")
This frame uses the same definitions as SRMX. Each locality has its own trie, and its own
FDRL chain of street records, which ends with NFRL 0. Each record's NXST/NXCT selects only
the ranges of that street in that locality.

### SRT1 address range record (12 SWS)
`BFRL NFRL POIO.OFST.LG POIC.UW FGSA.UB STAD.VRBL.BT(UH)=8 ARCD.VRBL.UL(UB)=1 STFG.UB | ZIPN PRFX`
* POIO/POIC give the SWS offset and count of the points in the SADDT data frame.
* STAD holds two UL values: the start and end number in the direction of travel. All 0xff
  means no numbers.
* FGSA is the OR of its points' flags. On the disc, ZIPN and PRFX are never present (STFG 00).
* There is one range per (street, locality, side/parity run).

## SADDTnnn.IDX
The file is `PINR` (G=1, rec 0x28 SWS), then the `DPOI` record:
`[exp 0][ffffffff][def size][def D][data size][data D][rec max][count]` followed by 2 FNME
entries. Then the DCTF (at 0x60), then the data (at 0xd0). Each point is a fixed 24 B record:
`BFRL NFRL FGSA.UB | 0x80 STAD(8: first.UL last.UL) | 0x60 RLXY(6) | 0x40 LKID(4)`
* **RLXY 'P6'** is 3 bytes of latitude followed by 3 bytes of longitude, in 1/8 arc-second
  units. Bit 23 is the sign (S/W). Example: `8c4c1a 32655c` → −28.0186, 114.6786.
  Verified on MANDJOOGOORDAP DRIVE (−32.5140, 115.7552) and SMART STREET Mandurah
  (3–13 odd at −32.5334, 115.7198).
* **STAD 'CMST'** holds house numbers as plain integers (max 60668 for rural numbers),
  with no letter suffixes. The pair is (first, last) of the numbers the point covers.
  0xffffffff×2 means the street has no numbers (21,882 points), and then there is one
  point per locality.
* **FGSA** bits: 1 = odd on side A, 2 = even on side A, 4 = odd on side B, 8 = even on
  side B (checked against number parity). 0x80 marks exactly one point per range at most,
  and seems to be the **representative point** of the street in that locality. Its count,
  75k, matches the number of street/locality pairs.
* **LKID** is a 4-byte road link id, 0x1a9340–0x4686a4 on the disc, and is never 0 or
  0xffffffff. This probably refers to the ALLDATA/REGION link numbering, and is a
  **dependency on the routing work**. The writer writes `--lkid-null` (default 0) unless
  the CSV has an `lkid` column. How the head unit behaves with LKID 0 is untested.

## Writer (`sad_write.py build`)
The writer reads the G-NAF CSV. For each (street, locality) it keeps one coordinate per
house number (the mean over units), splits the numbers by parity (odd → FGSA 1, even → 8),
and merges runs within `--span` m into points. Streets in streets.csv that have no numbers
get a 0xff point. The writer then builds all of the frames above. SRAL/RP fields are not
used.

A minimal valid file has:
* the main DFSR with both SRMX and SRHA, each with catdef, catdata, matchdef, matchdata
  and next
* the per-locality DFSR
* the SRT1 DFSR
* the PINR/DPOI file

A 3-address file is 3.1 kB SADSR plus 280 B SADDT. The writer also emits a single-zone
ZNSADSRC.

| build | SADSR | SADDT | total |
|---|---|---|---|
| Disc, WA zone 001 (2010 data; 47k streets, 246k ranges, 313k points) | 17.2 MB | 7.5 MB | 24.8 MB |
| G-NAF, all WA, span 30 m (53k streets, 1,710 localities, 139k ranges, 696k points) | 15.9 MB | 16.7 MB | 32.6 MB |
| G-NAF, all WA, span 60 m / 100 m | 15.9 MB | 11.7 / 9.0 MB | 27.7 / 24.9 MB |
| G-NAF, Mandurah bbox 115.68,−32.56,115.82,−32.40, span 30 m (25.9k points; disc has 9.2k there) | 0.51 MB | 0.62 MB | 1.1 MB |

A full-WA build takes about 17 s.

## Open questions
1. LKID: which link numbering it uses, and how the head unit behaves with 0. This needs the
   routing thread's link IDs (see the writer's `lkid` column).
2. The meaning of FGSA 0x80 (representative point?) and of the side A/B orientation. The
   writer puts odd numbers on A (bit 1) and even numbers on B (bit 8), as on Smart St.
3. The meaning of FGFZ low bits is inferred. The RP/SRAL mechanism (used only by STID 1,
   '1') is not reproduced.
4. Whether the head unit needs the region part of the locality key ("…, PERTH, …"), and
   how it presents the "ALBANY, …, SUBURB" sub-locality keys. The writer emits only
   "LOCALITY, WESTERN AUSTRALIA".
5. The ~1024 split threshold is inferred. Whether leaf size limits matter to the firmware
   is unknown.
6. With only zone 001, ZONESEL, INDEXDAT's PINR records for SADDT002–009 and ZNSADSRC must
   agree. The zones thread owns this. Not tested on hardware.

## Link IDs
[`src/index/link_snap.py`](/src/index/link_snap.py) gives each address, POI and street a shared KIWI link ID, for the
writers' optional `lkid`/`link_id` column. The IDs come from the rule in [`osm_link_ids.py`](/src/routing/osm_link_ids.py)
on branch routing-region: one ID per routable OSM way segment between junctions, ways in
`way_id` order, numbered from 1. The script rebuilds the segment geometry from the .pbf
with [`src/opendata/osm_pbf.py`](/src/opendata/osm_pbf.py) and checks it row by row against `build/link_ids.tsv`. On
western-australia-261124 all 371,588 links match, with 0 mismatches.

    python3 [src/index/link_snap.py](/src/index/link_snap.py) --pbf western-australia-261124.osm.pbf \
        --link-ids build/link_ids.tsv --opendata idx_build/opendata --out idx_build/links

The script writes `addresses_linked.csv`, `pois_linked.csv` and `streets_linked.csv` to
`idx_build/links/`. Each file has the input columns plus `link_id`, `snap_dist_m`,
`name_match` and `side`. The streets file also has `link_source`. A run takes about 35 s.

* `name_match=1` means the nearest link whose OSM name or alt_name matches the street
  within 250 m. Both names are normalized first: uppercase, punctuation removed, and
  ST/STREET, RD/ROAD, N/NORTH and so on unified. `name_match=0` means the nearest link of
  any name within 100 m (250 m for POIs). A blank means no link was found.
* `side` is L or R relative to the link's digitizing direction (from_node → to_node). On
  Smart St, Mandurah, odd numbers fall on L and even numbers on R, which fits the writer's
  odd = A and even = B.
* For streets, `link_source=addr` means the link that most of the street's name-matched
  addresses use. `snap` means the street-locality point was snapped instead.
* For all of WA, 93.8% of addresses are name-matched, 2.8% use the fallback and 3.4% have
  no link. In Mandurah the figures are 95.0%, 4.2% and 0.8%.
