#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.13"
# dependencies = []
# ///
"""preburn_check.py - structural gate before burning a candidate disc image.

  python3 preburn_check.py CANDIDATE.iso FACTORY.iso [--json out.json] [--skip-audit]
                           [--disc N] [--disc-log DISC_LOG.md] [--no-disc-log] [--limits SPEC]

FACTORY = the official 464210-2900 image (reference for tables, loader and identity).
--limits = the detail limit set for checks 12-14 (detail_limits.py: a set name such as factory or car-2026-12, optionally
           with single changes like ,L0.mls=1100); default the DETAIL_LIMITS environment setting, else the newest set.
Every check prints PASS/FAIL; exit 0 only when all pass. Would have caught the first burn's
missing ALLDATA tables and its reused R24_V13 identity (ISO_COMPARE.md).

 1 image      fits DVD+R SL, ISO PVD, AVDP at 256 and last sector, every UDF descriptor tag
              (VDS main+reserve, LVID, AVDPs, FSD, every File Entry) has a valid checksum and CRC
 2 files      every factory file is present, except the per-zone IDX files 002-009 (WA disc uses zone 001)
 3 loader     LOADING.KWI byte-identical to factory (never ship another loader)
 4 tables     ALLDATA Mgmt Header Table has every factory record, same kind (internal/external), same BS,
              external files exist on the disc, internal records lie inside the file
 5 denso      tail records 4,6,7,21,27 keep the factory spacing; 4,6,7,27 byte-identical to factory
 6 parcels    parcel mgmt frame, block tables, PMIs and every parcel lie inside the file and end
              before the first tail record
 7 identity   VERSION.TXT is 'COMMENT=ver.Rnn_Vnn;' (20 B; or 'COMMENT=ver.Ann_Rnn_Vnn;', 24 B, naming the factory disc
              it was finished from) and not a known release; volume id NNNNNN-NNNN
              in all 7 places and not a known release; ALLDATA data version not a known release;
              media version one the firmware already accepted; INDEXDAT stamp not a known release
 8 index      every IDX file named in INDEXDAT.KWI exists on the disc
 9 audit      iso_audit.py says CLEAN (no factory map content)
10 addresses  level-0 MultiLinks of named road classes (display slots 3-8) carry Street Address Information
              (mgmt bit 15), and a sample of their offsets lands on "1=" / "A=" name records; no routable
              MultiLink uses road class 7 (spec 32.2 "private road"). Added after Disc 1 (DISC_LOG.md).
12 detail     every parcel <= the --limits parcel size of its level; factory set = the largest parcel of each level on
              the factory 2900 disc (whole of Australia;
              all are under 128 KiB, largest 130,880 B at level 2). Disc 1 had a 140,416 B level-2 parcel east of
              Mandurah and crashed the head unit when zoomed out (DISC_LOG.md). Frames over the factory per-level
              maximum are listed (detail), and any frame over 131,070 B (u2 word size field) fails.
13 objects    per-parcel road object counts within the --limits maximum of the level (MultiLinks, nodes, shape points;
              factory maxima sampled over WA, Sydney and Melbourne). Added after the Disc 2 panning crash. Parcels over
              a limit are listed with their place (lon/lat box).
11 disc log   DISC_LOG.md: candidate is the next disc N (or --disc N); VERSION.TXT ends _Vnn and the data
              version ends /nn with nn = N-1 (Disc 2 = V01); VERSION.TXT, data version and image sha256 differ from every
              disc already burned (the owner: every disc that reaches the car gets a new version)
"""
import os, sys, pathlib  # noqa: E401  kiwi-tools path bootstrap: makes every src/<area>/ importable, sets KIWI_WORK
_REPO = next(p for p in pathlib.Path(__file__).resolve().parents if (p / "pyproject.toml").is_file())
sys.path[:0] = [str(d) for d in sorted((_REPO / "src").iterdir()) if d.is_dir() and str(d) not in sys.path]
os.environ.setdefault("KIWI_WORK", str(_REPO.parent))  # work folder: inputs and outputs live outside the repo
import sys, os, re, json, struct, subprocess, tempfile, hashlib
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
from iso_read import ISO
from kiwi_levels import Alldata, U2, U4, dsa
import detail_limits
SS = 2048; CAP = 2295104
# Identities seen on real or circulating discs (2014 2410, 2017 2900, V25 forgery).
KNOWN_VERSION_TXT = {b"COMMENT=ver.R21_V10;", b"COMMENT=ver.R24_V13;", b"COMMENT=ver.R25_V14;"}
KNOWN_VOLUME_ID = {"464210-2410", "464210-2900", "725894-3824"}
KNOWN_DATA_VERSION = {"14/05/19/01", "17/03/31/01", "15/03/13/01"}
ACCEPTED_MEDIA_VERSION = {"V 14.10.10", "V 17.10.10"}       # both car discs; V25's is unproven
KNOWN_INDEXDAT_STAMP = {"2014051421310500", "2017033115280000"}
TAIL = (4, 6, 7, 21, 27); TAIL_IDENTICAL = (4, 6, 7, 27)
results = []
def check(name, ok, detail=""):
    results.append({"check": name, "ok": bool(ok), "detail": detail})
    print(f"{'PASS' if ok else 'FAIL'}  {name}" + (f"  - {detail}" if detail else ""))

