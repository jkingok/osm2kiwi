#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.13"
# dependencies = []
# ///
"""
kiwi_links.py — human-readable helpers for values parsed via kiwi.ksy.

Kaitai's expression language can't portably format floats into strings, so the
clickable map URLs and real calendar dates live here, on top of the generated
parser. All functions take the plain decimal/int values the .ksy already exposes
(pid.lat_deg, pid.lon_deg, mid.date_days_since_1997, etc.).

    from kiwi_links import gmaps_point, osm_point, osm_bbox, days1997_to_date
    # dv = parsed data_volume
    print(gmaps_point(dv.system_specific_id.ident.office.lat_deg,
                      dv.system_specific_id.ident.office.lon_deg))   # -> Kariya, JP
    print(osm_bbox(dv.coverage_ll.lat_deg, dv.coverage_ll.lon_deg,
                   dv.coverage_ur.lat_deg, dv.coverage_ur.lon_deg))  # AU[+NZ] box
    print(days1997_to_date(dv.system_specific_id.ident.date_days_since_1997))
"""
import os, sys, pathlib  # noqa: E401  kiwi-tools path bootstrap: makes every src/<area>/ importable, sets KIWI_WORK
_REPO = next(p for p in pathlib.Path(__file__).resolve().parents if (p / "pyproject.toml").is_file())
sys.path[:0] = [str(d) for d in sorted((_REPO / "src").iterdir()) if d.is_dir() and str(d) not in sys.path]
os.environ.setdefault("KIWI_WORK", str(_REPO.parent))  # work folder: inputs and outputs live outside the repo

from datetime import date, timedelta

KIWI_EPOCH = date(1997, 1, 1)   # day 0 per spec 1.2.14


def days1997_to_date(days):
    """KIWI date counter (days since 1997-01-01) -> datetime.date (leap-correct)."""
    return KIWI_EPOCH + timedelta(days=int(days))


def gmaps_point(lat, lon):
    """Google Maps pin at a decimal lat/lon."""
    return f"https://www.google.com/maps?q={lat:.6f},{lon:.6f}"


def osm_point(lat, lon, zoom=17):
    """OpenStreetMap marker at a decimal lat/lon."""
    return (f"https://www.openstreetmap.org/?mlat={lat:.6f}&mlon={lon:.6f}"
            f"#map={zoom}/{lat:.6f}/{lon:.6f}")


def osm_bbox(ll_lat, ll_lon, ur_lat, ur_lon):
    """OpenStreetMap view of a bounding box (lower-left + upper-right corners)."""
    min_lat, max_lat = sorted((ll_lat, ur_lat))
    min_lon, max_lon = sorted((ll_lon, ur_lon))
    return (f"https://www.openstreetmap.org/?minlon={min_lon:.6f}"
            f"&minlat={min_lat:.6f}&maxlon={max_lon:.6f}"
            f"&maxlat={max_lat:.6f}&box=yes")


def gmaps_bbox(ll_lat, ll_lon, ur_lat, ur_lon):
    """Google Maps centred on a bounding box's midpoint."""
    return gmaps_point((ll_lat + ur_lat) / 2.0, (ll_lon + ur_lon) / 2.0)


def parcel_grid_to_latlon(x, y, ref_lat, ref_lon, span_lat_deg, span_lon_deg,
                          grid=4096):
    """
    Convert a parcel-local grid coordinate (0..grid-1) to decimal lat/lon.

    ref_lat/ref_lon = the parcel's lower-left reference PID in degrees;
    span_*_deg = the parcel's extent in degrees on each axis (coverage / parcel
    count at that level). y is latitude (north), x is longitude (east).
    """
    lon = ref_lon + (x / grid) * span_lon_deg
    lat = ref_lat + (y / grid) * span_lat_deg
    return lat, lon


if __name__ == "__main__":
    # self-test with the Denso HQ coordinate the office PID should decode to
    print("date day 0     :", days1997_to_date(0))          # 1997-01-01
    print("Kariya pin     :", gmaps_point(34.98, 137.00))
    print("AU+NZ bbox (ex):", osm_bbox(-44.0, 112.0, -34.0, 179.0))
