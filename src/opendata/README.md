# opendata — open address & POI inputs for KIWI search (Western Australia)

Scripts that turn **open** data into clean, normalised CSVs for the KIWI
nav-disc POI / address search build. No proprietary data is used.
Coverage is **all of WA**; Mandurah stays the test area and is flagged in every
output so the test subset can be cut with a simple filter.

Generated data is large and lives **outside the repo** in `$KIWI_WORK/idx_build/opendata/`.

| file | rows (Nov 2026 run) | Mandurah test area |
|---|---|---|
| `addresses.csv` | 1,623,245 | 60,796 `mandurah_area=1` (57,926 `in_mandurah_bbox=1`) |
| `streets.csv` | 89,847 (65,173 with addresses + 24,674 address-less) | 2,682 |
| `localities.csv` | 1,635 | 20 (17 whole + ERSKINE, FURNISSDALE, KERALUP partly in bbox) |
| `pois.csv` | 53,827 | 946 `in_mandurah_bbox=1` |

Mandurah test bbox (from [`build_mp.sh`](/src/legacy/build_mp.sh)): `115.68,-32.56,115.82,-32.40`.
`mandurah_area` = geocode in bbox **or** locality whose G-NAF locality point is in
the bbox (whole suburb kept): BARRAGUP, COODANUP, DUDLEY PARK, GOLDEN BAY,
GREENFIELDS, HALLS HEAD, KARNUP, LAKELANDS, MADORA BAY, MANDURAH, MEADOW SPRINGS,
PARKLANDS, SAN REMO, SECRET HARBOUR, SILVER SANDS, SINGLETON, STAKE HILL.

## Re-run

```sh
cd $KIWI_WORK/kiwi-tools/opendata
python3 gnaf_extract.py        # ~30 s, ~1.5 GB RAM -> addresses/streets/localities.csv
python3 osm_poi_extract.py     # ~10 s (3 procs)    -> pois.csv
# options: gnaf_extract.py --mandurah-only --aliases --bbox ... --zip ... --out ...
#          osm_poi_extract.py --osm lakelands.osm (any .osm XML or .pbf) --procs N
```

Inputs (in `$KIWI_WORK`): `g-naf_nov26_allstates_gda2020_psv_120.zip` (streamed
with `zipfile`, never extracted), `western-australia-261124.osm.pbf` (Geofabrik).
Each run writes `gnaf_extract.log` / `osm_poi_extract.log` next to the CSVs.
Only stdlib + numpy + protobuf are needed: pyosmium is not installable on the build
VM (PyPI blocked), so [`osm_pbf.py`](/src/opendata/osm_pbf.py) is a small PBF reader built on the installed
protobuf (upb) package. `ot_loc_gda2020.zip` was not used: it only holds the
Other Territories (Christmas/Cocos/Norfolk/Jervis Bay), no WA polygons.

## Text normalisation ([`kiwi_text.py`](/src/opendata/kiwi_text.py))
All text columns are UPPERCASE, whitespace-collapsed and ISO-8859-1 safe (the
disc encoding). Typographic quotes/dashes are mapped to ASCII, other non-Latin-1
characters are NFKD-transliterated or dropped. The address/street/locality CSVs
are written in Latin-1; `pois.csv` is UTF-8 only because `name_raw` keeps the
original OSM name; every other column in it is Latin-1 safe.

## Schemas

**addresses.csv** — principal (`ALIAS_PRINCIPAL=P`), non-retired WA addresses with a
default geocode (`ADDRESS_DEFAULT_GEOCODE`). Sorted locality, street, number.
`gnaf_pid, number_first_prefix, number_first, number_first_suffix, number_last,
number_last_suffix, flat_type (UNIT…), flat_number, level ("LEVEL 2"), lot_number,
building_name, street_name, street_type (STREET), street_type_abbrev (ST),
street_suffix (NORTH…), locality_name, postcode, state, lat, lon (GDA2020, 7 dp),
geocode_type, principal (P/A), in_mandurah_bbox, mandurah_area`

**streets.csv** — one row per (street_name, street_type, suffix, locality, postcode).
`street_name, street_type, street_type_abbrev, street_suffix, locality_name, postcode,
min_number, max_number, address_count, lat, lon, coord_source, street_locality_pid,
in_mandurah_bbox, mandurah_area`. `coord_source` = `street_locality_point` (G-NAF),
`address_centroid` (1,153, no street point) or `locality_point` (3,719 address-less
streets without a street point). Address-less street localities (e.g.
MANDJOOGOORDAP DRIVE, many MANDURAH ROAD segments) have `address_count=0` and empty
min/max; their postcode is the locality's most common address postcode.

**localities.csv** — `locality_name, postcode, lat, lon (G-NAF locality point),
address_count, street_count, coord_source, locality_pid, in_mandurah_bbox,
mandurah_whole_locality`.

**pois.csv** — `osm_type, osm_id, name, name_raw, name_generated, category_key,
category_value, category, lat, lon, brand, phone, website, opening_hours,
addr_housenumber, addr_street, addr_suburb, addr_postcode, in_mandurah_bbox`.
Nodes use their coordinate, ways/relations the vertex mean. Coarse `category` comes
from `CATEGORY_TABLE` in [`osm_poi_extract.py`](/src/opendata/osm_poi_extract.py) (fuel, food, parking, hospital,
medical, pharmacy, school, police, shopping, supermarket, shopping centre,
accommodation, attraction, ATM/bank, car service, place of worship, toilets, …).
Named features only, except unnamed fuel/parking/toilets, which get `FUEL` (or the
brand), `PARKING`, `TOILETS` with `name_generated=1`. Same name+category within
~50 m (node + building outline) is de-duplicated.

## Data-quality notes (Nov 2026 run)
- 41,263 addresses have no house number (lot-only / descriptive); kept with `lot_number`.
- 63,496 alias addresses skipped (use `--aliases`); no retired rows in this release.
- WA `LOCALITY.PRIMARY_POSTCODE` is blank; postcodes come from address rows.
  495 address-less streets are in localities with no addresses, so they have no postcode.
- No non-ASCII text in G-NAF WA; 156 OSM names needed transliteration (’ – “ etc.).
- OSM brand spelling varies (`7 ELEVEN` vs `7-ELEVEN`); 13,684 generated `PARKING`
  rows. Filter on `name_generated` if they are not wanted.
- Partial suburbs in the bbox: ERSKINE, FURNISSDALE, KERALUP (locality point outside
  the bbox), so only their in-bbox addresses have `mandurah_area=1`.

## Licensing
- **G-NAF** © Geoscape Australia, licensed under **CC BY 4.0** (Open G-NAF End User
  Licence Agreement). Attribution is required; see [`CREDITS.txt`](/src/opendata/CREDITS.txt).
- **OpenStreetMap** data © OpenStreetMap contributors, **ODbL 1.0**
  (https://www.openstreetmap.org/copyright). `pois.csv` is a derived database and
  stays under ODbL (share-alike applies to the derived database, not to the disc as
  a produced work); attribution required.
- Coordinates: G-NAF is **GDA2020**. OSM is WGS84, which matches GDA2020 to well
  under a metre for navigation purposes (GDA94 differs by about 1.8 m in WA). No datum
  shift is applied.
