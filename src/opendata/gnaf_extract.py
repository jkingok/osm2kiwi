#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.13"
# dependencies = []
# ///
"""Extract the Western Australia address set from G-NAF (GDA2020, PSV) for KIWI search.

Streams the WA_* Standard tables and the Authority Code tables directly out of
the G-NAF zip (nothing is extracted to disk) and writes:

  <out>/addresses.csv   one row per address (principal only unless --aliases)
  <out>/streets.csv     one row per (street, type, suffix, locality, postcode), plus
                        address-less G-NAF street localities (address_count 0)
  <out>/localities.csv  one row per (locality, postcode)
  <out>/gnaf_extract.log  stats + data-quality notes

Coverage: the whole state (all non-retired WA addresses with a default geocode).
Mandurah test area flags: in_mandurah_bbox = geocode inside --bbox;
mandurah_area = in bbox OR the address's locality has its G-NAF LOCALITY_POINT
inside --bbox (so suburbs straddling the box edge are kept whole).
--mandurah-only restricts output to mandurah_area.

Data: G-NAF (c) Geoscape Australia, CC BY 4.0 (Open G-NAF EULA).
"""
import os, sys, pathlib  # noqa: E401  kiwi-tools path bootstrap: makes every src/<area>/ importable, sets KIWI_WORK
_REPO = next(p for p in pathlib.Path(__file__).resolve().parents if (p / "pyproject.toml").is_file())
sys.path[:0] = [str(d) for d in sorted((_REPO / "src").iterdir()) if d.is_dir() and str(d) not in sys.path]
os.environ.setdefault("KIWI_WORK", str(_REPO.parent))  # work folder: inputs and outputs live outside the repo
import argparse
import collections
import csv
import io
import os
import pickle
import shutil
import sys
import tempfile
import time
import zipfile
import zlib

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from kiwi_text import latin1_upper  # noqa: E402
from detnum import parse_e7, fmt_e7, rdiv  # noqa: E402

PRADO = os.environ['KIWI_WORK']   # work folder: $KIWI_WORK, default the folder holding the repo
DEF_ZIP = os.path.join(PRADO, "g-naf_nov26_allstates_gda2020_psv_120.zip")
DEF_OUT = os.path.join(PRADO, "idx_build", "opendata")
DEF_BBOX = "115.68,-32.56,115.82,-32.40"   # minlon,minlat,maxlon,maxlat (build_mp.sh)

log_lines = []


def log(msg):
    print(msg, flush=True)
    log_lines.append(msg)


class Gnaf:
    def __init__(self, path, state="WA"):
        self.z = zipfile.ZipFile(path)
        self.state = state
        self.names = {}
        for n in self.z.namelist():
            if n.endswith("_psv.psv"):
                base = os.path.basename(n)[:-len("_psv.psv")]
                self.names[base] = n

    def rows(self, table):
        """Yield dict rows of a PSV table, e.g. 'WA_LOCALITY' or 'Authority_Code_STREET_TYPE_AUT'."""
        name = self.names[table]
        with self.z.open(name) as raw:
            f = io.TextIOWrapper(raw, encoding="utf-8", newline="")
            hdr = f.readline().rstrip("\r\n").split("|")
            for line in f:
                parts = line.rstrip("\r\n").split("|")
                yield dict(zip(hdr, parts))

    def std(self, t):
        return self.rows("%s_%s" % (self.state, t))

    def aut(self, t):
        return {r["CODE"]: r for r in self.rows("Authority_Code_%s_AUT" % t)}


class SpillSort:
    """Disk-backed sort of (sortkey, csv line) records for large states.  Records are
    bucketed by the first character of the sort key's first element (the locality name)
    and each bucket is sorted in memory, so the concatenation in bucket order equals one
    global sort on the full key."""
    CHUNK = 20000

    def __init__(self, tmp=None):
        self.dir = tempfile.mkdtemp(prefix="gnaf_spill_", dir=tmp)
        self.buf, self.files = {}, {}

    def _flush(self, b):
        if b not in self.files:
            self.files[b] = open(os.path.join(self.dir, "b%06x.pkl" % ord(b or "\0")), "wb")
        pickle.dump(self.buf.pop(b), self.files[b], protocol=4)

    def add(self, rec):
        b = rec[0][0][:1]
        L = self.buf.setdefault(b, [])
        L.append(rec)
        if len(L) >= self.CHUNK:
            self._flush(b)

    def sorted_records(self):
        for b in list(self.buf):
            self._flush(b)
        for b in sorted(self.files):
            self.files[b].close()
            recs = []
            with open(self.files[b].name, "rb") as f:
                while True:
                    try:
                        recs.extend(pickle.load(f))
                    except EOFError:
                        break
            recs.sort(key=lambda t: t[0])
            yield from recs
            del recs

    def close(self):
        shutil.rmtree(self.dir, ignore_errors=True)