def crc_itu(b):
    c = 0
    for x in b:
        c ^= x << 8
        for _ in range(8): c = ((c << 1) ^ 0x1021) & 0xFFFF if c & 0x8000 else (c << 1) & 0xFFFF
    return c
def tag_ok(f, lba, want_id=None):
    f.seek(lba * SS); b = f.read(SS)
    tid, ver, cs, _, ser, tc, cl, loc = struct.unpack("<HHBBHHHI", b[:16])
    good = (sum(b[:4]) + sum(b[5:16])) & 0xFF == cs and crc_itu(b[16:16 + cl]) == tc
    return good and (want_id is None or tid == want_id), tid

class ImgAlldata(Alldata):
    """Alldata reading straight from the image (no extraction)."""
    def __init__(self, img, lba, length):
        self._base = lba * SS; self.length = length; super().__init__(img)
    def read(self, off, n):
        self.f.seek(self._base + off); return self.f.read(n)

def files_of(iso):
    return {p.upper(): iso.find(p) for p, size, isdir in iso.walk() if not isdir}
def read_file(iso, ent, off=0, n=None):
    lba, ln = ent; n = ln - off if n is None else n
    iso.f.seek(lba * SS + off); return iso.f.read(n)
def mgmt(read):
    h = read(0, 4096); recs = {}
    for i in range(48):
        o = 2048 + 18 * i; v, bs = struct.unpack(">IH", h[o:o + 6]); name = h[o + 6:o + 18].split(b"\0")[0].decode("latin-1")
        if v == 0xFFFFFFFF: continue
        if v == 0 and not name: continue
        recs[i + 1] = {"kind": "external" if v == 0 else "internal", "off": dsa(v) if v else None, "bs": bs, "file": name}
    dv = h[224:288].split(b"\0")[0].decode("latin-1"); mv = h[424:456].split(b"\0")[0].decode("latin-1")
    return recs, dv, mv

def disc_log(path):
    """Rows of the DISC_LOG.md table: disc, sha (prefix, suffix), VERSION.TXT tag, data version."""
    rows = []
    for line in open(path, encoding="utf-8"):
        c = [x.strip() for x in line.strip().strip("|").split("|")]
        if len(c) < 6 or not c[0].isdigit(): continue
        sha = c[3].replace("…", "...").split("...")
        vt = re.search(r"R\d\d_V\d\d", c[4]); dv = re.search(r"\d\d/\d\d/\d\d/\d\d", c[5])
        rows.append({"disc": int(c[0]), "sha": (sha[0].lower(), sha[-1].lower() if len(sha) > 1 else ""),
                     "vt": vt.group(0) if vt else None, "dv": dv.group(0) if dv else None})
    return rows

def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 22), b""): h.update(b)
    return h.hexdigest()

