#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.13"
# dependencies = []
# ///
"""iso_audit.py - check a candidate disc image for leftover factory (TomTom-derived) content.

  python3 iso_audit.py CANDIDATE.iso FACTORY.iso [--json out.json]

1. File-level: every file on the candidate is compared with the factory file of the same path.
   Files identical to the factory are only OK if they are on the ALLOWED list (firmware, voice,
   pictographs, splash bitmaps, format/spec manifests - no map content).
2. Block-level: every 2048-B block of the map files (ALLDATA, REGION, INDEXDAT, IDX/*) is hashed
   and looked up in a hash set of the factory map files' blocks (2048-B aligned). Zero/constant
   blocks are ignored, as are short-period filler blocks and the reviewed EXEMPT_BLOCKS. Catches factory parcels that were copied (e.g. `cp ALLDATA.KWI` + append).
   Limitation: factory data copied to a non-2048-aligned offset is not detected.
3. Image checks: the ISO 9660 and UDF anchors, and that the image fits a single-layer DVD.
Exit 0 = clean, 1 = factory content found.
"""
import os, sys, pathlib  # noqa: E401  kiwi-tools path bootstrap: makes every src/<area>/ importable, sets KIWI_WORK
_REPO = next(p for p in pathlib.Path(__file__).resolve().parents if (p / "pyproject.toml").is_file())
sys.path[:0] = [str(d) for d in sorted((_REPO / "src").iterdir()) if d.is_dir() and str(d) not in sys.path]
os.environ.setdefault("KIWI_WORK", str(_REPO.parent))  # work folder: inputs and outputs live outside the repo
import sys, os, json, hashlib, struct
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from iso_read import ISO
SS = 2048; CAP = 2295104
ALLOWED = {"/LOADING.KWI", "/DICVCE56.KWI", "/SPEC.KWI", "/METADATA.KWI", "/PCT2MNG.KWI", "/PCT2DAT.KWI",
           "/PCT256D.KWI", "/KPCT2DT.KWI", "/KPCT256.KWI", "/KGRA256.KWI", "/GRA256D.KWI", "/VAR256D.KWI",
           "/VIRTUAL0.DAT", "/VIRTUAL1.DAT", "/VERSION.TXT", "/COVERAGE.TXT", "/COVERAGE.BIN",
           # Denso's 44-genre POI category menu (multilingual names), kept unchanged by choice
           # 2026-11-27: menu structure, not map content.
           "/IDX/ARGSR001.IDX",
           # Disc 3 factory-layout index: the 9-zone state menu and zone lists (state names, zone codes, IDX file
           # names; no map content), parsed from the disc and rewritten byte-identically by zones.py.
           "/IDX/ZONESEL.IDX", "/IDX/ZNSADSRC.IDX", "/IDX/ZNITSSRC.IDX", "/IDX/ZNFWYSRC.IDX",
           "/IDX/ZNPOISRC.IDX", "/IDX/ZNARCSRC.IDX"}
# Single factory-identical blocks accepted on review: (path, offset, blake2b-8 of the block) -> reason.
# Hash-keyed, so any change to the block makes it count again.
EXEMPT_BLOCKS = {
    ("/ALLDATA.KWI", 0x1000, "ef06911ad06b1d2f"): "rec30 language/region table (eng ger fre spa ita dut swe dan + aus), "
                                     "mirrors METADATA.KWI; format metadata, not map content (2026-11-27)",
    ("/INDEXDAT.KWI", 0x800, "15836e5113e2d924"): "factory-layout index manifest: POI-info records of the empty "
                                     "non-WA zones (file names, zone bboxes, frame sizes); structure, not map content (2026-11-29)",
}
# Denso system tail of ALLDATA.KWI: Mgmt Header records 4, 6, 7, 21, 27 (KFE: Parameters, Graphic,
# Voice, Management 21, Ext Picture data) = everything from rec 4 to the end of the factory file.
# recs 4, 6, 7 (549 MB) and 27 are byte-identical on the 2014 (2410), 2017 (2900) and V25 discs;
# rec 21 (2-bit cell mask, 63,744 B) differs in 912 bytes between releases. Carried verbatim by kiwi_compact.py (no --drop-tail)
# because the head unit draws nothing without them (first car test, 2026-11-27; ISO_COMPARE.md).
# Only exempt at/after the candidate's own rec 4, and only when the factory span is known to hold no map: pinned by
# the sha256 of the 2900 span; for any other factory disc (the 2014 2410 has its own rec 21 and other record places),
# shown from that disc's own tables (no parcel or parcel management information at or after its rec 4) and only when
# the candidate's span is a byte-for-byte copy of it (disc_bind.py finishes the common map with each disc's own tail).
DENSO_TAIL_SHA256 = "8727ed4581346ee7"
def map_end(iso, lba, ln):
    """End of the last parcel or parcel management information in the factory ALLDATA, from its own tables."""
    from disc_params import Slice, structure
    from kiwi_levels import Alldata
    A = Alldata(Slice(iso.f, lba * SS, ln))
    keep = structure(A, ln)[0]
    return max([o + n for o, n in keep[1:]] + [p['off'] + p['size'] for p in A.parcels()])
