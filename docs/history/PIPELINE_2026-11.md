# Prado KIWI pipeline — fresh maps → burnable DVD

End-to-end workflow to rebuild the nav disc from current open data. One car (Denso/Prado,
AFAU:2.3D), one region (Mandurah/Lakelands WA), clean-room (OSM/open-data content only).

## 0. Inputs (open data, shareable)
- **Roads/POIs:** OpenStreetMap — Geofabrik WA extract `western-australia-latest.osm.pbf`
  (https://download.geofabrik.de/australia-oceania/australia/western-australia.html). ODbL.
- **Addresses:** G-NAF (data.gov.au) — open EULA ~CC-BY 4.0, has lat/lon geocodes.
- **Localities:** Geoscape Administrative Boundaries (Suburb/Locality) — CC-BY 4.0.
- **Reference discs:** drop original/other ISOs in this folder; [`iso_read.py`](/src/core/iso_read.py) reads them.

## 1. Clip & customise OSM        [build_mp.sh, [customize_osm.py](/src/legacy/customize_osm.py)]
  osmium extract -b <bbox> WA.pbf -o lakelands.osm.pbf; osmium cat -> lakelands.osm
  python3 [customize_osm.py](/src/legacy/customize_osm.py) lakelands.osm   # renames / local edits as code
  (osm2mp --routing lakelands.osm > lakelands.mp  # routable network, for routing tier)

## 2. Georef (EXACT mesh — no fitting)
  Parcel grid = 1/32° lon × 1/48° lat; SX=(1/32)/4096, SY=(1/48)/4096.
  Per parcel: lon = LL_PID_lon + gx*SX, lat = LL_PID_lat + gy*SY (axis-aligned, y up).
  LL PID read from each parcel's Main Map Distribution Header (offset 2).

## 3. Enumerate parcels           [hierarchy walk]
  ALLDATA: Data Volume(0) -> Mgmt Header Table(2048) Rec1 -> parcel mgmt @0x2000
  -> 7 Level Mgmt Records (170B @ +30) -> per level off_bsmr -> block-set recs (10B)
  -> block mgmt table -> block recs (6B, DSA) -> Parcel Mgmt Info -> parcel list [DSA:4][size:2].
  Level 0 (finest, hdr 0x0020) = 16 urban parcels. -> /tmp/level0_full.json

## 4. Build clean-room parcels    [kiwi_parcel.py engine]
  Per parcel: clip OSM drivable roads to grid box (Cohen-Sutherland), build from-scratch
  MultiLinks (14B hdr, shape [flag][x][y], 8B node records). Road Dist Header, 1+ display
  classes per [DISPLAY_CLASS_MAP.md](/docs/format/DISPLAY_CLASS_MAP.md). Reuse skeleton (dist header + frame-mgmt). 
  [TODO backgrounds: §7.3 Background Data Frame from OSM landuse/water/buildings — in progress]
  [TODO names: sorted name records + node name-offsets]
  [TODO addresses/POIs: /IDX SADDT/SADSR + POIDT/POISR from G-NAF + OSM]

## 5. Relocate & repoint
  Append each rebuilt parcel at file end; repoint its parcel-mgmt entry [DSA:4][size:2]
  (abs DSA = SA*2048 + LSc*32). Fix 8-neighbour adjacency DSAs for burn correctness
  (order: upper, upper-right, right, lower-right, lower, lower-left, left, upper-left).

## 6. Routing [FUTURE]
  REGION.KWI = region/route-planning frame (legible, 4 levels). Decode region->link/node
  graph; encode OSM topology (osm2mp output). Validate by driveway route test.

## 7. Construct burnable ISO       [iso_sub.py]
  python3 [iso_sub.py](/src/disc/iso_sub.py) ORIG.iso test.iso /ALLDATA.KWI ALLDATA_new.KWI [/REGION.KWI REGION_new ...]
  In-place extent substitution (replacement padded to original length; no metadata edits).
  Replacement must be <= original extent (ALLDATA extent = 1.12GB, ample headroom).
  Burn test.iso to DVD+R DL. Plan a route from the driveway (no driving needed).

## Scripts (kiwi-tools repo)
  [iso_read.py](/src/core/iso_read.py)        ISO9660 reader (no deps)
  [iso_sub.py](/src/disc/iso_sub.py)         in-place ISO substitution -> burnable test ISO
  [kiwi_parcel.py](/src/core/kiwi_parcel.py)     parcel (de)serializer / layout engine
  [kiwi.ksy](/docs/format/kaitai/kiwi.ksy)           Kaitai spec (web IDE)
  [DISPLAY_CLASS_MAP.md](/docs/format/DISPLAY_CLASS_MAP.md) / [ROUTING.md](/docs/format/ROUTING.md) / [STATUS.md](/docs/history/STATUS.md) / [DVD Structure.md](/docs/format/DVD_STRUCTURE.md)   specs
  [build_mp.sh](/src/legacy/build_mp.sh), [customize_osm.py](/src/legacy/customize_osm.py)   OSM->mp prep

## Status
DONE: writer engine, clean-room roads (KFE-validated), exact georef, 16-parcel enumeration,
multi-parcel build (seamless stitch), DVD backbone, REGION.KWI legibility, ISO read+construct.
NEXT: background encoder (§7.3), names, G-NAF addresses + OSM POIs (/IDX), routing graph.

## IDX: search indexes (INDEXDAT.KWI + /IDX)   [src/index/build_idx_wa.py, see [src/index/README.md](/src/index/README.md)]
  python3 [src/index/build_idx_wa.py](/src/index/build_idx_wa.py) OUT [--slim] [--mandurah | --bbox W,S,E,N]
  Inputs: G-NAF + OSM CSVs (opendata/), link IDs ([src/index/link_snap.py](/src/index/link_snap.py)), OSM cache ([minor_osm.py](/src/index/minor_osm.py)).
  Output: OUT/INDEXDAT.KWI + OUT/IDX/*.IDX (18 files, WA zone 1 only), validated on every build.
  Copy INDEXDAT.KWI and IDX/ to the disc root. Do not copy OUT/build/.
  Sizes: full WA 77.0 MB, --slim 57.0 MB, Mandurah 2.0 MB (disc AU+NZ 2.29 GB).
  Untested on the unit: LKID acceptance, single-zone INDEXDAT/ZONESEL, ARSSR level-5-only meshes.
