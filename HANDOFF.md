# Prado KIWI nav — project handoff (2026-11-27 snapshot)

## Mission
Open pipeline **OSM → KIWI nav disc** for a 2010 Toyota Prado Kakadu (Denso
factory DVD nav), region Lakelands/Mandurah WA. **Clean-room & shareable (ODbL):** every
street/background from open data, ZERO TomTom content. Disc *structure* is format/geographic
fact (every owner has it); only map *content* must be open. Scope: one car (Denso, AFAU:2.3D),
one language (English/Latin-1), one region, then broaden.

## Environment
- Python 3 with Pillow and numpy, `pycdlib` for ISO writing, `pdftotext` for the spec. Runs on macOS and Linux
  (see [repro/REPRODUCE.md](/repro/REPRODUCE.md) for a pinned toolchain).
- Render oracle: KIWI Format Explorer (KFE, a Windows tool), run in any Windows VM.
- Inputs and outputs live outside the repo in a work folder (`$KIWI_WORK`): your own factory disc image
  (`464210-2900 Aus 24 NZ 13.iso`, 5.1 GB, R24/V13) and its extracted files, OSM/G-NAF downloads and every build
  product. Layout: [docs/WORK_FOLDER.md](/docs/WORK_FOLDER.md).

## Format knowledge (hard-won, validated)
- **DSA addressing**: 4-byte, SA(3 bytes)×2048 + LScount(byte3 &0x3f)×32 = absolute byte offset.
  Logical sector = 32 B, sector = 2048 B. Format KIWI01-06-00.
- **Parcel** = Main Map Data Frame: 124-B Main Map Distribution Header (LL Reference PID @ off 2,
  frame-mgmt records at fm_start → road/background/name sub-frames; 0xffff = null frame) → Road
  frame → Background frame → Name frame → pad. [`kiwi_parcel.py`](/kiwi_parcel.py) round-trips byte-identical.
- **Georef (EXACT, no fitting)**: parcel grid 0–4096 = a 1/32° lon × 1/48° lat mesh cell.
  SX=(1/32)/4096, SY=(1/48)/4096. lon = LL_PID_lon + gx·SX, lat = LL_PID_lat + gy·SY (axis-aligned,
  y up). LL PID decode: south=w0&0x8000; lat_sec=((w0&0x7fff)<<5)|(w1>>11); lat_eighth=(w1>>8)&7;
  lat=±(lat_sec+lat_eighth/8)/3600 (lon likewise, west=w0&0x8000).
- **Management hierarchy**: Data Volume (0, 2048 B; Level Mgmt Info @492; coverage @456) → Mgmt
  Header Table (@2048; Rec1 Parcel→@0x2000, Rec2 REGION.KWI, Rec3 INDEXDAT.KWI). Parcel Data Mgmt
  Dist Header @0x2000 (hdr size @0, lvl-rec size @20, count @26, coverage edges 3-B @8/11/14/17) →
  **7 Level Mgmt Records** (170 B @ +30; scale flags @4..23, blockset off @36) → Block Set Mgmt
  recs (10 B) → Block Mgmt recs (6 B DSA) → Parcel Mgmt Info → Main Map Parcel list [DSA:4][size:2].
- **7 levels / scale ladder** (level 0 finest): 1/5k·10k·20k (L0, street), 40k/80k, 160k/320k,
  640k/1.28M, 2.56M/5.12M, 10.24M/20.48M, 1/40.96M (L6, continent). Parcel extent ×4 per level up.
- **Road MultiLink**: header [mgmt(size SWS<<16|hdr_sws), node_info, shp_sws, addl, alt, pas] then
  Shape Info [flag:u2][x:u2][y:u2]×shp_pts then Node Records 8 B ×node_info. **CRITICAL: KFE needs
  node_info == shape-point count (one node record per vertex)** — fewer nodes → KFE reads node bytes
  as coords → roads fan to (0,0). Node attr = [type:2][xDC:4][xML:12][xNode:9] (crossing refs;
  invalid = 0xf/0xfff/0x1ff). These crossing refs are the in-parcel routing graph.
- **Background (§7.3)**: Dist Header [size SWS][32× element mgmt (off SWS, size SWS)]. Element unit:
  [num types][type unit hdrs (off SWS, shape<<12|count)][graphics recs]. Graphics record: [size SWS]
  [scale_flags<<11|ncoords][type code][flags: name@12,aux@11,penup@10, mult-const n@0..2] [name?]
  [aux?] [startX 0x1fff][startY] then ncoords×(int8 Δx, int8 Δy)×2^n. **Type codes (validated):
  buildings=0x7018 slot13 (yellow), parks/vegetation=0x7300 slot0 (green), water=0x0121 slot2 (blue).**