def same_span(cand, clba, clen, c_lo, fact, flba, flen, f_lo):
    """The candidate ALLDATA from c_lo is the factory ALLDATA from f_lo, byte for byte (then zero padding only)."""
    n = flen - f_lo
    if clen - c_lo < n: return False
    pos = 0
    while pos < n:
        k = min(1 << 24, n - pos)
        cand.f.seek(clba * SS + c_lo + pos); fact.f.seek(flba * SS + f_lo + pos)
        if cand.f.read(k) != fact.f.read(k): return False
        pos += k
    cand.f.seek(clba * SS + c_lo + n)
    return not cand.f.read(clen - c_lo - n).strip(b"\0")
def mgmt_rec_off(read, rec):
    v, = struct.unpack(">I", read(2048 + 18 * (rec - 1), 4))
    return None if v in (0, 0xFFFFFFFF) else (v >> 8) * SS + (v & 0x3F) * 32
def denso_tail(iso, lba, ln):
    """(start offset, set of block hashes) of the factory ALLDATA Denso tail, verified by sha256."""
    def read(o, n): iso.f.seek(lba * SS + o); return iso.f.read(n)
    lo = mgmt_rec_off(read, 4)
    if lo is None: return None, set(), False
    h = hashlib.sha256(); iso.f.seek(lba * SS + lo); left = ln - lo
    while left > 0:
        b = iso.f.read(min(left, 1 << 24)); h.update(b); left -= len(b)
    pinned = h.hexdigest().startswith(DENSO_TAIL_SHA256)
    if not pinned and map_end(iso, lba, ln) > lo: return None, set(), False
    first = -(-lo // SS) * SS                       # whole blocks only (block at lo also holds parcel bytes)
    return lo, {hh for off, hh in blocks(iso, lba + first // SS, ln - first)}, pinned

def periodic(b):
    """True for structural filler: the block (trailing zeros stripped) repeats a pattern of <= 16 bytes."""
    t = b.rstrip(b"\0")
    if not t: return True
    for n in range(1, 17):
        if len(t) >= n and t == (t[:n] * (len(t) // n + 1))[:len(t)]: return True
    return False
def allowed(p): return p in ALLOWED or p.startswith("/COVERAGE/")
def is_map(p): return p in ("/ALLDATA.KWI", "/REGION.KWI", "/INDEXDAT.KWI") or p.startswith("/IDX/")

def files(iso):
    out = {}
    for path, size, isdir in iso.walk():
        if not isdir: out[path.upper()] = iso.find(path)
    return out

def blocks(iso, lba, length):
    iso.f.seek(lba * SS); left = length; off = 0
    while left > 0:
        buf = iso.f.read(min(left, 1 << 24)); left -= len(buf)
        for k in range(0, len(buf) - SS + 1, SS):
            b = buf[k:k + SS]
            if periodic(b): continue                  # zero / constant / short-period filler (e.g. ffffffff0000)
            yield off + k, hashlib.blake2b(b, digest_size=8).digest()
        off += len(buf)

def main():
    cand, fact = ISO(sys.argv[1]), ISO(sys.argv[2]); C, F = files(cand), files(fact)
    rep = {"identical_allowed": [], "identical_FORBIDDEN": [], "new_or_changed": [], "block_hits": {}, "image": {}}
    for p, (lba, ln) in sorted(C.items()):
        if p in F and F[p][1] == ln:
            cand.f.seek(lba * SS); fact.f.seek(F[p][0] * SS); same = True; left = ln
            while left > 0 and same:
                n = min(left, 1 << 24); same = cand.f.read(n) == fact.f.read(n); left -= n
            if same:
                (rep["identical_allowed"] if allowed(p) else rep["identical_FORBIDDEN"]).append(p); continue
        rep["new_or_changed"].append(p)
    H = set()
    for p, (lba, ln) in F.items():
        if is_map(p): H.update(h for _, h in blocks(fact, lba, ln))
    print(f"factory map blocks hashed: {len(H):,}")
    tail_lo, TAILH, pinned = denso_tail(fact, *F["/ALLDATA.KWI"]) if "/ALLDATA.KWI" in F else (None, set(), False)
    c_tail = None
    if "/ALLDATA.KWI" in C and TAILH:
        cl = C["/ALLDATA.KWI"][0]
        def cread(o, n): cand.f.seek(cl * SS + o); return cand.f.read(n)
        c_tail = mgmt_rec_off(cread, 4)
        if c_tail is not None and not pinned and not same_span(cand, *C["/ALLDATA.KWI"], c_tail, fact,
                                                                 *F["/ALLDATA.KWI"], tail_lo):
            c_tail = None                           # not a verbatim copy of this disc's own tail: no exemption
    rep["denso_tail"] = {"factory_rec4": tail_lo, "candidate_rec4": c_tail, "exempt_blocks": 0}
    if c_tail is not None and not pinned: rep["denso_tail"]["checked"] = "no map at or after factory rec 4; copied verbatim"
    for p in rep["new_or_changed"]:
        if not is_map(p): continue
        lba, ln = C[p]; hits = tot = 0; first = None
        for off, h in blocks(cand, lba, ln):
            tot += 1
            if h in H and p == "/ALLDATA.KWI" and c_tail is not None and off >= c_tail and h in TAILH:
                rep["denso_tail"]["exempt_blocks"] += 1; continue
            if h in H and (p, off, h.hex()) not in EXEMPT_BLOCKS:
                hits += 1; first = off if first is None else first
        rep["block_hits"][p] = {"blocks": tot, "factory_blocks": hits, "first_hit_offset": first}
    n = os.path.getsize(sys.argv[1]) // SS; f = cand.f
    f.seek(16 * SS); pvd = f.read(6) == b"\x01CD001"
    av = []
    for s in (256, n - 1):
        f.seek(s * SS); t = struct.unpack("<HHBBHHHI", f.read(16)); av.append(t[0] == 2 and t[7] == s)
    rep["image"] = {"sectors": n, "fits_dvd+r": n <= CAP, "spare_sectors": CAP - n, "pvd": pvd, "avdp_256_and_last": all(av)}
    bad = rep["identical_FORBIDDEN"] or any(v["factory_blocks"] for v in rep["block_hits"].values()) or \
          not all([pvd, all(av), n <= CAP])
    print(f"identical to factory, allowed ({len(rep['identical_allowed'])}): {', '.join(rep['identical_allowed'])}")
    print(f"identical to factory, NOT allowed: {rep['identical_FORBIDDEN'] or 'none'}")
    for p, v in rep["block_hits"].items():
        print(f"  {p}: {v['factory_blocks']:,} of {v['blocks']:,} blocks match factory" + (f" (first at +{v['first_hit_offset']:#x})" if v['factory_blocks'] else ""))
    print(f"Denso ALLDATA tail (recs 4/6/7/21/27): {rep['denso_tail']}")
    print(f"image: {rep['image']}")
    print("RESULT:", "FACTORY CONTENT FOUND" if bad else "CLEAN")
    if "--json" in sys.argv: json.dump(rep, open(sys.argv[sys.argv.index("--json") + 1], "w"), indent=1)
    sys.exit(1 if bad else 0)
main()
