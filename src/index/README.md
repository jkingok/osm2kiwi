# National build (Australia disc): [`src/index/build_idx.py`](/src/index/build_idx.py)

Every Australian zone of the disc manifest gets real data: 1 WA, 2 NT, 3 SA, 4 QLD, 5 NSW+ACT
(+ Jervis Bay), 6 VIC, 7 TAS. NZ zones 8/9 are empty frame files. The layout is always the
factory one: INDEXDAT has 8 volumes + 34 POI-info records and comes out byte-identical to the
disc's, ZONESEL/ZN* are disc copies, and DESL is 5. [`build_idx_wa.py`](/src/index/build_idx_wa.py) is unchanged; wa_full
and wa_full_9zone stay byte-identical.

Inputs (`$PRADO`): `australia-261127.osm.pbf`, `build/au/link_ids.tsv` (national, 2,665,202
routable links, sha256 599d65b0...), and the G-NAF allstates zip. Run every step from `$PRADO`. Each step
is its own process, so memory peaks at one zone (about 2.3 GB on the 3 GB VM).

    W=kiwi-tools
    for st in WA NT SA QLD NSW ACT VIC TAS OT; do       # NSW/VIC --parts 2, QLD 4 (memory)
      python3 $W/opendata/gnaf_extract.py --state $st --parts 2 --out idx_build/au/opendata/$st; done
    python3 $W/opendata/osm_poi_extract.py --osm australia-261127.osm.pbf --out idx_build/au/osm
    python3 $W/idx/minor_osm.py extract australia-261127.osm.pbf idx_build/au/osm/osm_cache.pkl
    python3 $W/idx/au_split.py grid                     # G-NAF state grid (0.02 deg)
    for z in 1 2 3 4 5 6 7; do python3 $W/idx/au_split.py gnaf --zone $z; done
    python3 $W/idx/au_split.py pois; python3 $W/idx/au_split.py cache
    python3 $W/idx/link_snap.py --pbf australia-261127.osm.pbf --link-ids build/au/link_ids.tsv \
        --opendata idx_build/au/zones/z001/opendata --out idx_build/au/links \
        --geom idx_build/au/links/link_geom.npz --geometry-only --rebuild   # "(ends,n_pts) mismatches: 0"
    for z in 1 2 3 4 5 6 7; do Z=idx_build/au/zones/z00$z; python3 $W/idx/link_snap.py \
        --pbf australia-261127.osm.pbf --link-ids build/au/link_ids.tsv --opendata $Z/opendata \
        --out $Z/links --geom idx_build/au/links/link_geom.npz --subset --chunk 1000000; done
    python3 $W/idx/build_idx.py all idx_build/au_set/au_full [--lkid-split postcode-parity]

`all` runs `ids` (per zone), `ids-merge`, `zone --part sad|minor|poi` (per zone), `finish`
and `validate`. Each step can also be run alone. `validate --zone N` runs the shared checks
plus zone N.

* **State of OSM points** (POIs, junction and freeway nodes) comes from a 0.02° grid of
  G-NAF street/locality points. A cell takes the majority state (tie: lowest code). Empty
  cells are filled by dilation (lowest code wins). The point must also lie inside its zone's
  INDEXDAT bbox, otherwise it is dropped (918 POIs dropped).
