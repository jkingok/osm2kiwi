# The work folder

The repo holds code, docs and small metadata only. Everything else lives in one work folder outside git, found by
the scripts through `KIWI_WORK` (default: the folder that holds the `kiwi-tools/` checkout). Clone the repo into it:

```
~/kiwi-work/                          the work folder ($KIWI_WORK)
  kiwi-tools/                         this repo (git clone)
  464210-2900 Aus 24 NZ 13.iso        your factory disc image (never shared)
  western-australia-261124.osm.pbf    OpenStreetMap extract (Geofabrik)
  g-naf_nov26_allstates_gda2020_psv_120.zip   G-NAF addresses (data.gov.au)
  rebuild_disc2/                      everything one build makes (routing/, osm/, display/, idx/, iso/)
  mock/<name>/                        nav mock previews (mock/latest = newest)
```

Scripts are run from the work folder, for example `kiwi-tools/pipelines/wa/build_all.sh pipelines/wa/discs/disc2.env`
([rebuild a map](/docs/guide/rebuild-a-map.md)) or `kiwi-tools/scripts/make_mock.sh ALLDATA NAME`
([preview](/docs/guide/preview.md)). Single tools run with uv from anywhere, for example
`uv run kiwi-tools/src/disc/iso_audit.py IMAGE.iso "464210-2900 Aus 24 NZ 13.iso"`.

## Rules
- Proprietary disc data (Denso/TomTom files, ISOs, extracted parcels, rendered tiles) never goes into git.
  [scripts/check_clean.sh](/scripts/check_clean.sh) refuses it; run it before every commit and push.
- Factory-derived transcriptions stay local (gitignored): `src/index/genre_menu.csv`, `src/index/zone_table.json`,
  `.spec_ch11.txt`, `layout*.json`; so do notes from the owner's manual (`docs/history/MANUAL_NOTES.md`) and the
  mock page written from them (`src/preview/mock/nav_mock.html`).
- Keep the image of every burned disc and every input [DISC_LOG.md](/docs/DISC_LOG.md) cites.