def main():
    global LIM
    cand_p, fact_p = sys.argv[1], sys.argv[2]
    LIM = detail_limits.load(sys.argv[sys.argv.index("--limits") + 1] if "--limits" in sys.argv else None)
    C, F = ISO(cand_p), ISO(fact_p); CF, FF = files_of(C), files_of(F)
    # 1 image ------------------------------------------------------------------------------
    n = os.path.getsize(cand_p) // SS
    check("image fits DVD+R SL", n <= CAP, f"{n:,} sectors, spare {CAP - n:,}")
    C.f.seek(16 * SS); check("ISO PVD", C.f.read(6) == b"\x01CD001")
    tmp = tempfile.NamedTemporaryFile(suffix=".json", delete=False).name
    subprocess.run([sys.executable, os.path.join(HERE, "iso_profile.py"), cand_p, tmp], check=True, stdout=subprocess.DEVNULL)
    prof = json.load(open(tmp)); os.unlink(tmp)
    pstart = next(v["start"] for v in prof["udf_vds"]["main"] if v["kind"] == "PD")
    lbas = [(256, 2), (n - 1, 2)] + [(v["lba"], None) for v in prof["udf_vds"]["main"] + prof["udf_vds"]["reserve"]] + \
           [(v["lba"], 9) for v in prof["lvid_seq"] if v.get("kind") == "LVID"] + [(prof["fsd"]["lba"], 256)] + \
           [(e["fe"]["lba"], 261) for e in prof["udf_tree"]]
    bad = [(l, t) for l, w in lbas for ok, t in [tag_ok(C.f, l, w)] if not ok]
    check("UDF descriptor tags (checksum+CRC)", not bad, f"{len(lbas)} tags" + (f", bad {bad[:5]}" if bad else ""))
    # 2 files ------------------------------------------------------------------------------
    optional = re.compile(r"^/IDX/[A-Z]{5}00[2-9]\.IDX$")
    missing = sorted(p for p in FF if p not in CF and not optional.match(p))
    check("all factory files present (IDX zones 002-009 optional)", not missing, ", ".join(missing[:10]))
    # 3 loader -----------------------------------------------------------------------------
    same = "/LOADING.KWI" in CF and CF["/LOADING.KWI"][1] == FF["/LOADING.KWI"][1] and \
        hashlib.sha256(read_file(C, CF["/LOADING.KWI"])).digest() == hashlib.sha256(read_file(F, FF["/LOADING.KWI"])).digest()
    check("LOADING.KWI identical to factory", same)
    # 4 tables -----------------------------------------------------------------------------
    ca, fa = CF["/ALLDATA.KWI"], FF["/ALLDATA.KWI"]
    crecs, cdv, cmv = mgmt(lambda o, k: read_file(C, ca, o, k))
    frecs, fdv, fmv = mgmt(lambda o, k: read_file(F, fa, o, k))
    probs = []
    for r, fr in frecs.items():
        cr = crecs.get(r)
        if not cr: probs.append(f"rec{r} missing"); continue
        if cr["kind"] != fr["kind"] or cr["bs"] != fr["bs"] or cr["file"] != fr["file"]:
            probs.append(f"rec{r} {cr['kind']}/{cr['bs']}/{cr['file']!r} vs factory {fr['kind']}/{fr['bs']}/{fr['file']!r}")
        if cr["kind"] == "external" and "/" + cr["file"].upper() not in CF: probs.append(f"rec{r} file {cr['file']} not on disc")
        if cr["kind"] == "internal" and not (0 < cr["off"] < ca[1]): probs.append(f"rec{r} offset {cr['off']} outside ALLDATA")
    extra = sorted(set(crecs) - set(frecs))
    if extra: probs.append(f"extra records {extra}")
    check("ALLDATA Mgmt Header Table matches factory record set", not probs, "; ".join(probs[:8]) or f"{len(frecs)} records")
    # 5 denso tail -------------------------------------------------------------------------
    probs = []
    if all(r in crecs for r in TAIL):
        c0, f0 = crecs[4]["off"], frecs[4]["off"]
        for r in TAIL:
            if crecs[r]["off"] - c0 != frecs[r]["off"] - f0: probs.append(f"rec{r} spacing differs")
        order = sorted(TAIL, key=lambda r: frecs[r]["off"])
        for i, r in enumerate(order):
            if r not in TAIL_IDENTICAL: continue
            end = frecs[order[i + 1]]["off"] if i + 1 < len(order) else fa[1]
            ln = end - frecs[r]["off"]
            if read_file(C, ca, crecs[r]["off"], ln) != read_file(F, fa, frecs[r]["off"], ln): probs.append(f"rec{r} content differs")
    else: probs.append("tail records missing")
    check("Denso tables 4,6,7,21,27 present, spaced as factory, 4/6/7/27 identical", not probs, "; ".join(probs))
    # 6 parcels ----------------------------------------------------------------------------
    A = ImgAlldata(cand_p, *ca); limit = crecs[4]["off"] if 4 in crecs else ca[1]
    np = 0; probs = []
    for p in A.parcels():
        np += 1
        if not (A.base < p["pmi"] and p["pmi"] + p["pmi_size"] <= limit): probs.append(f"PMI {p['pmi']}")
        if not (A.base < p["off"] and p["off"] + p["size"] <= limit): probs.append(f"parcel L{p['level']} @{p['off']}+{p['size']}")
        if len(probs) > 5: break
    check("parcels and PMIs inside ALLDATA, before the Denso tables", not probs and np > 0, f"{np:,} parcel slots" + ("; " + "; ".join(probs) if probs else ""))
    # 7 identity ---------------------------------------------------------------------------
    vt = read_file(C, CF["/VERSION.TXT"])
    # optional Ann_ prefix: the factory disc an image was finished from (A13 = factory R24_V13), with several discs
    check("VERSION.TXT format", re.fullmatch(rb"COMMENT=ver\.(A\d\d_)?R\d\d_V\d\d;", vt) is not None, vt.decode("latin-1"))
    check("VERSION.TXT is a new release", vt not in KNOWN_VERSION_TXT, vt.decode("latin-1"))
    vids = [prof["iso_vds"][0]["volume_id"].strip("\0 "), prof["udf_vds"]["main"][0]["volume_id"], prof["fsd"]["lv_id"], prof["fsd"]["fs_id"]]
    vids += [v["lv_id"] for v in prof["udf_vds"]["main"] if "lv_id" in v]
    j = prof["iso_vds"][1].get("volume_id", "")
    if isinstance(j, str): vids.append(j.replace("\0", "").strip())
    vset = set(vids)
    check("volume id consistent, factory format, new", len(vset) == 1 and re.fullmatch(r"\d{6}-\d{4}", vids[0]) and vids[0] not in KNOWN_VOLUME_ID, f"{sorted(vset)}")
    dvv = cdv.replace("DATA VERSION ", "")
    check("ALLDATA data version is new", dvv not in KNOWN_DATA_VERSION and re.fullmatch(r"\d\d/\d\d/\d\d/\d\d", dvv), cdv)
    check("ALLDATA media version accepted before", cmv in ACCEPTED_MEDIA_VERSION, cmv)
    ix = read_file(C, CF["/INDEXDAT.KWI"])
    check("INDEXDAT stamp is new", ix[:11] == b"DCTR2.30_AU" and ix[12:20].hex() not in KNOWN_INDEXDAT_STAMP, ix[12:20].hex())
    # 8 index ------------------------------------------------------------------------------
    names = sorted(set(m.decode().upper().replace("\\", "/") for m in re.findall(rb"IDX\\[A-Z0-9]+\.IDX", ix)))
    gone = [x for x in names if "/" + x not in CF]
    check("IDX files named in INDEXDAT exist", names and not gone, f"{len(names)} named" + (f", missing {gone}" if gone else ""))
    # 10 street address info on level 0 --------------------------------------------------
    tot = with_sa = cls7 = 0; seen = set(); bad_ref = 0; good_ref = 0
    for p in A.parcels({0}):
        if p["off"] in seen: continue
        seen.add(p["off"]); d = A.read(p["off"], p["size"])
        nreg = U2(d, 34); fm = 36 + 4 * nreg
        ro, rs = U4(d, fm), U2(d, fm + 4) * 2; no, ns = U4(d, fm + 12), U2(d, fm + 16) * 2
        if ro == 0xFFFFFFFF: continue
        f = d[ro * 2: ro * 2 + rs]; nf = d[no * 2: no * 2 + ns] if no != 0xFFFFFFFF else b""
        for i in range(16):
            off, cnt = U2(f, 8 + 4 * i), U2(f, 10 + 4 * i) & 0xFFF
            if off == 0xFFFF: continue
            slot = 15 - i; q = off * 2 + 2
            for _ in range(cnt):
                mg = U4(f, q); size = ((mg >> 16) & 0xFFF) * 2; attr = U2(f, q + 14)
                if 3 <= slot <= 8:
                    tot += 1
                    if mg & 0x8000:
                        with_sa += 1
                        if good_ref + bad_ref < 2000:                 # follow node -> address record -> names
                            hsz = (mg & 0xFF) * 2; nn = U2(f, q + 4) & 0x7FF; shw = U2(f, q + 6)
                            nb = q + hsz + shw * 2
                            for k in range(nn):
                                cf = U2(f, nb + 8 * k + 4)
                                if not cf & 0x0800: continue
                                ao = U2(f, nb + 8 * k + 6) * 2; fields = [U2(f, ao)]
                                for b in (15, 14, 13, 12):                # fields before the address offset
                                    if cf >> b & 1: fields.append(None)
                                # the address offset is the field after shape/link-id/width/guidance/street-name
                                idx = 1 + sum(1 for b in (15, 14, 13, 12) if cf >> b & 1)
                                rec = U2(f, ao + 2 * idx) * 2
                                admin = U2(f, rec + 4) * 2
                                ok = nf[admin + 14: admin + 16] == b"A=" or nf[admin + 16: admin + 18] == b"A="
                                good_ref += ok; bad_ref += not ok; break
                if attr >> 12 == 7 and attr & 0x80: cls7 += 1
                q += size
    frac = with_sa / tot if tot else 0
    check("L0 street address info on named roads", frac >= 0.5, f"{with_sa:,} of {tot:,} MultiLinks ({frac:.0%})")
    check("L0 address records point at 'A=' names", with_sa == 0 and False or (good_ref > 0 and bad_ref <= good_ref // 20),
          f"{good_ref} ok, {bad_ref} bad of sampled")
    check("no routable road class 7 (private road)", cls7 == 0, f"{cls7:,} navigable MultiLinks with class 7")
    # 12 detail limits (parcel buffer) ---------------------------------------------------
    # level: (parcel, road frame, background frame, name frame) in bytes, from the limit set (detail_limits.py; the
    # factory set = per-level maxima of the factory 2900 ALLDATA, all 265k parcels, every one < 128 KiB).
    FMAX = LIM.fmax
    check("detail limits", True, LIM.describe())
    over = []; frame_over = {}; frame_bad = []; seen = set(); worst = {}
    for p in A.parcels():
        if p["off"] in seen: continue
        seen.add(p["off"]); L = p["level"]; fm_ = FMAX.get(L, FMAX[2])
        worst[L] = max(worst.get(L, 0), p["size"])
        if p["size"] > fm_[0]: over.append((p["size"], L, p["off"]))
        d = A.read(p["off"], 2048); nreg = U2(d, 34); fmo = 36 + 4 * nreg
        for k, nm in ((0, "road"), (1, "background"), (2, "name")):
            if U4(d, fmo + 6 * k) == 0xFFFFFFFF: continue
            fs = U2(d, fmo + 6 * k + 4) * 2
            if fs > fm_[k + 1]: frame_over[(L, nm)] = frame_over.get((L, nm), 0) + 1
            if fs > 131070: frame_bad.append((L, nm, fs))
    over.sort(reverse=True)
    check("parcel sizes within per-level maximum (all < 128 KiB)", not over,
          ("%d over: " % len(over) + ", ".join("L%d %d B" % (L, sz) for sz, L, _ in over[:6])) if over
          else "largest per level " + " ".join("L%d %d" % (k, worst[k]) for k in sorted(worst)))
    check("frames within KIWI size field", not frame_bad, "; ".join(map(str, frame_bad[:5])) or
          ("frames above per-level max (detail, not a failure): " +
           ", ".join("L%d %s %d" % (L, nm, n) for (L, nm), n in sorted(frame_over.items())) if frame_over else "all within limits"))
    # 14 background frames within factory per-level max (Disc 3 crashed zooming out from Ellenbrook:
    # L1 park frame 77,700 B / 1,317 polygons vs factory max 42,442 B; city L0 building frames up to 3.4x)
    bg_over = sorted(((n_, L) for (L, nm), n_ in frame_over.items() if nm == "background"), key=lambda t: t[1])
    check("background frames within per-level maximum", not bg_over,
          ", ".join("L%d: %d frames" % (L, n_) for n_, L in bg_over) or "all within limits")
    # name frames L0-L4 (national build reached 37,696 B at L0 vs factory 15,774); L5/L6 tiny frames are detail only
    nm_over = sorted(((n_, L) for (L, nm), n_ in frame_over.items() if nm == "name" and L <= 4), key=lambda t: t[1])
    check("name frames L0-L4 within per-level maximum", not nm_over,
          ", ".join("L%d: %d frames" % (L, n_) for n_, L in nm_over) or "all within limits")
    # 13 object counts per parcel ---------------------------------------------------------
    OMAX = LIM.omax
    oover = []; seen = set(); worst = {}
    for p in A.parcels(set(OMAX)):
        if p["off"] in seen: continue
        seen.add(p["off"]); d = A.read(p["off"], p["size"]); nreg = U2(d, 34); fmo = 36 + 4 * nreg
        ro, rs = U4(d, fmo), U2(d, fmo + 4) * 2
        if ro == 0xFFFFFFFF or not rs: continue
        f = d[ro * 2: ro * 2 + rs]; mls = nodes = pts = 0
        for i in range(16):
            off, cnt = U2(f, 8 + 4 * i), U2(f, 10 + 4 * i) & 0xFFF
            if off == 0xFFFF: continue
            q = off * 2 + 2
            for _ in range(cnt):
                mg = U4(f, q); size = ((mg >> 16) & 0xFFF) * 2; hsz = (mg & 0xFF) * 2
                nn = U2(f, q + 4) & 0x7FF; shw = U2(f, q + 6); mls += 1; nodes += nn
                s_, e_ = q + hsz, q + hsz + shw * 2
                while s_ < e_: n_ = U2(f, s_) & 0x3FF; pts += 1 + n_; s_ += 6 + 2 * n_
                if not size: break
                q += size
        L = p["level"]; w = worst.setdefault(L, [0, 0, 0])
        for k, v in enumerate((mls, nodes, pts)): w[k] = max(w[k], v)
        for k, (v, nm) in enumerate(zip((mls, nodes, pts), ("MultiLinks", "nodes", "shape points"))):
            if v > OMAX[L][k]: oover.append((L, nm, v, OMAX[L][k], A.slot_box(p)))
    where = lambda b: "%.3f-%.3f E %.3f-%.3f S" % (b[0], b[2], -b[3], -b[1])
    check("road objects per parcel within maximum", not oover,
          ("%d over: " % len(oover) + ", ".join("L%d %s %d (limit %d) at %s" % (L, nm, v, lim, where(b)) for L, nm, v, lim, b
                                                in sorted(oover, key=lambda o: -o[2])[:6])) if oover
          else "largest " + " ".join("L%d %d/%d/%d" % (k, *worst[k]) for k in sorted(worst)))
    # 9 audit ------------------------------------------------------------------------------
    if "--skip-audit" in sys.argv: check("content audit", True, "skipped")
    else:
        r = subprocess.run([sys.executable, os.path.join(HERE, "iso_audit.py"), cand_p, fact_p], capture_output=True, text=True)
        last = [l for l in r.stdout.splitlines() if l.startswith("RESULT")]
        check("content audit (iso_audit.py)", r.returncode == 0, last[0] if last else r.stderr[-200:])
    # 11 disc log -------------------------------------------------------------------------
    lp = sys.argv[sys.argv.index("--disc-log") + 1] if "--disc-log" in sys.argv else os.path.join(HERE, "DISC_LOG.md")
    if "--no-disc-log" in sys.argv: check("disc log", True, "skipped (not for the car)")
    elif not os.path.exists(lp): check("disc log readable", False, lp)
    else:
        rows = disc_log(lp); burned = max((r["disc"] for r in rows), default=-1)
        want = int(sys.argv[sys.argv.index("--disc") + 1]) if "--disc" in sys.argv else burned + 1
        tag = vt.decode("latin-1")[len("COMMENT=ver."):-1]
        check("disc number is new", want > burned, f"disc {want}, last logged {burned}")
        nn = want - 1   # DISC_LOG rule: Disc 1 = V00, Disc 2 = V01, ...
        check("VERSION.TXT Vnn = disc number - 1", tag.endswith(f"_V{nn:02d}"), f"{tag}, disc {want}")
        check("data version /nn = same nn", dvv.endswith(f"/{nn:02d}"), f"{dvv}, disc {want}")
        hit = [f"disc {r['disc']}" for r in rows if r["vt"] == tag]
        check("VERSION.TXT not used by a burned disc", not hit, f"{tag}" + (f" = {', '.join(hit)}" if hit else ""))
        hit = [f"disc {r['disc']}" for r in rows if r["dv"] == dvv]
        check("data version not used by a burned disc", not hit, f"{dvv}" + (f" = {', '.join(hit)}" if hit else ""))
        h = sha256_file(cand_p)
        hit = [f"disc {r['disc']}" for r in rows if r["sha"][0] and h.startswith(r["sha"][0]) and h.endswith(r["sha"][1])]
        check("image not identical to a burned disc", not hit, f"sha256 {h[:8]}…{h[-5:]}" + (f" = {', '.join(hit)}" if hit else ""))
    ok = all(x["ok"] for x in results)
    print("PREBURN:", "ALL PASS" if ok else "FAIL")
    if "--json" in sys.argv: json.dump(results, open(sys.argv[sys.argv.index("--json") + 1], "w"), indent=1)
    sys.exit(0 if ok else 1)
main()
