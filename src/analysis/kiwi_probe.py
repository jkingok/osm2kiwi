#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.13"
# dependencies = []
# ///
"""
kiwi_probe.py — dump the KIWI ALLDATA top-level and the Management Header table.

The Management Header filenames are the files-vs-parcels NZ decision:
  * an NZ-specific *.KWI appears  -> easy file-delete path to single-layer DVD+R
  * only REGION.KWI/INDEXDAT.KWI  -> NZ is embedded parcels (0xFFFFFFFF null method)

Prereqs:
    kaitai-struct-compiler -t python --outdir gen kiwi.ksy
    # needs kiwi_links.py and gen/kiwi_alldata.py beside this file
    python3 kiwi_probe.py alldata_head.bin
"""
import os, sys, pathlib  # noqa: E401  kiwi-tools path bootstrap: makes every src/<area>/ importable, sets KIWI_WORK
_REPO = next(p for p in pathlib.Path(__file__).resolve().parents if (p / "pyproject.toml").is_file())
sys.path[:0] = [str(d) for d in sorted((_REPO / "src").iterdir()) if d.is_dir() and str(d) not in sys.path]
os.environ.setdefault("KIWI_WORK", str(_REPO.parent))  # work folder: inputs and outputs live outside the repo
import sys
sys.path.insert(0, "gen")

try:
    from kiwi_alldata import KiwiAlldata
except ModuleNotFoundError as e:
    if e.name == "kiwi_alldata":
        sys.exit("Compile first:  kaitai-struct-compiler -t python --outdir gen kiwi.ksy")
    if e.name == "kaitaistruct":
        sys.exit("Install the Kaitai Python runtime:  pip3 install kaitaistruct")
    sys.exit(f"Missing module '{e.name}':  pip3 install {e.name}")

try:
    from kiwi_links import days1997_to_date, gmaps_point
except ImportError:
    def days1997_to_date(d):
        from datetime import date, timedelta
        return date(1997, 1, 1) + timedelta(days=int(d))
    def gmaps_point(lat, lon):
        return f"https://www.google.com/maps?q={lat:.6f},{lon:.6f}"


def clean(s):
    return s.rstrip("\x00") if isinstance(s, str) else s


def main(path):
    o = KiwiAlldata.from_file(path)
    dv = o.data_volume
    off = dv.system_specific_id.ident.office

    print("format version :", clean(dv.format_version))
    print("data version   :", clean(dv.data_version))
    print("media version  :", clean(dv.media_version))
    print("disk title     :", clean(dv.disk_title))
    print("author         :", clean(dv.data_author_id.text))
    print("maker office   : %.5f, %.5f  %s"
          % (off.lat_deg, off.lon_deg, gmaps_point(off.lat_deg, off.lon_deg)))
    print("maker date     :", days1997_to_date(dv.system_specific_id.ident.date_days_since_1997))
    print("coverage LL    : %.4f, %.4f" % (dv.coverage_ll.lat_deg, dv.coverage_ll.lon_deg))
    print("coverage UR    : %.4f, %.4f" % (dv.coverage_ur.lat_deg, dv.coverage_ur.lon_deg))
    print()
    print("Management Header records (valid):")
    for i, r in enumerate(o.management_header_table.records, 1):
        if not r.is_valid:
            continue
        name = clean(r.file_name)
        if not name and r.address_dsa == 0:
            continue  # empty padding slot
        if name:
            print("  #%-2d  external file: %-14s  (BS=%d sectors)" % (i, name, r.size_bs))
        else:
            print("  #%-2d  internal       addr_dsa=0x%08X  BS=%d sectors (%d B)"
                  % (i, r.address_dsa, r.size_bs, r.byte_size))


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "alldata_head.bin")