def join(*parts):
    return "".join(p for p in parts if p)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--zip", default=DEF_ZIP)
    ap.add_argument("--out", default=DEF_OUT)
    ap.add_argument("--bbox", default=DEF_BBOX, help="minlon,minlat,maxlon,maxlat")
    ap.add_argument("--aliases", action="store_true", help="also emit alias (ALIAS_PRINCIPAL=A) addresses")
    ap.add_argument("--mandurah-only", action="store_true",
                    help="only emit the Mandurah test area (bbox + whole localities whose point is in it)")
    ap.add_argument("--state", default=None,
                    help="G-NAF state table prefix (WA, NT, SA, QLD, NSW, ACT, VIC, TAS, OT); default WA. "
                         "When given, streets.csv and localities.csv also get a state column")
    ap.add_argument("--parts", type=int, default=1,
                    help="process the addresses in K hash partitions (geocode memory / K; output identical)")
    ap.add_argument("--tmp", default=None, help="spill directory for --parts > 1 (default: system temp)")
    a = ap.parse_args()
    t0 = time.time()
    scol = a.state is not None
    x0, y0, x1, y1 = map(float, a.bbox.split(","))

    def inbox(lon, lat, m=0.0):
        return x0 - m <= lon <= x1 + m and y0 - m <= lat <= y1 + m

    os.makedirs(a.out, exist_ok=True)
    g = Gnaf(a.zip, a.state or "WA")

    # ---- authority codes ------------------------------------------------
    st_type = g.aut("STREET_TYPE")     # CODE=full (STREET), NAME=abbrev (ST)
    st_suf = g.aut("STREET_SUFFIX")    # CODE=N, NAME=NORTH
    flat_t = g.aut("FLAT_TYPE")        # CODE=U, NAME=UNIT
    level_t = g.aut("LEVEL_TYPE")      # CODE=L, NAME=LEVEL

    # ---- localities -----------------------------------------------------
    loc = {}
    for r in g.std("LOCALITY"):
        if r["DATE_RETIRED"]:
            continue
        loc[r["LOCALITY_PID"]] = r
    locpt = {}
    for r in g.std("LOCALITY_POINT"):
        if r["DATE_RETIRED"] or not r["LONGITUDE"]:
            continue
        locpt[r["LOCALITY_PID"]] = (float(r["LONGITUDE"]), float(r["LATITUDE"]))
    sel_loc = {p for p, (lon, lat) in locpt.items() if p in loc and inbox(lon, lat)}
    log("localities with point in bbox: %d -> %s" % (
        len(sel_loc), ", ".join(sorted(loc[p]["LOCALITY_NAME"] for p in sel_loc))))

    # ---- streets --------------------------------------------------------
    street = {}
    for r in g.std("STREET_LOCALITY"):
        if r["DATE_RETIRED"]:
            continue
        street[r["STREET_LOCALITY_PID"]] = r
    stpt = {}
    for r in g.std("STREET_LOCALITY_POINT"):
        if r["DATE_RETIRED"] or not r["LONGITUDE"]:
            continue
        stpt[r["STREET_LOCALITY_PID"]] = (float(r["LONGITUDE"]), float(r["LATITUDE"]))
    log("street localities: %d (points %d)  [%.0fs]" % (len(street), len(stpt), time.time() - t0))

    # ---- address detail -> addresses.csv (streamed; streets/localities aggregated) --
    issues = collections.Counter()
    lines = []                      # (sortkey, csv line)
    sagg = {}                       # street key -> aggregate
    lagg = {}                       # (locality, postcode, locality_pid) -> aggregate
    buf = io.StringIO()
    cw = csv.writer(buf, lineterminator="\n")
    tcache = {}

    def T(x):  # memoised latin1_upper (street/locality names repeat a lot)
        v = tcache.get(x)
        if v is None:
            v = tcache[x] = latin1_upper(x)
        return v

    n_mand = n_bbox = 0
    n_rows = 0
    spill = SpillSort(a.tmp) if a.parts > 1 else None
    for part in range(a.parts):
        # ---- default geocodes (kept as raw strings to save memory); with --parts K only
        # the addresses whose ADDRESS_DETAIL_PID has crc32 % K == part (bounded memory)
        inpart = (lambda pid: True) if a.parts == 1 else (
            lambda pid, p=part: zlib.crc32(pid.encode()) % a.parts == p)
        geo = {}
        n_geo_ret = 0
        for r in g.std("ADDRESS_DEFAULT_GEOCODE"):
            if a.parts > 1 and not inpart(r["ADDRESS_DETAIL_PID"]):
                continue
            if r["DATE_RETIRED"]:
                n_geo_ret += 1
                continue
            if r["LONGITUDE"] and r["LATITUDE"]:
                geo[r["ADDRESS_DETAIL_PID"]] = (r["LONGITUDE"], r["LATITUDE"], r["GEOCODE_TYPE_CODE"])
        log("default geocodes: %d (retired skipped %d)  [%.0fs]" % (len(geo), n_geo_ret, time.time() - t0))
        for r in g.std("ADDRESS_DETAIL"):
            pid = r["ADDRESS_DETAIL_PID"]
            if a.parts > 1 and not inpart(pid):
                continue
            if r["DATE_RETIRED"]:
                issues["skipped: retired"] += 1
                continue
            ap_flag = r["ALIAS_PRINCIPAL"] or "P"
            if ap_flag != "P" and not a.aliases:
                issues["skipped: alias (use --aliases)"] += 1
                continue
            gc = geo.get(pid)
            if not gc:
                issues["skipped: no default geocode"] += 1
                continue
            lon, lat = float(gc[0]), float(gc[1])
            lp = r["LOCALITY_PID"]
            in_bbox = inbox(lon, lat)
            in_area = in_bbox or lp in sel_loc
            if a.mandurah_only and not in_area:
                continue
            s = street.get(r["STREET_LOCALITY_PID"])
            if not s:
                issues["skipped: missing/retired street locality"] += 1
                continue
            L = loc.get(lp)
            if not L:
                issues["skipped: missing/retired locality"] += 1
                continue
            tcode = s["STREET_TYPE_CODE"]
            if tcode and tcode not in st_type:
                issues["street type code not in authority table"] += 1
            tab = st_type[tcode]["NAME"] if tcode in st_type else tcode
            scode = s["STREET_SUFFIX_CODE"]
            suf = st_suf[scode]["NAME"] if scode in st_suf else scode
            fcode = r["FLAT_TYPE_CODE"]
            ftype = flat_t[fcode]["NAME"] if fcode in flat_t else fcode
            lcode = r["LEVEL_TYPE_CODE"]
            lnum = join(r["LEVEL_NUMBER_PREFIX"], r["LEVEL_NUMBER"], r["LEVEL_NUMBER_SUFFIX"])
            level = " ".join(x for x in ((level_t[lcode]["NAME"] if lcode in level_t else lcode), lnum) if x)
            nf = r["NUMBER_FIRST"]
            nl = r["NUMBER_LAST"]
            if not nf:
                issues["no house number (lot-only or descriptive)"] += 1
            pc = r["POSTCODE"] or L["PRIMARY_POSTCODE"]
            if not r["POSTCODE"]:
                issues["postcode taken from locality primary postcode"] += 1
            if not pc:
                issues["no postcode at all"] += 1
            sname, stype, sab, ssuf, lname = T(s["STREET_NAME"]), T(tcode), T(tab), T(suf), T(L["LOCALITY_NAME"])
            fnum = latin1_upper(join(r["FLAT_NUMBER_PREFIX"], r["FLAT_NUMBER"], r["FLAT_NUMBER_SUFFIX"]))
            nfs = latin1_upper(r["NUMBER_FIRST_SUFFIX"])
            lat7, lon7 = "%.7f" % lat, "%.7f" % lon
            cw.writerow([pid, latin1_upper(r["NUMBER_FIRST_PREFIX"]), nf, nfs, nl,
                         latin1_upper(r["NUMBER_LAST_SUFFIX"]), T(ftype), fnum, T(level),
                         latin1_upper(join(r["LOT_NUMBER_PREFIX"], r["LOT_NUMBER"], r["LOT_NUMBER_SUFFIX"])),
                         latin1_upper(r["BUILDING_NAME"]), sname, stype, sab, ssuf, lname, pc, g.state,
                         lat7, lon7, gc[2], ap_flag, int(in_bbox), int(in_area)])
            n_bbox += in_bbox
            n_mand += in_area
            nfi = int(nf) if nf.isdigit() else 10**9
            rec = ((lname, sname, stype, ssuf, nfi, nfs, int(fnum) if fnum.isdigit() else 10**9, fnum, pid),
                   buf.getvalue())
            n_rows += 1
            if spill:
                spill.add(rec)
            else:
                lines.append(rec)
            buf.seek(0)
            buf.truncate()
            # street aggregate: [count, min, max, sumlon, sumlat, Counter(slp), n_bbox, n_area]
            # (coordinate sums are exact integers of the written 1e-7 deg values)
            lat_i, lon_i = parse_e7(lat7), parse_e7(lon7)
            k = (sname, stype, sab, ssuf, lname, pc)
            ag = sagg.get(k)
            if ag is None:
                ag = sagg[k] = [0, None, None, 0, 0, collections.Counter(), 0, 0]
            ag[0] += 1
            for nn in (nf, nl):
                if nn.isdigit():
                    v = int(nn)
                    ag[1] = v if ag[1] is None or v < ag[1] else ag[1]
                    ag[2] = v if ag[2] is None or v > ag[2] else ag[2]
            ag[3] += lon_i
            ag[4] += lat_i
            ag[5][r["STREET_LOCALITY_PID"]] += 1
            ag[6] += in_bbox
            ag[7] += in_area
            lk = (lname, pc, lp)
            la = lagg.get(lk)
            if la is None:
                la = lagg[lk] = [0, 0, 0, set(), 0]
            la[0] += 1
            la[1] += lon_i
            la[2] += lat_i
            la[3].add((sname, stype, ssuf))
            la[4] += in_bbox
        del geo
    log("address rows: %d (in_mandurah_bbox %d, mandurah_area %d)  [%.0fs]" % (
        n_rows, n_bbox, n_mand, time.time() - t0))

    if spill:
        lines = spill.sorted_records()       # generator, same order as the in-memory sort
    else:
        lines.sort(key=lambda t: t[0])
    cols = ["gnaf_pid", "number_first_prefix", "number_first", "number_first_suffix", "number_last",
            "number_last_suffix", "flat_type", "flat_number", "level", "lot_number", "building_name",
            "street_name", "street_type", "street_type_abbrev", "street_suffix", "locality_name",
            "postcode", "state", "lat", "lon", "geocode_type", "principal", "in_mandurah_bbox",
            "mandurah_area"]
    with open(os.path.join(a.out, "addresses.csv"), "w", newline="", encoding="latin-1") as f:
        f.write(",".join(cols) + "\n")
        for _, ln in lines:
            f.write(ln)
    del lines
    if spill:
        spill.close()
    log("addresses.csv written  [%.0fs]" % (time.time() - t0))

    # ---- streets.csv ----------------------------------------------------
    srows = []
    n_centroid = 0
    for k, ag in sagg.items():
        rep = None
        # street localities by address count, ties -> lowest STREET_LOCALITY_PID (explicit,
        # independent of row order)
        slps = sorted(ag[5].items(), key=lambda kv: (-kv[1], kv[0]))
        for slp, _ in slps:
            if slp in stpt:
                p = stpt[slp]
                rep = ("%.7f" % p[0], "%.7f" % p[1], "street_locality_point")
                break
        if rep is None:
            n_centroid += 1      # exact integer mean, rounded half to even
            rep = (fmt_e7(rdiv(ag[3], ag[0])), fmt_e7(rdiv(ag[4], ag[0])), "address_centroid")
        srows.append([k[0], k[1], k[2], k[3], k[4], k[5],
                      "" if ag[1] is None else ag[1], "" if ag[2] is None else ag[2], ag[0],
                      rep[1], rep[0], rep[2], slps[0][0],
                      int(ag[6] > 0), int(ag[7] > 0)] + ([g.state] if scol else []))
    # street localities with no (principal, geocoded) address: arterials such as
    # Mandjoogoordap Drive, unaddressed rural roads.  Still needed for street search.
    # postcode for address-less streets: WA LOCALITY.PRIMARY_POSTCODE is mostly blank,
    # so use the locality's most common address postcode.
    pcc = collections.defaultdict(collections.Counter)
    for (_n, pc, lp), la in lagg.items():
        pcc[lp][pc] += la[0]
    loc_pc = {lp: min(c.items(), key=lambda kv: (-kv[1], kv[0]))[0] for lp, c in pcc.items()}
    used = set()
    for ag in sagg.values():
        used.update(ag[5])
    n_noaddr = n_nocoord = 0
    for slp, sr in street.items():
        if slp in used:
            continue
        L = loc.get(sr["LOCALITY_PID"])
        if not L:
            continue
        lp = sr["LOCALITY_PID"]
        pt = stpt.get(slp)
        src = "street_locality_point"
        if pt is None:
            pt = locpt.get(lp)
            src = "locality_point"
            n_nocoord += 1
            if pt is None:
                continue
        in_bbox = inbox(pt[0], pt[1])
        in_area = in_bbox or lp in sel_loc
        if a.mandurah_only and not in_area:
            continue
        tcode = sr["STREET_TYPE_CODE"]
        scode = sr["STREET_SUFFIX_CODE"]
        n_noaddr += 1
        srows.append([T(sr["STREET_NAME"]), T(tcode), T(st_type[tcode]["NAME"] if tcode in st_type else tcode),
                      T(st_suf[scode]["NAME"] if scode in st_suf else scode), T(L["LOCALITY_NAME"]),
                      L["PRIMARY_POSTCODE"] or loc_pc.get(lp, ""), "", "", 0, "%.7f" % pt[1], "%.7f" % pt[0],
                      src, slp, int(in_bbox), int(in_area)] + ([g.state] if scol else []))
    log("streets without addresses added: %d (of which no street point -> locality point: %d)" % (
        n_noaddr, n_nocoord))
    srows.sort(key=lambda s: (s[4], s[0], s[1], s[3], s[5]))
    with open(os.path.join(a.out, "streets.csv"), "w", newline="", encoding="latin-1") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["street_name", "street_type", "street_type_abbrev", "street_suffix", "locality_name",
                    "postcode", "min_number", "max_number", "address_count", "lat", "lon", "coord_source",
                    "street_locality_pid", "in_mandurah_bbox", "mandurah_area"] + (["state"] if scol else []))
        w.writerows(srows)
    log("street rows: %d (centroid fallback %d; mandurah_area %d)" % (
        len(srows), n_centroid, sum(s[14] for s in srows)))

    # ---- localities.csv -------------------------------------------------
    lrows = []
    for (name, pc, lp), la in lagg.items():
        pt = locpt.get(lp)
        src = "locality_point"
        if pt is None:
            pt7 = (fmt_e7(rdiv(la[1], la[0])), fmt_e7(rdiv(la[2], la[0])))
            src = "address_centroid"
        else:
            pt7 = ("%.7f" % pt[0], "%.7f" % pt[1])
        lrows.append([name, pc, pt7[1], pt7[0], la[0], len(la[3]), src, lp,
                      int(la[4] > 0), int(lp in sel_loc)] + ([g.state] if scol else []))
    lrows.sort(key=lambda r: (r[0], r[1]))
    with open(os.path.join(a.out, "localities.csv"), "w", newline="", encoding="latin-1") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["locality_name", "postcode", "lat", "lon", "address_count", "street_count",
                    "coord_source", "locality_pid", "in_mandurah_bbox", "mandurah_whole_locality"]
                   + (["state"] if scol else []))
        w.writerows(lrows)
    log("locality rows: %d (distinct localities %d)" % (len(lrows), len({r[7] for r in lrows})))
    log("Mandurah test area (bbox or whole locality):")
    for r in lrows:
        if r[8] or r[9]:
            log("  %-22s %s addr=%-6d streets=%-4d whole_locality=%s" % (r[0], r[1], r[4], r[5], r[9]))

    log("data-quality / filter notes:")
    for k, v in sorted(issues.items()):
        log("  %-55s %d" % (k, v))
    log("done in %.0fs" % (time.time() - t0))
    with open(os.path.join(a.out, "gnaf_extract.log"), "w") as f:
        f.write("\n".join(log_lines) + "\n")


if __name__ == "__main__":
    main()