- **REGION.KWI** (1.37 GB): route-planning region frame — LEGIBLE, not obfuscated (earlier "garbage"
  was parsing it as a Data Volume; it's a mgmt file). @0: 130-B header; @54: 4 route-planning level
  recs (16 B, lvl bytes 0x20/18/10/08) + 0 terminator; rest = region→link/node graph.
- **IDX/**: POI (POIDT/POISR) + street-address (SADDT/SADSR) + area/freeway/intersection indexes,
  zoned 001–009. The POI/address FORMAT exists on-disc; refill with OSM POIs + G-NAF addresses.
- **COVERAGE/**: firmware variants TOYOTA~1/2 × DO_RO + SB_TUR × day/night BMPs (350×200 4/8bpp,
  700×400 8bpp). Watermark each with its path on first burn to learn which pair the car loads.
- **Generalization**: TomTom runs ~3.4 vertices/link; raw OSM 8.3 (2.5×). Douglas-Peucker eps≈6
  (~5.7 m) reproduces TomTom density. 16 Mandurah parcels simplified = ~109–128 KB total → a suburb
  is tens of KB, a whole state fits a single layer easily.

## Licensing (shareable build)
- OSM = ODbL (share-alike: released DB must be ODbL). G-NAF addresses + Geoscape localities =
  CC-BY 4.0 (attribution). Use **GDA2020** (aligns with OSM's WGS84; GDA94 is ~1.8 m off). Ship
  under ODbL with a credits file naming OSM + G-NAF + Geoscape.

## Proven / done (KFE-confirmed where noted)
- Writer engine [`kiwi_parcel.py`](/kiwi_parcel.py) (byte-identical round-trip; tolerant of null frames).
- Clean-room OSM roads render in KFE (cr1→cr3); georef validated vs disc geometry (~72 m, now exact mesh).
- Full backgrounds: buildings (yellow)/parks (green)/water (blue), correct type codes, KFE-confirmed.
- 16 level-0 Mandurah parcels enumerated (1/32°×1/48° grid); multi-parcel build stitches seamlessly.
- DVD backbone decoded; REGION.KWI shown legible; ISO read ([`iso_read.py`](/iso_read.py)) + write (pycdlib UDF-bridge).
- Fan bug fixed (per-vertex nodes). `ALLDATA.KWI` built with Mandurah coverage bounds + version strings.
- Checkpoint ISO via substitution ([`iso_sub.py`](/iso_sub.py)); shrunken from-scratch ISO via pycdlib (599 MB, display files only).

## Tools (kiwi-tools repo)
[`kiwi_parcel.py`](/kiwi_parcel.py) (parcel engine), [`kiwi_background.py`](/kiwi_background.py) (§7.3 OSM-polygon encoder), [`iso_read.py`](/iso_read.py)
(ISO9660 reader), [`iso_sub.py`](/iso_sub.py) (in-place ISO substitution), [`kiwi.ksy`](/kiwi.ksy) (Kaitai), [build_mp.sh](/build_mp.sh) /
[customize_osm.py](/customize_osm.py) (OSM prep). Docs: [STATUS.md](/STATUS.md), [PIPELINE.md](/PIPELINE.md), [ROUTING.md](/ROUTING.md), [DISPLAY_CLASS_MAP.md](/DISPLAY_CLASS_MAP.md).

## Outstanding plan (ranked)
1. **Fix the all-levels parcel walker** — current per-level block-set range mapping mislabels levels
   (everything falls under one). Needed to enumerate Mandurah parcels at levels 1–6.
2. **Build levels 1–6** with the generalization budget (coarser = arterials only, more DP, no buildings).
3. **Trim** — compact-rebuild ALLDATA (and later REGION/IDX) to Mandurah-only → the real single-layer
   enabler (ALLDATA already fits; REGION 1.37 GB + IDX 1.5 GB are the single-layer blockers).
4. **Routing** — decode REGION region→link/node graph; wire in-parcel crossing-refs from OSM shared
   nodes; build Mandurah route-planning net; validate by driveway route test (no driving needed).
   osm2mp --routing already yields a routable network from our OSM.
5. **From-scratch compact ISO** (pycdlib UDF-bridge; confirm car/KFE accept it) → retire substitution.
6. **POI/address layer** — G-NAF (addresses+geocodes) + OSM POIs into /IDX SAD*/POI* format.
7. **Background encoder = own buildings/water/coastline** → fully drop KFE from the critical path.
8. **Multi-disc REGION diff** (user acquiring older/other-region discs) — confirm nothing is obfuscated.
