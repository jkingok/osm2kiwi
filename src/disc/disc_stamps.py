#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.13"
# dependencies = ["osmium==4.3.2"]
# ///
"""disc_stamps.py - the version and date stamps a build writes, worked out once for every stage that needs them.

A disc carries its identity in four places that change together (DISC_LOG.md): VERSION.TXT `COMMENT=ver.Rnn_Vnn;`,
the ALLDATA data version `yy/mm/dd/nn`, the INDEXDAT build stamp, and the coverage pictures (banner tag, and the
version and date printed on the credits page). This tool takes the profile's values and prints the ones to use, as
shell assignments for `eval`:

  * Reproducing (all inputs are the recorded originals): the profile's values, unchanged, so the build stays bit
    for bit identical.
  * Not reproducing (--reproducing 0: the fetch stage fell back to newer inputs): the disc is a different map, so it
    must not carry the published disc's identity. The version goes up by one (Rnn_V04 -> Rnn_V05, the DISC_LOG rule
    for a new disc) and the data version's nn follows it; the date becomes the OpenStreetMap extract's own date
    (its PBF header timestamp, or the yymmdd in its file name) when that is later than the profile's; the coverage
    tag's trailing yymmdd becomes the extract's date.
  * --version Rnn_Vnn and --date YYYY-MM-DD override both cases (build_all.sh: MAP_VERSION=, MAP_DATE=).

Nothing here reads the clock: the same profile, inputs and overrides always give the same stamps.

  disc_stamps.py --version-text 'COMMENT=ver.R26_V04;' --data-version 26/12/04/05 --indexdat-stamp 2026-12-04T00:00:00
      --coverage-tag 'OSM AU 261127' [--reproducing 0|1] [--pbf EXTRACT.osm.pbf] [--version R26_V05] [--date 2026-12-13]
prints VERSION_TEXT, DATA_VERSION, INDEXDAT_STAMP, COVERAGE_TAG, MAP_VERSION (Rnn_Vnn) and MAP_DATE (YYYY-MM-DD),
and a STAMPS_NOTE saying what changed (empty when nothing did)."""
import os, sys, pathlib  # noqa: E401  kiwi-tools path bootstrap: makes every src/<area>/ importable, sets KIWI_WORK
_REPO = next(p for p in pathlib.Path(__file__).resolve().parents if (p / "pyproject.toml").is_file())
sys.path[:0] = [str(d) for d in sorted((_REPO / "src").iterdir()) if d.is_dir() and str(d) not in sys.path]
os.environ.setdefault("KIWI_WORK", str(_REPO.parent))  # work folder: inputs and outputs live outside the repo
import argparse, datetime, re, shlex

VERSION_TEXT_RE = re.compile(r"COMMENT=ver\.(R\d\d_V(\d\d));")   # the only shape preburn_check.py accepts
DATA_VERSION_RE = re.compile(r"\d\d/\d\d/\d\d/(\d\d)")
STAMP_RE = re.compile(r"(\d{4}-\d\d-\d\d)T\d\d:\d\d:\d\d")


def extract_date(pbf):
    """The OpenStreetMap extract's own date: its PBF header replication timestamp, else -yymmdd in the file name."""
    if not pbf or not os.path.isfile(pbf): return None
    try:
        import osmium
        r = osmium.io.Reader(pbf, osmium.osm.osm_entity_bits.NOTHING)
        ts = r.header().get("osmosis_replication_timestamp"); r.close()
        if ts and re.match(r"\d{4}-\d\d-\d\d", ts): return datetime.date.fromisoformat(ts[:10])
    except Exception as e:                                  # no osmium or an unreadable header: try the name
        print(f"disc_stamps: could not read the PBF header of {pbf} ({e}); trying its file name", file=sys.stderr)
    m = re.search(r"-(\d\d)(\d\d)(\d\d)\.osm\.pbf$", os.path.basename(pbf))
    if m:
        try: return datetime.date(2000 + int(m[1]), int(m[2]), int(m[3]))
        except ValueError: return None
    return None