* **Other Territories:** Jervis Bay and Wreck Bay (inside zone 5's bbox) go to zone 5 as
  "..., JERVIS BAY TERRITORY". Christmas Island, Cocos and Norfolk Island are outside every
  zone bbox and are dropped (4,800 addresses).
* **Locality keys** are "NAME, STATE NAME" everywhere, so NSW/ACT names stay distinct in
  zone 5. ARCD = 0x1e000000 + FMCDT record offset (a pointer; see [INDEX_FORMAT.md](/docs/format/index/INDEX_FORMAT.md), "Area codes").
* **link_snap `--subset`** indexes only the links whose bbox meets the queries' extent
  grown by 0.005°. Any link within the snap radius is included, so the result is the same
  as indexing all links (WA check: identical). Without it, the national pieces do not fit
  in 3 GB. `--chunk` snaps addresses in blocks; its output is identical.
* **Freeways:** zones 2 and 7 have no FWY files on the disc. Their freeways are not written
  (TAS: 7 freeways / 265 ramps, NT: none).
* **Results 2026-11-29** (au_full, 732,143,654 B; every zone VALIDATE PASS), in bytes:
  zone 1 76,001,396, 2 9,217,876, 3 60,935,892, 4 149,407,634, 5 216,126,294,
  6 187,332,196, 7 24,620,702, NZ 4,072 each, shared (FMCDT, ARSSR, ARGSR, ZN*) 8,488,772.
  au_full_lkidsplit: 732,116,406 B.

# Building the WA index set (INDEXDAT.KWI + IDX/)

[`src/index/build_idx_wa.py`](/src/index/build_idx_wa.py) builds the complete clean-room Western Australia DCTR index set in one
command and then validates it. Format notes are in [`INDEX_FORMAT.md`](/docs/format/index/INDEX_FORMAT.md), [`SAD_FORMAT.md`](/docs/format/index/SAD_FORMAT.md),
[`POI_FORMAT.md`](/docs/format/index/POI_FORMAT.md) and [`MINOR_FORMAT.md`](/docs/format/index/MINOR_FORMAT.md).

## Run

    cd $KIWI_WORK/kiwi-tools
    python3 [src/index/build_idx_wa.py](/src/index/build_idx_wa.py) OUT                    # all of WA (about 40 s, validation about 60 s more)
    python3 [src/index/build_idx_wa.py](/src/index/build_idx_wa.py) OUT --slim             # POI name search without word rotations
    python3 [src/index/build_idx_wa.py](/src/index/build_idx_wa.py) OUT --mandurah         # test subset (bbox 115.68,-32.56,115.82,-32.40)
    python3 [src/index/build_idx_wa.py](/src/index/build_idx_wa.py) OUT --bbox W,S,E,N     # any subset
    python3 [src/index/build_idx_wa.py](/src/index/build_idx_wa.py) --validate OUT         # validation only

Other options:
* `--drop-generated`: drop generated POI names (PARKING, TOILETS, FUEL).
* `--span M`: merge house numbers within M metres into one SADDT point. The default is 30.
* `--no-links`: ignore the link_snap outputs, so every LKID is 0.
* `--no-side`: SAD side bits odd=A, even=B instead of the snapped side.
* `--poi-omit-lkid`: leave LKID out of unlinked POIs, instead of writing 0.
* `--origin LAT,LON`: move the mesh origin of both mesh-search volumes (see below).
* `--disc`, `--opendata`, `--links`, `--osm-cache`, `--pbf`: input locations.

### Inputs (the defaults are under `$KIWI_WORK`)
| input | made by |
|---|---|
| `idx_build/opendata/{addresses,streets,localities,pois}.csv` | [`src/opendata/gnaf_extract.py`](/src/opendata/gnaf_extract.py), [`src/opendata/osm_poi_extract.py`](/src/opendata/osm_poi_extract.py) |
| `idx_build/links/{addresses,streets,pois}_linked.csv`, `link_geom.npz` | [`src/index/link_snap.py`](/src/index/link_snap.py) (link IDs = routing-region [`osm_link_ids.py`](/src/routing/osm_link_ids.py)) |
| `idx_build/minor/osm_cache.pkl` | `src/index/minor_osm.py extract` (run automatically if it is missing) |
| reference disc `INDEXDAT.KWI`, `IDX/ZONESEL.IDX`, `IDX/ZN*SRC.IDX`, `IDX/ARGSR001.IDX` | format templates only |

The reference disc supplies only structure. INDEXDAT and the zone files are re-emitted for
zone 1 only, and the volume and POI-info records keep the disc's header fields, titles and
bboxes. ARGSR001 is the Denso 44-entry genre menu (8 genres and 36 leaves), which holds no
map content. By default it is copied unchanged, as the user decided. With `--own-genre-menu`
the build instead generates it with [`src/index/genre_write.py`](/src/index/genre_write.py) from the repo table
`src/index/genre_menu.csv`: the same tree shape, category codes, KBTP flags and icon ids (VOID,
references into the unit's graphics bank, which stays on the disc), but our own English names
in every language slot. The validator checks the menu (8 + 36, and codes/KBTP/icons equal to
`genre_menu.csv`) in both modes. No other disc content is read.

### `--factory-layout` (full 9-zone manifest)

Keeps the disc manifest instead of trimming it to WA: INDEXDAT with all 8 volumes and all
34 POI-info records in disc order (WA positions SAD 1, ITS 10, FWY 19, POI 26, used by every
in-file reference), ZONESEL/ZN*SRC with all 9 zones unchanged (default zone DESL = 5 as on
the disc), our WA files as zone 001, and the other 68 zone files the manifest names written
as `dctr.empty_frame_file()` of the disc file (headers/definitions only, 0 records, 208-802 B
each). With WA data the INDEXDAT.KWI comes out byte-identical to the disc's. The validator
detects the mode (more than 4 POI-info records) and checks it against the disc: record order and
positions, bboxes, zone files == disc, and every empty file parses with 0 records.

### `--lkid-split postcode-parity` (car test of LKID resolution, default off)
Writes the road link ID on some records only, so one disc tests both cases near home:
* **Addresses (SADDT):** points whose G-NAF postcode is odd get no link ID, even postcodes keep
  theirs (address-less streets: the streets.csv postcode). SADDT has no STFG presence bits, so
  LKID cannot be left out of one record: by default it is written as the null value, LKID 0
  (the same value an unlinked point gets). `--sad-lkid-absent empty` writes a zero-length VRBL
  instead (untested; the disc's points are always 24 B).
* **POIs (POIDT):** supermarkets (`shop=supermarket`) carry no LKID at all (STFG bit clear, as
  `--poi-omit-lkid`); fuel (`amenity=fuel`) and every other POI are unchanged.
* WA 9-zone (`wa_set/wa_full_9zone_lkidsplit`): SADDT 698,696 points = 369,502 with a real
  link ID, 304,971 dropped (odd postcode), 24,223 unlinked; POIDT 636 supermarkets without LKID,
  932 fuel (928 linked). Only SADDT001, POIDT001, POISR001 and ARSSR001 differ from wa_full_9zone.

## Outputs
`OUT` is laid out like the disc root:

| file | content |
|---|---|
| `INDEXDAT.KWI` | 8 volumes, plus 4 POI-info records in the order SADDT001=1, ITSDT001=2, FWYDT001=3, POIDT001=4. The management-frame sizes are recomputed from the written files. |
| `IDX/ZONESEL.IDX`, `IDX/ZN{SAD,ITS,FWY,POI,ARC}SRC.IDX` | WA only, default zone (DESL) 1 |
| `IDX/SADSR001.IDX`, `IDX/SADDT001.IDX` | street address search (G-NAF) |
| `IDX/ITSSR001.IDX`, `IDX/ITSDT001.IDX` | intersections (OSM junctions of G-NAF-named streets) |
| `IDX/FWYSR001.IDX`, `IDX/FWYDT001.IDX` | freeway entrances and exits (OSM) |
| `IDX/FMCDT001.IDX` | area-code dictionary: ARCD -> "LOCALITY, WESTERN AUSTRALIA" |
| `IDX/ARCSR001.IDX` | surrounding-city mesh search |
| `IDX/POIDT001.IDX`, `IDX/POISR001.IDX`, `IDX/ARSSR001.IDX` | POIs (OSM), name/city/category search, nearby mesh search (WA only) |
| `IDX/ARGSR001.IDX` | genre menu: disc copy (default) or generated from `genre_menu.csv` (`--own-genre-menu`) |
| `build/` | `sad_ids.tsv`, `build_info.txt`, `validate.txt`. These are not disc content, so do not copy them to the ISO. |

To master a disc, copy `INDEXDAT.KWI` and `IDX/` to the root of the disc tree.

### Integration rules the script enforces
* **POI-info positions** are read from the INDEXDAT that the script writes, and are not
  hard-coded. They are passed to SAD (SRT1 default POI), ITS/FWY (detail word @80), and POI
  (POISR default POI and ARSSR POIG). The disc value 26 is not used.
* **One ID space.** `sad_write` assigns ARCD = 0x1e000000 + SWS offset of the locality's FMCDT name
  record (the firmware dereferences it) and STID = street serial, and writes `build/sad_ids.tsv`. FMCDT, ARCSR, ITS, FWY and POI (city ARCD) all
  use this assignment.
* **Link IDs** come from link_snap and are used for SADDT points, address-less streets,
  POIDT and FWYDT ramps. FWY ramp points are snapped by the freeway name. The LKID is 0
  only where nothing was linked.
* **SAD side bits.** The side comes from the snap (L = side A, R = side B): FGSA 1 = odd A,
  2 = even A, 4 = odd B, 8 = even B. Each address range covers one side/parity run.
  Numbers without a snapped side fall back to odd A / even B.
* **SAD search keys** use the hyphen-aware rotation rule and the FGFZ rule of the previous
  key in sorted order. This matches 47,244 of the 47,262 disc names (`sad_write.py selftest`).
* **Mesh origin.** The ARCSR and ARSSR mesh numbers use the PID minimum of the INDEXDAT
  FMNC volume (ZNARCSRC) and the FMES volume (ARSSR001), which is -50.0, 106.25.
  `--bbox` never changes the INDEXDAT bboxes. `--origin` rewrites both volume minima and
  rebuilds the mesh numbering with the new origin.

## Validation (`--validate`, and automatically after a build)
The validator re-parses every file with the readers and runs these checks:
* INDEXDAT rebuilds byte-identically.
* Every filename referenced from INDEXDAT (volumes, POI-info records, the DFM2 extension) and
  from the ZN* lists exists.
* Every IDX file is referenced, and every top-level FNME names its own file.
* The management-frame sizes match the files.
* ZONESEL and ZN* list zone 1 only, and ZONESEL's DESL is 1 (WA).
* `sad.check` reports 0 errors.
* The FMCDT, ITS, ARCSR and FWY files rebuild byte-identically from their parsed models.
* `poi.verify` reports no errors.
* The PINR position in each file (SRT1, ITSSR and FWYSR @80, POISR, ARSSR POIG) equals the
  INDEXDAT position.
* STIDs in SADSR equal those in sad_ids.tsv, and ITS STIDs are a subset of them.
* Every ARCD resolves in FMCDT: SAD cities and ranges, ITS, ARCSR, FWY, POIDT and POISR cities.
* ARCSR points lie in their own mesh.
* Link IDs fall within 1..371,588.

The validator also reports LKID coverage, side-bit counts and ARSSR mesh levels.

## Sizes (WA 2026 data)
| set | total |
|---|---:|
| reference disc, IDX + INDEXDAT (AU + NZ, 9 zones) | 2,289,482,062 B (2.29 GB) |
| full WA, default | 77,018,940 B (77.0 MB): SAD 33.4, POISR 36.4, POIDT 2.5, ITS 3.6, ARSSR 0.85 MB |
| full WA, `--slim` | 56,986,604 B (57.0 MB): POISR 16.4 MB |
| Mandurah subset | 1,993,688 B (2.0 MB) |

## Untested on the head unit
* **LKID acceptance.** Real link IDs follow the OSM link numbering of the routing build
  (`build/link_ids.tsv`). They only make sense if the disc's ALLDATA/REGION use the same
  numbering. Behaviour with LKID 0 (unlinked rows, or `--no-links`) and with a missing LKID
  (`--poi-omit-lkid`) is unknown.
* **Dropped zones.** INDEXDAT has 4 POI-info records instead of 34, and ZONESEL/ZN* list only
  zone 1. The unit may skip the zone menu. If it misbehaves, the fallback is to keep all 9 zones
  with `dctr.empty_frame_file()` versions ([INDEX_FORMAT.md](/docs/format/index/INDEX_FORMAT.md), open question 1).
* **ARSSR mesh levels.** All meshes are written at SMEL 5. The disc uses levels 0-4 in dense
  areas, and whether the unit needs those is open.
* **Side A/B orientation.** It is unknown whether A really means left of the link direction,
  and whether one street/locality may carry ranges with all four side/parity bits.
* **Single zone and bbox subsets.** A `--bbox` build keeps the WA-wide INDEXDAT bboxes, so the
  unit sees WA coverage with data only in the subset.
* **FWY/ITS coverage.** It differs from the 2010 disc (19 freeways and 678 ramps, against 8 and 521).
