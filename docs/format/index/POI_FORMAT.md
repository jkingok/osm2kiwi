# POI index files (POIDT / POISR / ARGSR / ARSSR / ZNPOISRC)

Notes from decoding the 2010 Prado disc ([KIWI v1.22](https://kiwi-w.org/documents_eng.html), ch. 11 "DCTR" index data).
Tools: [`dctr_poi.py`](/src/index/dctr_poi.py) (generic reader/encoder), [`poi.py`](/src/index/poi.py) (decoder CLI), [`poi_write.py`](/src/index/poi_write.py)
(writer), [`poi_category_map.csv`](/src/index/poi_category_map.csv) (OSM tag -> disc genre code).
Everything is big-endian. **D** (offset) and **SWS** (size) values are 2-byte words.

## Common machinery (all files)

* **Management frame** (§11.3.1 / §11.4.1): `sig(4) G(4) X(4,SWS) off(4,D)` then G
  detailed records of X words. Signatures seen: `DFSR` (search), `DFSM` (mesh search),
  `DFSA` (zone search), `PINR` (POI data).
* **Detailed search record** (§11.3.1.2): 23 x 4-byte fields (decl, exp size/off,
  catdef size/addr, catdata size/addr, keyboard, parent size, option size, first-level
  size/#options/offset, first keyboard, matdef size/addr, mat size/addr, mat record size,
  mat record count, default POI serial, next frame size/addr), then the representation
  label (word MC: `size, 9 x offset(=10), len_words, text padded to even`), then the
  address declarations. Absent parts: size 0, addr `0xffffffff`.
* **Address declaration**: the `*_addr` field is a D offset *from the start of the
  detailed record* to `UL offset_words, UW name_words, "IDX\\POISR001.IDX"`.
  Offsets are absolute in the named file.
* **DCTF definition frame** (§11.5): `'DCTF','REAL',0,M` + M x 16-byte field defs. `DCSF`
  (type/count 0, addl = number of option fields) splits parent fields from option fields.
* **Record decoding rules** (verified by a byte-exact rebuild of all 117 867 POIDT001 records):
  * sub-byte types (UH, BF) pack MSB-first; any >=1-byte field realigns to a byte;
  * `VRBL` = count (of the type in the count slot) + data; `CH+UB` = byte length + chars;
    `BT+UH` (`CMP6`/`CMUL` addl) = nibble byte-count, pad nibble, bytes; `UH+UH` (`CMBD`,
    phone) = nibble digit count + BCD digits, padded with **0xF**; `MC+UB` = byte size + MC;
  * `STFG`/`SEFG` (UB x n): bit i (LSB first) = presence of the i-th following field;
  * records are padded to even length; `BFRL`/`NFRL` (FDRL) = size in words of the
    previous / this record; first record BFRL=0, **last record of a list NFRL=0**.
* **MC** (multilingual, 9 languages): `size(UB)`, 9 x offset(UB), strings `len(UB)+chars`,
  each length byte at `base + 2*offset + 1`; identical strings are shared. Slot 0 = short
  upper-case label (e.g. `RESTAUR'T`), slot 1 = English, slot 4 = Spanish ...
* **P6 coordinate** (48 bits): bit47 = South, bits 46..24 = latitude, bits 23..0 = longitude,
  both in 1/8 arc-second (lat = v/28800 deg). Bit 23 assumed = West (unused here).
  Same as the HANDOFF formula. Verified: Mandurah Forum -32.53639 115.74007, Mandurah
  Police -32.53760 115.74344, Peel Health Campus -32.53240 115.76316 (all correct).

## ZNPOISRC.IDX (DFSA / SRZN)
Zone table: options `SZCD` (zone 1..9) -> `NXFM` file name `IDX\POISR00n.IDX`.
ZONESEL: zone 1 = code 0x0bb9 = **WA** (2 NT, 3 SA, 4 QLD, 5 NSW+ACT, 6 VIC, 7 TAS, 8/9 NZ).
POI info serial (INDEXDAT POI mgmt record #) = 25 + zone, so WA = **26** (`POIG`).
In the WA-only INDEXDAT (SAD, ITS, FWY, POI) it is **4**. `poi_write.py --pinr` sets it,
and [`build_idx_wa.py`](/src/index/build_idx_wa.py) derives it from the INDEXDAT it writes. With `--ids sad_ids.tsv`, city ARCDs
come from sad_write's assignment (0x1e000000 + serial), which is the same as SAD, FMCDT and ITS.

## POIDT001.IDX (PINR, §11.4) - the POI records themselves
Header: `DPOI` record = decl, exp size 0, exp off -1, def size/addr, data size/addr,
max record words, record count (WA: 117 867). Data frame = chained variable records:

| field | type | notes |
|---|---|---|
| BFRL/NFRL | WD | prev/this record size (words) |
| ARCD | UL | area (suburb) code `0x1e0Xxxxx`; same value as the SRHA city `MXKY` |
| RLXY | VRBL BT+UH CMP6 | always 6 bytes = P6 position |
| NAME | CH+UB | upper-case Latin-1 display name |
| STFG | UB2 | presence bits for the 12 fields below |
| LVXY | UH | 0 (coordinate level) |
| MPSC | UB | never present |
| GLKI | UB | 0/1/2 - probably side-of-road / link info for LKID (open) |
| LKID | BT+UH CMUL | 4-byte road link id (always present on disc) |
| GDXY | BT+UH CMP6 | guide point - never present on disc |
| CTGY | UW+UB | genre codes list (normally one) |
| LGNO, YOMI, ZIPN, TELC | | never present |
| TELE | UH+UH CMBD | phone digits, e.g. `0895358000` |
| ADNM | CH+UB | street address `"318 PINJARRA ROAD"` |

Records are sorted by ARCD. Other files reference a POI by its **word offset from the
data-frame start** (`NXST` in POISR, `POIO` in ARSSR).

**Without link IDs:** the writer omits LKID (STFG bit clear) and GDXY by default;
`--lkid-zero` writes LKID=0 instead, `link_id` CSV column writes a real id. Untested on
the unit - if it insists on LKID, the routing sibling should supply nearest-link ids.

## ARGSR001.IDX (DFSR / SRAG) - nearby-genre menu
One category tree; parent `JPTB(empty) SFTO SFBO SELN`, options `BFRL NFRL KYCH KBTP STFG
NXKD NXFN NXST DSRA('SDME') CTGY CTG2 VOID NAME(MC)`. SFTO/SFBO/NXST are word offsets
from the category-data top. 8 top genres (NXKD=1 -> child node) with 44 leaves; leaf
`CTGY..CTG2` is a code range. VOID = `'10'` + a 16-bit number (icon/voice id? open).
No POI data inside -> reused unchanged by default; [`genre_write.py`](/src/index/genre_write.py) (build flag
`--own-genre-menu`) regenerates it from `genre_menu.csv` with own English names, and
`genre_write.py --proof` re-encodes the disc's decoded values byte-identical (4,948 B).
Writer notes: children follow the root node in option order; option chain BFRL/NFRL = previous/
own size in words; frame `parent_size` 7, `option_size` = largest option, `first_size` = root
node words; the file has no DCTR text header. NAME MC lists use the POISR layout (distinct
strings sorted by bytes, length bytes at odd positions) but the block incl. its size byte is
padded to an odd length, the size byte counting the pad. Tree (`poi.py genres`):

```
1000-1fff Restaurant      1f80 Restaurant
2000-2fff Shopping        2100-217f Shopping
4000-4fff Car             4480 Auto service, 4101 Parking garage, 4102 Parking lot,
                          4080 Petrol, 4280 Rental car
5000-5fff Hotel           5080 Hotel
6000-6fff Leisure         6300 Amusement park, 6a00 Casino, 6500 Cinema, 6180 Golf,
                          6b80 Marina, 6d80 Sport centre, 6600 Sports complex,
                          6e00 Tourist attraction, 6e80 Winery
7000-7fff Community       7380 Community centre, 7480 Court, 7400 Exhibition centre,
                          7200 Hospital, 7180 Library, 7300 Parks/Recreation, 7100 Police
8000-8fff Travel          8100 Airport, 8600 Ferry, 8700 Fwy service, 8080 Railway stn,
                          8780 Tourist info
9000-afff Others          a180 Bank, a780 Business facility, af80 City centre,
                          9380 Museum, 9300 Theatre, a700 University, a400 School
```
POIs carry the leaf's low code (0x7300, 0x1f80 ...).

## POISR001.IDX (DFSR) - name / city / category search, and why it is 167 MB
Top frame G=3 = the three POI menu entries: `SRMX` "POINT OF INTEREST" (name),
`SRHA` "CITY", `SRHG` "CATEGORY". Layout of the WA file (`poi.py summary`):

```
SRMX name trie+records        0.1 + 30.0 MB  389 407 records
SRHA city list                0.3 MB         3 925 city records -> frame A
SRHG category tree            0.01 MB        -> frame B
A  SRMX per-city tries        0.2 + 50.6 MB  686 392 records
A  SRHG per-city genre trees  2.2 MB         -> frame C
B  SRMX per-category tries    0.1 + 30.0 MB  389 407 records
B  SRHA per-category city lists 2.4 MB       -> frame C
C  SRMX per-(city,category) tries 0.3 + 50.6 MB 686 392 records
```

* **Keyword trie** (catdata, def `FNST FNCT FNLT SELN | KYCH NEXT NTSZ`): parent 13 B padded
  to 7 W, options 8 B (4 W); nodes laid out breadth-first; `NEXT` = word offset from the
  catdata top, `NTSZ` = child node size, `FNST` = word offset of the first record in the
  matching frame, `FNCT` = records under the node, `FNLT` ~ list rows (records minus group
  members/trailers; matches 90 % of nodes, exact rule open). A node is split by the next
  character while FNCT > 1024 and not all keys are equal; keys that end at the node stay
  only in the parent range. `build_trie` rebuilt the WA name trie from the disc's own
  records **identical in all 4 845 nodes** (FNST/FNCT/SELN/NEXT/NTSZ) except FNLT.
* **Matching record** (24-field def, STFG UB3): `ARCD FGFZ CTGY RLXY NXKD=3 NXFN=0
  NXST(POIDT woff) NXCT=1 KYCH NAME`. **KYCH is a word rotation of the name**
  (`"FOREST MOTEL KARRI"` for `KARRI FOREST MOTEL`): one record per word that starts with a
  letter/digit/`'`/`@` (tokens like `-` `&` are skipped). FGFZ bit7 = unrotated key, NAME
  then omitted; rotated keys carry NAME. FGFZ low bits 1..8 appear on some rotations
  (meaning open; writer uses 0). Records sorted by KYCH bytes.
* **Same-name groups** (`RP*` fields): header `RPLV=1 RPAT=0x8c RPCN=n RPST=words to
  trailer` (CTGY, KYCH, no position), n members `RPAT=0x08` with
  `NAME = "NAME\\street, SUBURB, REGION, WESTERN AUSTRALIA"` and the POI pointer, trailer
  `ARCD=ffffffff RPAT=0x48 RPSO=words back`. RPLN/RPNK/RPNF/RPNS/RPNC unused in WA.
  Disc rule (measured on the WA reference POISR, main trie): a group holds records with the
  same key and name, almost always one category (about 440 of 18,000 groups mix two);
  members are ordered by street name (house number ignored), then suburb (`S` order holds
  for all but about 100 groups). The trailer carries NAME only when the header does (the key
  is a word rotation). A second variant `0x9c/0x18/0x58` (about 1,400 groups) occurs only
  where all members show the same text; its meaning is unknown and we do not write it.
  Our writer: one group per (key, name, category, rotation flag), members sorted by
  (street without number, suburb, number, POI index).
* **City record** (SRHA): `MXSG='ARCD' MXKY=ARCD FGFZ KYCH STFG NXKD NXFN NXST [NAME] RLXY`.
  Names `"MANDURAH, PERTH, WESTERN AUSTRALIA"`, also indexed by comma-part rotations.
  Top level: NXKD [4,4] NXFN [1,2] NXST [root of the city trie in A.SRMX, root of the city
  genre tree in A.SRHG]; in B.SRHA one NXST -> C trie root.
* **Genre tree** (SRHG, def `JPTB SFTO SFBO SELN | BFRL NFRL KBTP MXSG MXKY MXK2 MXAB NAME
  STFG NXKD NXFN NXST NXSZ TPNM`): like ARGSR, `MXSG='CTGY'`, MXKY..MXK2 = code range,
  MXAB=0x20 on single-code leaves. Top genre: NXKD 1 -> child node (NXSZ = node size).
  Leaf: NXKD 4, NXFN 1/2 = record # in the next frame, NXST = trie root offset in that
  frame's catdata, NXSZ = that trie's size. Per-city trees list only genres present.

**Why so big:** every POI is stored as a full matching record (name, key, coords,
category, pointer; ~75 B) once *per name word* (x3.3: 389 407 records / 117 867 POIs) and
that keyword set is repeated in **4 indexes** (all, per category, per city, per
city+category); the city indexes count each POI also under its parent region
(PERTH etc., x1.76). 3.3 x (1 + 1 + 1.76 + 1.76) ~ 18 records per POI, ~1.4 kB/POI.
The tries themselves are tiny (<1 MB).

**What can be slimmed without changing the format:** (1) no word rotations - index
the full name only (`--slim`, ~55 % smaller; user must type the name from its first
word); (2) one city level only (suburb, no region parents) - the writer already does
this; (3) drop generated names such as "PARKING"/"TOILETS" (`--drop-generated`);
(4) fewer POIs. Dropping the CITY or CATEGORY menu branch (G=2 top frame) would remove
~2/3 but changes the menu; untested on the unit.

## ARSSR001.IDX (DFSM / SRME) - nearby search by mesh (all zones in one file)
* Mesh trie (catdata, `FNST FNCT SELN | KYME NXKD NXFN NXST NXSZ`, 5 W + 5 W): root keyed
  by SMEN byte 3, then byte 2; NXKD 1 = child node, NXKD 2 = range of mesh records
  (NXST/FNST = word offset in the mesh list, NXSZ = words).
* Mesh list (`SMEN SMEL NXKD=4 NXFN=1 NXST`, 10 B): SMEN = Morton number (lat index in even
  bits, lon index in odd bits) of 32" meshes (1/112.5 deg) counted from **lat -50.0,
  lon 106.25** (fitted from data, consistent everywhere; should come from INDEXDAT volume
  coverage), low 2*SMEL bits zero; SMEL = integration level (WA mostly 5 = 0.284 deg square,
  denser areas 0..4). NXST -> node in the SRAR frame.
* SRAR frame (`DFSR`, next): per-mesh node `SELN` + options `CTGY CTG2 FNST FNCT` (one per
  genre code, sorted), records `CTGY RLXY POIG POIO` (14 B): POIG = POI serial (26 = WA
  POIDT001), POIO = word offset into that POIDT data frame. WA has 120 369 refs.

## Writer ([`poi_write.py`](/src/index/poi_write.py))
Builds POIDT/POISR/ARSSR for one zone with the full disc structure (all 3 menus, frames
A/B/C, groups, rotations) from the opendata `pois.csv`; cities = nearest G-NAF locality
(`localities.csv`), name `"SUBURB, WESTERN AUSTRALIA"`, ARCD = `0x1e01xxxx` own index.
All 11 DCTF definition frames are byte-identical to the disc's; frame headers have the
same record sizes and address positions; POIDT001 re-packs byte-identical from its
decoded records. `poi.py verify` walks every trie/list/mesh and checks pointers.
All meshes are written at SMEL 5.

Sizes (MB):

| set | POIs | POIDT | POISR | ARSSR | total |
|---|---|---|---|---|---|
| disc WA (zone 1) | 117 867 | 8.28 | 166.8 | ~1.7 of 19.6 (all zones) | ~177 |
| OSM WA full | 53 814 | 2.20 | 36.4 | 0.85 | 39.5 |
| OSM WA, no generated names | 37 919 | 1.72 | 31.4 | 0.62 | 33.8 |
| OSM WA `--slim` | 53 814 | 2.20 | 16.4 | 0.85 | 19.5 |
| OSM WA `--slim --drop-generated` | 37 919 | 1.72 | 11.4 | 0.62 | 13.8 |
| Mandurah bbox | 946 | 0.04 | 0.63 | 0.01 | 0.7 |

## Open questions
1. FNLT exact rule (writer: list rows); FGFZ low bits; ARGSR `VOID`; `MXAB` 0x20; `GLKI`/`LVXY`.
2. Does the unit accept POIs without LKID (or LKID 0)? Does it need same-name groups?
3. ARCD must agree with the area-code search (ARCSR*) and the address theme - the writer's
   ARCD values are synthetic; align with the address sibling.
4. INDEXDAT POI-info management record #26 (and the volume records) probably store sizes /
   counts / coverage of these files - must be regenerated by the integrator.
5. ARSSR001 is shared by all zones; a WA-only build keeps only POIG 26. Is SMEL < 5 needed
   for dense areas (writer uses 5 only)? Mesh origin should be read from INDEXDAT.
6. ZNPOISRC still lists zones 2..9 - for a WA-only disc the zone theme should trim it.