def stamps(version_text, data_version, indexdat_stamp, coverage_tag, reproducing=True, pbf=None, version=None, date=None,
           data_date=None):
    m = VERSION_TEXT_RE.fullmatch(version_text); assert m, f"VERSION_TEXT must be COMMENT=ver.Rnn_Vnn; (got {version_text!r})"
    assert DATA_VERSION_RE.fullmatch(data_version), f"DATA_VERSION must be yy/mm/dd/nn (got {data_version!r})"
    s = STAMP_RE.fullmatch(indexdat_stamp); assert s, f"INDEXDAT_STAMP must be YYYY-MM-DDTHH:MM:SS (got {indexdat_stamp!r})"
    prof_version, prof_date = m[1], datetime.date.fromisoformat(s[1])
    notes = []

    new_version = prof_version
    if version:
        assert re.fullmatch(r"R\d\d_V\d\d", version), f"MAP_VERSION must be Rnn_Vnn (got {version!r})"
        new_version = version
    elif not reproducing:
        n = int(prof_version[-2:]) + 1
        assert n <= 99, "version V99 cannot go up by one: set MAP_VERSION"
        new_version = f"{prof_version[:-2]}{n:02d}"

    if data_date is None and not reproducing: data_date = extract_date(pbf)
    new_date = prof_date
    if date:
        new_date = datetime.date.fromisoformat(date)
    elif not reproducing:
        if data_date and data_date > prof_date: new_date = data_date
        elif not data_date: notes.append("the extract's date is unknown, so the profile's date is kept (set MAP_DATE)")

    out = {"VERSION_TEXT": version_text, "DATA_VERSION": data_version, "INDEXDAT_STAMP": indexdat_stamp,
           "COVERAGE_TAG": coverage_tag, "MAP_VERSION": new_version, "MAP_DATE": new_date.isoformat()}
    nn = data_version[-2:]
    if new_version != prof_version:
        out["VERSION_TEXT"] = f"COMMENT=ver.{new_version};"; nn = new_version[-2:]   # DISC_LOG: same nn as the version
        notes.append(f"version {prof_version} -> {new_version}")
    if new_date != prof_date or nn != data_version[-2:]:
        out["DATA_VERSION"] = (new_date.strftime("%y/%m/%d/") if new_date != prof_date else data_version[:9]) + nn
        notes.append(f"data version {data_version} -> {out['DATA_VERSION']}")
    if new_date != prof_date:
        out["INDEXDAT_STAMP"] = new_date.isoformat() + "T00:00:00"
        notes.append(f"build date {prof_date} -> {new_date}")
    if not reproducing and data_date and re.search(r"\d{6}$", coverage_tag):
        tag = coverage_tag[:-6] + data_date.strftime("%y%m%d")
        if tag != coverage_tag: out["COVERAGE_TAG"] = tag; notes.append(f"coverage tag {coverage_tag!r} -> {tag!r}")
    out["STAMPS_NOTE"] = "; ".join(notes)
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--version-text", required=True); ap.add_argument("--data-version", required=True)
    ap.add_argument("--indexdat-stamp", required=True); ap.add_argument("--coverage-tag", required=True)
    ap.add_argument("--reproducing", type=int, choices=(0, 1), default=1)
    ap.add_argument("--pbf", help="the OpenStreetMap extract the build reads (its date is used when not reproducing)")
    ap.add_argument("--version", help="Rnn_Vnn: use this version instead"); ap.add_argument("--date", help="YYYY-MM-DD: use this build date instead")
    a = ap.parse_args()
    out = stamps(a.version_text, a.data_version, a.indexdat_stamp, a.coverage_tag, bool(a.reproducing), a.pbf,
                 a.version or None, a.date or None)
    for k, v in out.items(): print(f"{k}={shlex.quote(v)}")


if __name__ == "__main__":
    main()
