# Where the national build reads the factory disc

The national build ([pipelines/au/build_all.sh](/pipelines/au/build_all.sh)) needs the owner's factory disc for two
different things: the **grid** the map is built on, and the **factory content** the finished disc must carry. The
grid is read once, early, into a disc parameters folder ([disc_params.py](/src/disc/disc_params.py)); the content is
added only in the last stage, once per disc ([disc_bind.py](/src/disc/disc_bind.py)). This page lists every read and
where it now happens.

## Read once, as parameters (`params` stage)

| What | Read by | Why the build needs it |
|---|---|---|
| ALLDATA.KWI Data Volume, Management Header Table, parcel management frame, PMIs | [kiwi_levels.py](/src/core/kiwi_levels.py) `Alldata`, [kiwi_compact.py](/src/display/kiwi_compact.py) | level and block set layout, coverage edges, which slots hold a parcel, divided and integrated parcels |
| ALLDATA.KWI parcel headers (KIWI spec 7.1.1 fields 1-14) | [kiwi_build_levels.py](/src/display/kiwi_build_levels.py), [au_deintegrate.py](/pipelines/au/tools/au_deintegrate.py) | each new parcel starts from the header of the slot it fills |
| parcel geometry | [export_boxes_au.py](/pipelines/au/steps/export_boxes_au.py), [l5_roads.py](/src/display/l5_roads.py) | the boxes every level's content is cut to |
| INDEXDAT.KWI, IDX/ZONESEL.IDX, IDX/ARGSR001.IDX, IDX/ZN*SRC.IDX | [au_split.py](/src/index/au_split.py), [zone_table.py](/src/index/zone_table.py), [build_idx.py](/src/index/build_idx.py) | zone boxes, the zone layer, the index manifest; ARGSR001 and the NZ zones are carried over |
| COVERAGE/*.BMP | [gen_coverage_au.py](/pipelines/au/tools/gen_coverage_au.py) | picture header, palette and the colours the unit expects |

The parameters folder mirrors the disc's paths, so these steps read it exactly as they read files extracted from the
disc. Its `ALLDATA.KWI` is a sparse file of the factory file's size holding only the structures in the first two rows;
`disc_params.json` records where it came from (part number, volume id, sizes, the record table) and fingerprints of the
grid and headers, and `grid.json` lists every slot. A parcel's header is kept up to its declared header size, plus the
region list, so nothing of the parcel's map content is in the folder.

## Read per disc, at the end (`disc` and `release` stages)

| What | Read by | Why |
|---|---|---|
| ALLDATA.KWI Denso support records (records 4, 6, 7, 21, 27 of the Management Header Table and the graphics block after them) | [disc_bind.py](/src/disc/disc_bind.py) | the unit's own support data; copied after the common map, at the same place within a 2048-byte sector as on that disc, and the record table entries pointed at the copy |
| the disc's file system and every file not rebuilt (firmware, voice, symbols, `LOADING.KWI`, kept indexes) | [iso_build.py](/src/disc/iso_build.py) | the image is built from that disc's layout |
| the whole disc | [iso_audit.py](/src/disc/iso_audit.py), [preburn_check.py](/src/disc/preburn_check.py) | no factory map content left (`CLEAN`), structure checks against the disc it is for; the audit accepts that disc's own Denso records only where its tables show no map at or after record 4 and the image holds a byte-for-byte copy of them |
| the whole disc | [make_release.py](/pipelines/release/make_release.py) | the recipe of files to take or patch, made from the disc the downloader owns |

## The common map

`map` ends with `kiwi_compact.py --drop-tail`: an ALLDATA.KWI holding the Data Volume, the tables, the PMIs and our
parcels, and nothing after them. It is the same whichever disc finishes it, as long as the discs share the grid and
parcel headers (`disc_params.py compare`). Binding it with the disc the parameters came from gives the same bytes as
the earlier one-pass build; [selftest_disc_params.py](/src/disc/selftest_disc_params.py) checks that on synthetic
discs, and binding with two other synthetic editions.

What a bound map keeps from the common map, not from the disc: the Data Volume (its version text is ours; other
bytes that differ from the disc's are listed by `disc_bind.py`) and every record table entry other than the Denso
records.
