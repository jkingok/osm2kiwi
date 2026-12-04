# The work folder

The repo holds code, docs and small metadata only. Everything else lives in one work folder outside git, found by
the scripts through `KIWI_WORK` (default: the folder that holds the `kiwi-tools/` checkout). Clone the repo into it:

```
$KIWI_WORK/
  kiwi-tools/            this repo
  464210-2900 Aus 24 NZ 13.iso   your own factory disc (source of the disc structure; never shared)
  ALLDATA.KWI, REGION.KWI, IDX/, COVERAGE/, ...   files extracted from it (or links to data/factory_disc/)
  australia-*.osm.pbf, g-naf_*.zip, ot_loc_gda2020.zip, opendata/   open-data downloads (see src/opendata/README.md)
  build/                 display data, ALLDATA builds, disc images (build/au = full Australia)
  idx_build/             search-index (POI/address) builds
  mock/<DISC>/           nav mock bundles: index.html + tiles/ (+ pois/), mock/latest -> newest
  isos/burned, isos/candidate, isos/factory   disc images by status
```

Scripts are run from the work folder, e.g. `bash kiwi-tools/scripts/build_wa_disc.sh 2` or
`bash kiwi-tools/scripts/make_mock.sh build/au/disc5d/ALLDATA.KWI AU_R26_V04_disc5d` (then open
`http://127.0.0.1:8765/mock/latest/` with `python3 -m http.server 8765` running in the work folder).

## Rules
- Proprietary disc data (Denso/TomTom files, ISOs, extracted parcels, rendered tiles) never goes into git.
  [scripts/check_clean.sh](/scripts/check_clean.sh) refuses it; run it before every commit and push.
- Factory-derived transcriptions stay local (gitignored): `src/index/genre_menu.csv`, `src/index/zone_table.json`,
  `.spec_ch11.txt`, `layout*.json`; so do notes from the owner's manual (`docs/history/MANUAL_NOTES.md`) and the
  mock page written from them (`src/preview/mock/nav_mock.html`).
- Keep the image of every burned disc and every input [DISC_LOG.md](/docs/DISC_LOG.md) cites.
