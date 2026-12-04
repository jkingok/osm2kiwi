# KIWI‑W Physical Storage Format — Reverse‑Engineering Map

**Target disc:** Toyota/Lexus AU/NZ navigation DVD, volume `464210-2900`
**Product version:** `ver.R24_V13` (Australia 24 / New Zealand 13, TomTom‑era data, 2017)
**KIWI physical format:** `KIWI01-06-00` (§5.1 item 4) — spec doc used here is **V1.22** (30 May 2000), a backward‑compatible superset (same major `01`; `bb` changes are additive into RESERVED space)
**Maker data‑format tag:** Denso `AFAU:2.3D, AGAU:2.3D` (System‑specific ID string — *not* the format version)
**Coordinate datum:** WGS84 (`METADATA.KWI → COOR::=WGS84`) — identical to OpenStreetMap, no reprojection
**Character set:** ISO 8859‑1 / Latin‑1 (`METADATA.KWI → CHCD::=ISO 8859-1`)

> Source: KIWI‑W Consortium, *Input for ISO Physical Storage Format*, V1.22 ([kiwi-w.org documents](https://kiwi-w.org/documents_eng.html); not redistributed here). This document maps the spec onto the bytes observed on the target disc. Page refs below are the spec's own `chapter‑page` numbers.

---

## 0. Cross‑cutting facts (the load‑bearing conclusions)

1. **No checksums anywhere in the map data format.** Across Chapters 1–7 (data volume, management headers, parcel chain, road/node/name/passage records) there is **no CRC, hash, or signature field**. The only software gate is the Media Version Number conformability check (§5.1 item 8), which the spec says is **evaded by a wildcard `*`**. Integrity is purely that the pointer/size chain stays self‑consistent. (The 32‑bit CRC noted by prior art is in `LOADING.KWI` firmware blocks only — not touched for map edits.)
2. **Addressing = sector addresses + sizes.** Internal pointers are `DSA`/`SA` 3‑byte sector addresses (sector = 2048 bytes on DVD) or `D` displacements, each paired with a size. Editing that changes a frame's size means propagating new address/size values up the chain; a **same‑size in‑place edit propagates nothing.**
3. **Coordinates are parcel‑local.** A road vertex is a 0–4095 X/Y inside its parcel's **4096 × 4096 grid**. The parcel's Lower‑Left Reference `PID` (absolute WGS84 lat/lon) + the Real‑length scale map the grid to the ground. Real lat/lon ⇄ parcel + local grid is a straightforward affine transform.
4. **Everything is tiled into a quadtree of parcels across levels 0–6.** A local‑area patch touches only the handful of parcels covering the driving area at the levels actually used — not the national grid.

---

## Existing tools — we only need to fill the road-editing gap

Two community tools (clublexus) already cover most of the pipeline, so our custom
work narrows to the one thing they can't do: **changing roads.**

- **"Map Converter"** (Toyota-branded) generates a new KIWI map from a source map
  and can: target our exact **System ID `AFAU:2.3D,AGAU:2.3D`**; load OpenStreetMap
  data (Polish `.mp`) to add **buildings + house numbers**; **trim by region (an
  `AUS` option → the NZ-removal / single-layer step, no parcel surgery needed)** or
  by coordinates; re-stamp date/version; set code page ISO 8859-1; insert
  REGION/VOICE data. Its trim screen shows the coverage box as
  N35°20'/S50°/E90°–E218° (E218° = 142°W) — an **exact match to our decoded
  coverage**, independently confirming the PID/coverage reverse-engineering.
- **"KIWI Format Explorer 3.0"** parses and *visually renders roads*, and does some
  manipulation — everything **except changing roads** (per the tool + a 2021 forum post).

**Consequences:**
- **Validator = KIWI Format Explorer**, not burned discs. Rule: edit → open in it →
  renders correctly = structurally valid; **if it can't show the data, don't burn.**
  Discs are only for the final in-car test.
- **Delegated to existing tools:** NZ removal (AUS trim), OSM building/house-number
  import, re-stamping, region/voice insertion, visualization.
- **Our remaining scope = road editing only:** rename a street, add a street (trap
  street / easter egg), edit road geometry. This is why we read §7.2 (road /
  MultiLink / node) and §7.4 (names) — reading in support of *writing roads*.

## 1. Data types (§1.2)

| Code | Name | Encoding |
|---|---|---|
| `N` | Natural number | unsigned, big‑endian; `0` = null |
| `I` | Integer | two's complement; `0` = null |
| `C` | 1‑byte string | byte sequence (JIS octet / ASCII) |
| `CC` | Meta‑dependent string | charset per metadata (here Latin‑1) |
| `B` | Bit field | bits packed into one field |
| `NZ` | Normalized | integer part of normalized value × n |
| `SA` | Sector address | 3‑byte sector addr + 6‑bit logical sector count |
| `BS` | Logical sector size | size in logical sectors |
| `D` | Displacement | 2‑byte (≤131068 B) or 4‑byte; max = null |
| `DSA` | Displacement sector addr | relative sector address from top of file/mgmt file |
| `SWS` | Short word size | size, 2‑byte unit |
| `LWS` | Long word size | size, 4‑byte unit (pad odd to 2‑byte boundary) |
| `PID` | Parcel ID | lat & lon, 2 words each (see below) |
| `MID` | Manufacturer ID | 12 bytes: PID(8)+floor(1)+resv(1)+date(2) |
| `BR` | Boundary | padding `0x0000` |
| `M` | Metadata | representation per metadata |

**PID (§1.2.13):** 2 words per axis. Word0 bit15 = N/S flag, bits14‑0 lat seconds; Word1 bits15‑11 lat seconds cont., bits10‑8 lat ⅛‑seconds, bits7‑0 expansion. Word2/3 = longitude (E/W flag). ~30 m per second, 3.75 m per ⅛‑second.

**MID (§1.2.14):** PID = maker office lat/lon (ITRF/WGS84); floor `I`; date `N` = days since 1997‑01‑01. All `0xFF` if system‑independent.
*Observed in `ALLDATA.KWI`:* offset 0 MID = Denso office PID + date `0x0166`; the following 52‑byte `C` string = `AFAU:2.3D,AGAU:2.3D`; offset 64 MID:C author = `denso`.

---

## 2. Data configuration on the medium (§2)

Files under ISO9660/UDF root. Management records live immediately under root:

| File | Role |
|---|---|
| `ALLDATA.KWI` | KIWI Data Management Frame (Data Volume + Management Header Table) |
| `METADATA.KWI` | Metafile (LANG, CHCD, COOR) |
| `SPEC.KWI` | Specification file (`SUPERMETA::=AFAU:2.3D, AGAU:2.3D`) |
| `LOADING.KWI` | Loading module management (firmware; separate "Loading" format) |

On this disc the management header table points main‑map/region/index data into separate files: `REGION.KWI` (route‑planning/region data, 1.37 GB), `INDEXDAT.KWI` + `IDX/` (address indices), plus static graphics (`GRA*`,`PCT*`), voice (`DICVCE*`) and `VIRTUAL*.DAT` padding.

DVD layout (§2.2): read‑in area → reference code → control data → ISO9660 root (`030000h`) → KIWI format file region.

---

## 5. All Data Management Frame (§5) — in `ALLDATA.KWI`

```
offset 0     : Data Volume            (2048 bytes)   §5.1
offset 2048  : Management Header Table (sequence)    §5.2
```

### 5.1 Data Volume (2048 B)
| off | len | type | item |
|---|---|---|---|
| 0 | 64 | MID:C | System‑specific Identification (→ `AFAU:2.3D,AGAU:2.3D`) |
| 64 | 64 | MID:C | Data author Identification (→ `denso`) |
| 128 | 32 | MID:C | System Identification |
| 160 | 64 | C | Format Version Number (`FORMAT VERSION KIWI01-06-00`) |
| 224 | 64 | C | Data Version Number (`DATA_VERSION_aa/bb/cc/dd`) |
| 288 | 128 | CC | Disk Title |
| 416 | 8 | B | Data Contents (word0: Main Map / Route Planning / Index bits) |
| 424 | 32 | C | Media Version Number (`Vaa.bb.cc`; `*` evades check) |
| 456 | 16 | — | Data Coverage (2× PID: LL + UR of coverage) |
| 472 | 2 | N | Logical Sector Size |
| 474 | 2 | N | Sector Size |
| 476 | 2 | B:B | Background Data Default (land/sea) |
| 478 | 14 | — | RESERVED |
| 492 | 256 | — | Level Management Information (§5.1.1) |
| 748 | 1300 | — | RESERVED |

### 5.2 Management Header Table (§5.2) — the master directory
Sequence of **Management Header Records**, 18 bytes each, unused slots = 0xFFFFFFFF. (Observed: uniform 18-byte stride through the first ~35 records; the spec's hint of a larger record 34 was not seen — verify before relying on records past ~#35.)

**Management Header Record** (18 B):
| off | len | type | item |
|---|---|---|---|
| 0 | 4 | DSA | Address of the Management Header |
| 4 | 2 | BS | Size of the Management Header |
| 6 | 12 | C | Management File Name (left‑justified, `00` pad; `00…` = none) |

Roles are **NOT fixed by index** on this disc (contrary to the spec's basic-part
numbering). Each record is *external* (DSA=0 + filename, data in that file) or
*internal* (DSA!=0 + empty name, data in ALLDATA); unused slots are 0xFFFFFFFF.
Observed on 464210-2900:

| # | kind | DSA | BS (sectors) | file / note |
|---|---|---|---|---|
| 1 | internal | 0x300 (768) | 773 | parcel data mgmt, in ALLDATA |
| 2 | external | 0 | 5 | `REGION.KWI` |
| 3 | external | 0 | 4 | `INDEXDAT.KWI` |
| 4 | internal | 0x04436B15 (?) | 2 | role unknown; DSA unit unresolved |
| 6 | internal | 0x04437036 (?) | 2 | role unknown |
| 7 | internal | 0x0444BE04 (?) | 11443 | ~23 MB; role unknown |
| 26 | external | 0 | 2 | `DICVCE56.KWI` (voice) |
| 31 | external | 0 | 1 | `PCT2MNG.KWI` (pictograph) |

All other slots in the first ~35 records are 0xFFFFFFFF (unused).

---

## 6. Parcel‑related Data Management Frame (§6)

Addressing chain to reach one parcel's data:

```
Management Header Record #1
  → Parcel Data Management Distribution Header (§6.1)
      → Level Management Record[level]            (§6.1.1, 40 B)
          → Block Set Management Record           (§6.1.2, 10 B)
              → Block Management Record            (§6.2.1)
                  → Parcel Management Information  (§6.3)
                      → Main Map Parcel Mgmt Record (§6.3.1.1)
                          → DSA + BS of the parcel's Main Map Data Frame  (Ch.7)
```

### 6.1 Parcel Data Management Distribution Header
Key fields: Header Size (SWS); File Name Designation flag; coverage edges (lat upper/lower, lon left/right, `B:N` 3 B each, ⅛‑second units); Size of Level/Block‑Set/Block Management Records; sequences of Level/Block‑Set/Block management records.

### 6.1.1 Level Management Record (40 B)
Per level (0–6): Level Management Header (level number, parcels integrated up / divided down); number of basic/extended frame mgmt records for main map and route guidance; 5× Display Scale Flags (`N`, scale denominator, `0xFFFFFFFF` = unused); counts of latitudinal/longitudinal block sets, blocks, parcels (value+1, limited to powers of two); divided‑parcel counts (types 1–3); Offset to Block Set Management Records (`D`); Node Record Size (`SWS`, 8 B basic); Expansion Field.

Grid math: parcels per block, blocks per block‑set, block‑sets per level — snake‑ordered from reference point (min lat/lon), longitude‑then‑latitude.

### 6.1.2 Block Set Management Record (10 B)
| off | len | type | item |
|---|---|---|---|
| 0 | 2 | I::N | Block Set Management Header (level number, block‑set number) |
| 2 | 4 | D | Offset to Block Management Table (`FFFF:FFFF` = none) |
| 6 | 4 | SWS | Size of Block Management Table (`0000` = none) |

### 6.2.1 Block Management Record → Reference Record of Parcel Mgmt Info
| off | len | type | item |
|---|---|---|---|
| 0 | 4 | DSA | Address of Parcel Management Information (`FFFF:FFFF` = none) |
| 4 | 2 | BS | Size of Parcel Management Information |
| 6 | 12 | C | File name of Parcel Management Information (optional) |

### 6.3 Parcel Management Information
Parcel Management Type (`:N:N`: parcels‑type number, list‑type number); Offset to Route Guidance Parcel Mgmt List (`D`); Main Map Parcel Mgmt List; Route Guidance Parcel Mgmt List.

### 6.3.1.1 Main Map Parcel Management Record
Variant by type number (0 / 1 / 2 / 100):
- **Type 0:** `DSA` First Address of Main Map Data Frame (4 B) + `BS` Size (2 B).
- **Type 1:** DSA + Size1 (whole) + Size2 (basic part).
- **Type 2:** DSA + Size1 (whole) + Size2 (road data only).
- **Type 100:** DSA + Size + 12‑B file name (parcel in a separate file).
`0xFFFFFFFF` address = no parcel. Divided parcels: DSA is an offset to divided‑parcel mgmt info; size = 0.

---

## 7. Main Map Data Frame (§7) — the parcel payload

### 7.1 Composition
```
Main Map Data Frame:
  Main Map Distribution Header   (§7.1.1)
  Main Map Basic Data Frame      (§7.1.3) = Road + Background + Name + AddlA + AddlB
  Main Map Extended Data Frame   (§7.1.4) = Infra‑link data
  Route Guidance Data Frame
```

### 7.1.1 Main Map Distribution Header (per parcel)
Header Size (SWS); **Lower Left Reference Parcel ID (PID)** = parcel origin; location code; divided/integrated identifier; practical management code (area no., infrastructure flags, suburb/city flag); **Data Source Flag** (height‑info flag, scale standard 1/100 or 1/10000, scale denominator); **Real‑length Data** X/Y (100‑folded metres per normalized LSB — the grid→metre scale); geomagnetic strength/declination; Offset+Size to Route Guidance Data Frame; region numbers for route planning; **sequences of Basic/Extended Data Frame Management Records** (`M`); **Adjacent Parcels Address Information** (up/UR/right/LR/down/LL/left/UL neighbour DSA+size); Extension.

### 7.1.3 Main Map Basic Data Frame
| # | type | frame |
|---|---|---|
| 1 | M | **Road Data Frame** (§7.2) |
| 2 | M | Background Data Frame (§7.3 — *not yet mapped*) |
| 3 | M | **Name Data Frame** (§7.4 container *not yet mapped*; record format below) |
| 4 | — | Additional Data A Frame |
| 5 | — | Additional Data B Frame |

Order determined by META.

---

### 7.2 Road Data Frame
```
Road Distribution Header   (§7.2.1)
Road Data List             (§7.2.2)
Passage Code Data Frame
Composite Node Data Frame
Expansion
```

#### 7.2.1 Road Distribution Header
| off | len | type | item |
|---|---|---|---|
| 0 | 2 | SWS | Header Size |
| 2 | 2 | N | Total Number of Intersections (`0xFFFF` invalid) |
| 4 | 1 | N | Number of Display Classes n (≤16) |
| 5 | 1 | N | Count of Additional Data m |
| 6 | 2 | I | Level of Route Planning Data for this parcel |
| 8 | B1 | — | Display Class Management Records (§7.2.1.1) |
| O1 | B2 | — | Additional Data Management Records |
| O2 | B3 | — | Expansion |

**Display Class Management Record (§7.2.1.1):** `D` Offset by Display Class (`FFFF` = none) + `B:N` Number of Polylines by Display Class (bits 11‑0, range 1‑4095). Records sorted ascending by display class (draw order).

#### 7.2.2 Road Data List → Display‑class‑classified Road Data (§7.2.2.1)
Per display class: Display Scale Flag (`B…`, flags 1‑5 + delete flags for node/link, additional node, altitude, passage regulation) + a sequence of **MultiLink Data Records**.

#### 7.2.2.1.1 MultiLink Data Record — one road segment/polyline
| # | type | sub‑frame |
|---|---|---|
| 1 | B0 | MultiLink Header |
| 2 | B1 | **MultiLink Shape Information** (geometry) |
| 3 | B2 | Link/Node Connection Information |
| 4 | B3 | Additional Node Information |
| 5 | B4 | Altitude Information |
| 6 | B5 | Passage Regulation Information |
| 7 | 8 | Temporal Information |
| 8 | B6 | Street Address Information |
| 9 | B7 | Expansion |

**MultiLink Header (§7.2.2.1.1.1):**
- *MultiLink Management Header* (4 B `B…`): delete flag, temporal flag, expansion flags, **MultiLink Size** (bits 27‑16, unit 2 B, 1‑4095), street‑address existence (bit15), **MultiLink Header Size** (bits 7‑0, unit 2 B, 1‑255).
- *Node Information Management Header* (2 B): **Number of Nodes** (bits 10‑0, 1‑511).
- *MultiLink Shape Info Mgmt Header*, *Additional Node Info Mgmt Header*, *Altitude*, *Passage Regulation* mgmt headers (each 2 B size).
- *MultiLink Attribute* (§7.2.2.1.1.1 (8)): Road Type Code (bits15‑12, see Ch.32), link ID flag, infra‑link flag, route‑number flag, toll flag, selected‑link flag, link‑ID‑diff‑omit flag, route‑planning correspondence flag, pseudo‑3D up/down, guidance flag, altitude flag; + MultiLink origin absolute link ID (`N` 4 B), end differential link ID (`N` 2 B), route numbers (alpha + numeric), route‑type guidance offset.

**MultiLink Shape Information (§7.2.2.1.1.2):** a sequence of **Link Shape Data**, one per node:

**Link Shape Data:**
| off | len | type | item |
|---|---|---|---|
| 0 | 2 | B:N:B:B:N | **Link Attribute** |
| 2 | 2 | N:N | **X‑axis Coordinate** |
| 4 | 2 | N:N | **Y‑axis Coordinate** |
| 6 | B1 | — | **Offset Coordinate Records** (intermediate points) |

- *Link Attribute:* validated‑one‑way (bit15), one‑way code (bits14‑13: none/fwd/bwd/two‑way‑prohibited), building‑planned (bit12), tunnel (bit11), bridge (bit10), **Number of intermediate points** (bits9‑0, 0‑1023).
- *X/Y Coordinate:* bits15‑13 = relative position in integrated parcel (0‑7); bits12‑0 = coordinate in **basic parcel (4096×4096)**. Integrated parcel max = 4096×8 = 32768.
- *Offset Coordinate Record* (per intermediate point): `I` X offset (1 B, −128..127) + `I` Y offset (1 B) — signed deltas from previous shape point, same unit as parcel coords.

#### 7.2.2.1.1.3 Node & Link Connection Information
Sequence of **Node Records** (one per node):
| off | len | type | item |
|---|---|---|---|
| 0 | 4 | N:B:B:N:N:N | Identical Node Information / Node Attribute |
| 4 | 2 | B… | Additional Node Information Change Flag |
| 6 | 2 | D | Offset to Additional Node Record |
| 8 | B1 | — | Expansion |

- *Node Attribute:* target node type (bits31‑30: intermediate/start/end), on‑boundary flag (bit29), open/close median (bit28), connected‑parcel position (bits27‑25), crossing MultiLink display class (bits24‑21), crossing MultiLink number (bits20‑9, 0‑4095), node number in crossing MultiLink (bits8‑0, 0‑511). This encodes how segments join at intersections.
- *Change Flag:* bit12 = **Street Name Information Flag**; bit11 = street address; bit10 = passage regulation; bit7 = guidance name data; bit5 = navigable; bit3 = signal; bits2‑0 = link type code; etc. These gate which optional fields exist in the Additional Node Record.

#### 7.2.2.1.1.4.1 Additional Node Record
| off | type | item |
|---|---|---|
| 0 | D | Link Shape Data Offset |
| O1 | N | Link ID Number Information |
| O2 | B… | Road Width/Lane Information |
| O3 | D | Intersection‑type Guidance Data Offset |
| O4 | D | **Street Name Data Offset** → Name Data Record |
| O5 | D | Street Address Data Offset |
| O6 | D | Passage Regulation Data Offset |
| O7 | N | Region Number |
| O8 | B1 | Navigable Link Distance Information |

Presence of each field is gated by the corresponding change‑flag bit.

#### Altitude (§7.2.2.1.1.5)
Altitude Information Record: `:N` size (sequential element points 1‑4094) + `:I` altitude value (bits13‑0, **offset +4096 m**, range −4096..+12287).

#### Passage Regulation (§7.2.2.1.1.6)
Counts of unconditional/conditional/grouped records; Passage Node Information (entry/exit identical node numbers + approach/exit direction flags); conditional records add a regulation‑ID‑flag + passage code (per Ch.9/Ch.10). This is the turn‑restriction model.

---

### Name Data Record format (road names) — the rename target
A road name string (pointed to by a node's Street Name Data Offset) is:

```
name-type = displayed-data-1 <DELIM> displayed-data-2 <DELIM> ...
```

- **Delimiter:** comma `0x2C` normally, but **TAB `0x09` for ISO‑8859 regions (incl. AU)** because names can contain commas.
- **Name types:** 1=Road Name, 2=Intersection Name, 3=Road Name Type‑pb (prefix), 4=Type‑sb (suffix), 5=Type‑psb (prefix+suffix), 6=EXIT No, 7=Route Number Display.
- Prefix/suffix encodings pad single chars to 2 bytes with `0x00` (e.g. `3=S` `00` `WESTERN AVE`).
- Text is Latin‑1.

**Rename recipe:** locate the Name Data Record for the target road (via the node's Street Name Data Offset), overwrite the `displayed-data` string. Same byte length → no pointer propagation. Shorter → pad; longer → propagate sizes up (Name frame size → basic data frame → parcel mgmt record BS → block/level/header).

**Add‑a‑street recipe:** build a MultiLink Data Record (header with node count + attribute: road type code, one‑way=none, not toll) + Link Shape Data nodes at target 4096‑grid coords (+ intermediate offset points for curves) + node records; optionally a Name Data Record + set the node's street‑name flag/offset. Append to the correct display‑class road list; increment that Display Class Management Record's polyline count and the Road Distribution Header's intersection/counts; propagate sizes up the chain.

---

## Desired features (scope)
- **Local‑area patch only** — edit/regenerate just the parcels covering the driving area (Mandurah/Lakelands), not AU/NZ.
- **Rename a street / add a trap street / easter‑egg POI** (Stage 1 — same‑size in‑place edits first).
- **Custom voice guidance** — inject replacement voice clips via `DICVCE56.KWI` (Management Header Record #26, Voice Data frame). Self‑contained leaf data, no geometry cross‑refs → a comparatively low‑risk injection target. *Voice frame format not yet mapped.*

## TODO / not yet mapped (add incrementally)
- §7.3 Background Data Frame (polygons: coastline, water, parks; POI/landmark symbols likely here) — **needed for POI easter eggs**
- Voice Data frame (`DICVCE*.KWI`, Mgmt Header Record #26) — **needed for custom voice**
- §7.4 Name Data Frame **container** (header + sequence of name records; the record *content* format is captured above)
- §7.2 Passage Code / Composite Node data frames (detail)
- Ch.8+ Route Guidance, Ch.9 Route Planning, Index data, Ch.12 route numbers, Ch.32 road/display class codes, Metadata spec, Graphics/Voice
- Confirm field offsets against disc bytes in the Kaitai Web IDE (spec is V1.22; disc is format 01‑06‑00 — treat any mismatching V1.22 field as a post‑1.06 addition / RESERVED on this disc)
