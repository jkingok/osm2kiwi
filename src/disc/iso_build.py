#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.9"
# dependencies = []
# ///
"""iso_build.py - construct a KIWI nav DVD image FROM SCRATCH, mimicking the factory master.

No file injection: every sector (ISO9660 PVD/SVD/VDST, UDF VRS, AVDPs, main+reserve VDS,
LVID, FSD, FEs, FIDs, ISO+Joliet directories, path tables, file extents, tail AVDP block)
is generated from a *layout* (tree + per-node timestamps + volume profile) and the payload
files. The layout is extracted once from the reference disc, so names, order, mastering
identity (SmartStor premaster), dates and placement rules all match it.

  layout  REF.iso -o layout.json          extract tree + volume profile from the reference
  build   layout.json OUT.iso [--put /DISC/PATH=local_file ...] [--drop /DISC/PATH ...]
          [--size-limit dvd+r|dvd-r|dvd9|none] [--version-text "COMMENT=...;"]
  verify  A.iso B.iso                     sector-by-sector compare, names differing regions

Proof of correctness: `build layout.json x.iso` with no --put reproduces the reference
image byte-for-byte (see ISO_BUILD.md).
"""
import os, sys, pathlib  # noqa: E401  kiwi-tools path bootstrap: makes every src/<area>/ importable, sets KIWI_WORK
_REPO = next((p for p in pathlib.Path(__file__).resolve().parents if (p / "pyproject.toml").is_file()), None)
if _REPO:  # this file also ships in a release folder (no repo there): Python 3.9+, standard library only
    sys.path[:0] = [str(d) for d in sorted((_REPO / "src").iterdir()) if d.is_dir() and str(d) not in sys.path]
    os.environ.setdefault("KIWI_WORK", str(_REPO.parent))  # work folder: inputs and outputs live outside the repo
import struct, sys, os, json, argparse, hashlib
SS = 2048
MAX_EXT = 0x3FFFF800              # UDF/ECMA-167 max extent length (1 GiB - 1 block)
CAP = {"dvd+r": 2295104, "dvd-r": 2298496, "dvd9": 4171712, "none": 1 << 40}

# ---------------------------------------------------------------- primitives
def both16(v): return struct.pack("<H", v) + struct.pack(">H", v)
def both32(v): return struct.pack("<I", v) + struct.pack(">I", v)
def pad(b, n, fill=b"\0"): assert len(b) <= n, (b, n); return b + fill * (n - len(b))
def crc_ccitt(data):
    crc = 0
    for byte in data:
        crc ^= byte << 8
        for _ in range(8):
            crc = ((crc << 1) ^ 0x1021) if crc & 0x8000 else (crc << 1)
            crc &= 0xFFFF
    return crc
def udf_tag(body, tid, loc, crclen=None, ver=2, serial=0):
    """body = full descriptor bytes with 16 placeholder bytes at the front."""
    b = bytearray(body)
    if crclen is None: crclen = len(b) - 16
    struct.pack_into("<HHBBHHHI", b, 0, tid, ver, 0, 0, serial, crc_ccitt(bytes(b[16:16 + crclen])), crclen, loc)
    b[4] = sum(b[0:4] + b[5:16]) & 0xFF
    return bytes(b)
def dstring(text, n):
    if not text: return b"\0" * n
    body = b"\x08" + text.encode("latin-1")
    return pad(body, n - 1) + bytes([len(body)])
def charspec(cs): return bytes([cs["type"]]) + pad(cs["info"].encode("latin-1"), 63)
def regid(r): return bytes([r["flags"]]) + pad(r["id"].encode("latin-1"), 23) + bytes.fromhex(r["suffix"])
def ts(t): return struct.pack("<HHBBBBBBBB", t["type_tz"], t["y"], t["mo"], t["d"], t["h"], t["mi"], t["s"], t["cs"], t["hus"], t["us"])
def short_ad(ln, pos): return struct.pack("<II", ln, pos)
def long_ad(ln, loc, part=0): return struct.pack("<IIH", ln, loc, part) + b"\0" * 6
def extent_ad(ln, loc): return struct.pack("<II", ln, loc)
def secs(n): return (n + SS - 1) // SS

# ---------------------------------------------------------------- layout extraction
def cmd_layout(a):
    out = layout_of(a.ref)
    json.dump(out, open(a.out, "w"), indent=1)
    print(f"layout -> {a.out}: data_start {out['volume']['places']['data_start']}, tail_gap {out['volume']['places']['tail_gap']}")

def layout_of(ref_path):
    """The layout of an image as a dict (what `layout` writes); also used by the release's splice_disc.py."""
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import iso_profile as ip
    class a: ref = ref_path
    P = ip.profile(a.ref)
    vds = {v["type"]: v for v in P["iso_vds"]}
    ref = open(a.ref, "rb")
    def raw(lba, o, n): ref.seek(lba * SS + o); return ref.read(n)
    pvd, svd = vds[1], vds[2]
    m = {x["kind"]: x for x in P["udf_vds"]["main"]}
    lvid = P["lvid_seq"][0]
    vol = {
        "iso": {k: raw(pvd["lba"], o, n).hex() for k, o, n in
                (("system_id", 8, 32), ("volume_id", 40, 32), ("volume_set_id", 190, 128), ("publisher_id", 318, 128),
                 ("preparer_id", 446, 128), ("application_id", 574, 128), ("copyright_file", 702, 37),
                 ("abstract_file", 739, 37), ("biblio_file", 776, 37), ("created", 813, 17), ("modified", 830, 17),
                 ("expires", 847, 17), ("effective", 864, 17), ("app_use", 883, 512))},
        "joliet": {k: raw(svd["lba"], o, n).hex() for k, o, n in
                   (("flags", 7, 1), ("system_id", 8, 32), ("volume_id", 40, 32), ("escape", 88, 32), ("volume_set_id", 190, 128),
                    ("publisher_id", 318, 128), ("preparer_id", 446, 128), ("application_id", 574, 128),
                    ("copyright_file", 702, 37), ("abstract_file", 739, 37), ("biblio_file", 776, 37), ("created", 813, 17),
                    ("modified", 830, 17), ("expires", 847, 17), ("effective", 864, 17), ("app_use", 883, 512))},
        "vrs": [v["id"] for v in P["udf_vrs"]],
        "udf_pvd": {k: m["PVD"][k] for k in ("vdsn", "num", "volume_id", "vsn", "max_vsn", "ilevel", "max_ilevel", "charset_list",
                    "max_charset_list", "desc_charset", "expl_charset", "app_id", "recorded", "impl_id", "impl_use", "flags")},
        "udf_pvd_volume_set_raw": m["PVD"]["volume_set_id_raw"],
        "lvd": {k: m["LVD"][k] for k in ("vdsn", "desc_charset", "lv_id", "domain", "impl_id", "impl_use")},
        "pd": {k: m["PD"][k] for k in ("vdsn", "flags", "part_num", "contents", "contents_use", "access", "start", "impl_id", "impl_use")},
        "iuvd": {k: m["IUVD"][k] for k in ("vdsn", "impl_id", "lvi_charset", "lv_id", "info1", "info2", "info3", "lvi_impl_id", "lvi_impl_use")},
        "usd": {"vdsn": m["USD"]["vdsn"],
                # premaster quirk: bytes after the 24-B USD are not zero (stale IUVD residue); kept verbatim
                "tail_main": raw(m["USD"]["lba"], 24, SS - 24).hex(),
                "tail_reserve": raw(next(x for x in P["udf_vds"]["reserve"] if x["kind"] == "USD")["lba"], 24, SS - 24).hex()},
        "lvid": {k: lvid[k] for k in ("recorded", "integrity_type", "unique_id", "lvcu_rest", "impl_id", "min_read", "min_write", "max_write", "iu_rest")},
        "fsd": {k: P["fsd"][k] for k in ("recorded", "ilevel", "max_ilevel", "charset_list", "max_charset_list", "fs_num", "fsd_num",
                "lvi_charset", "lv_id", "fs_charset", "fs_id", "copyright", "abstract", "domain")} |
               {"copyright_raw": raw(P["fsd"]["lba"], 336, 32).hex(), "abstract_raw": raw(P["fsd"]["lba"], 368, 32).hex()},
        "fe": {k: P["udf_tree"][0]["fe"][k] for k in ("uid", "gid", "perm", "links", "checkpoint", "impl_id")} |
              {"icb": P["udf_tree"][0]["fe"]["icb"]},
        "places": {"main_vds": P["avdp"]["256"]["main"]["loc"], "reserve_vds": P["avdp"]["256"]["reserve"]["loc"],
                   "vds_len": P["avdp"]["256"]["main"]["len"], "lvid": m["LVD"]["integrity"]["loc"],
                   "lvid_len": m["LVD"]["integrity"]["len"], "fsd_len": m["LVD"]["fsd"]["len"],
                   "avdp": 256, "partition_start": m["PD"]["start"],
                   "udf_dir_start_lb": min(x["fe"]["ads"][0]["pos"] for x in P["udf_tree"] if x["fe"]["icb"]["ftype"] == 4),
                   "data_start": min(x["fe"]["ads"][0]["pos"] for x in P["udf_tree"] if x["fe"]["icb"]["ftype"] == 5) + m["PD"]["start"],
                   "tail_gap": None},
    }
    # tree: UDF order + timestamps; ISO name + ISO date from ISO tree (matched by extent)
    iso_by_ext, iso_dir_by_ext, jol_dir_by_ext = {}, {}, {}
    for d in P["iso_tree"]:
        iso_dir_by_ext[d["extent"]] = d
        for r in d["records"]:
            if r["name"] not in ("\\0", "\\1"): iso_by_ext.setdefault((r["extent"], r["flags"] & 2), r)
    udf = {x["path"]: x for x in P["udf_tree"]}
    # map UDF dir path -> ISO dir record via parallel walk on names
    def iso_children(iso_ext):
        return [r for r in iso_dir_by_ext[iso_ext]["records"] if r["name"] not in ("\\0", "\\1")]
    def build(path, iso_ext, iso_date):
        x = udf[path or "/"]; fe = x["fe"]
        node = {"name": path.rsplit("/", 1)[-1], "dir": fe["icb"]["ftype"] == 4,
                "udf_unique_id": fe["unique_id"], "udf_times": [fe["atime"], fe["mtime"], fe["attrtime"]],
                "iso_date": iso_date}
        if node["dir"]:
            node["iso_dir_date"] = iso_dir_by_ext[iso_ext]["records"][0]["date"]
            kids = iso_children(iso_ext); node["children"] = []
            for fid in x["fids"]:
                if fid["chars"] & 8: continue
                cp = path + "/" + fid["name"]; cfe = udf[cp]["fe"]
                if cfe["icb"]["ftype"] == 4:
                    # match ISO subdir by data placement order (BFS): use name heuristics
                    cand = [r for r in kids if r["flags"] & 2]
                    r = next((r for r in cand if r["name"] == fid["name"]), None)
                    if r is None:  # shortened name (TOYOTA_EGA -> TOYOTA~1): pair unmatched names in sorted order
                        longs = sorted(f["name"] for f in x["fids"] if not f["chars"] & 8 and f["chars"] & 2
                                       and f["name"] not in [c["name"] for c in cand])
                        shorts = sorted(c["name"] for c in cand if c["name"] not in [f["name"] for f in x["fids"]])
                        r = next(c for c in cand if c["name"] == dict(zip(longs, shorts))[fid["name"]])
                    ch = build(cp, r["extent"], r["date"]); ch["iso_name"] = r["name"]
                else:
                    r = iso_by_ext[(cfe["ads"][0]["pos"] + vol["places"]["partition_start"], 0)]
                    ch = build(cp, None, r["date"]); ch["iso_name"] = r["name"]
                    ch["size"] = cfe["info_len"]
                    ch["src"] = {"ref": [cfe["ads"][0]["pos"] + vol["places"]["partition_start"], cfe["info_len"]]}
                node["children"].append(ch)
        return node
    root_ext = struct.unpack_from("<I", bytes.fromhex(pvd["root_record"]), 2)[0]
    tree = build("", root_ext, P["iso_tree"][0]["records"][0]["date"])
    last_data = max(s + n for s, n, w in P["sector_map"] if "file data" in w)
    tail = [s for s, n, w in P["sector_map"] if w == "UDF AVDP" and s != 256]
    vol["places"]["tail_gap"] = P["sectors"] - 16 - last_data   # zero sectors between last file and tail AVDP block
    vol["places"]["tail_avdp_block"] = 16
    ref.close()
    return {"ref_image": os.path.abspath(a.ref), "volume": vol, "tree": tree}

def iso_short(name, existing, isdir, *_):
    """8.3 short name like the premaster (TOYOTA_EGA -> TOYOTA~1). Only used for NEW names."""
    base, _, ext = name.upper().partition(".")
    ok = lambda s: all(c.isalnum() or c == "_" for c in s)
    if len(base) <= 8 and len(ext) <= 3 and ok(base) and ok(ext):
        return name.upper() if isdir else f"{name.upper()};1" if "." in name else f"{name.upper()}.;1"
    stem = "".join(c for c in base if c.isalnum() or c == "_")[:6]
    for n in range(1, 10):
        cand = f"{stem}~{n}" + ("" if isdir else (f".{ext[:3]};1" if ext else ".;1"))
        if cand not in existing: return cand
    raise SystemExit(f"cannot shorten {name}")

# ---------------------------------------------------------------- builder
class N:  # node
    def __init__(s, d, parent=None):
        s.__dict__.update({k: v for k, v in d.items() if k != "children"})
        s.parent = parent
        s.children = [N(c, s) for c in d.get("children", [])] if d["dir"] else None
    def walk_dfs(s):
        yield s
        if s.dir:
            for c in s.children: yield from c.walk_dfs()
    def path(s): return "" if s.parent is None else s.parent.path() + "/" + s.name

def bfs(root):
    q = [root]; out = []
    while q:
        n = q.pop(0); out.append(n)
        if n.dir: q += [c for c in n.children]
    return out

def iso_sort_key(name):  # ECMA-119 9.3: pad name and ext with spaces, compare, then version
    nm = name.split(";")[0]; base, _, ext = nm.partition(".")
    return (base.ljust(32), ext.ljust(32))

def dir_record(extent, size, date, flags, name_bytes):
    nl = len(name_bytes); ln = 33 + nl + (1 - nl % 2)
    return (bytes([ln, 0]) + both32(extent) + both32(size) + bytes(date[:6]) + struct.pack("b", date[6]) +
            bytes([flags, 0, 0]) + both16(1) + bytes([nl]) + name_bytes + (b"\0" if nl % 2 == 0 else b""))

def pack_records(recs):
    out = bytearray()
    for r in recs:
        if len(out) % SS + len(r) > SS: out += b"\0" * (SS - len(out) % SS)
        out += r
    return bytes(out) + b"\0" * ((-len(out)) % SS)

def mkdirs(byp, dp):
    """Create directory dp (and missing parents) as the LAST child of its parent, so in UDF order and in the
    data area it comes after every factory entry. Timestamps copied from a sibling directory (or the parent)."""
    if dp in byp: return
    pp = dp.rsplit("/", 1)[0] or "/"; mkdirs(byp, pp); par = byp[pp]; nm = dp.rsplit("/", 1)[1]
    tpl = next((c for c in par.children if c.dir), par)
    n = N({"name": nm, "dir": True, "iso_name": iso_short(nm, [c.iso_name for c in par.children], True),
           "iso_date": tpl.iso_date, "iso_dir_date": getattr(tpl, "iso_dir_date", tpl.iso_date), "udf_times": tpl.udf_times,
           "udf_unique_id": None, "size": 0, "children": []}, par)
    par.children.append(n); byp[dp] = n; print(f"  new dir {dp} (ISO {n.iso_name})")

def cmd_build(a):
    """a.layout: a layout file or dict. Library callers (splice_disc.py) may also give a.put_obj: a list of
    (disc path, obj) with obj.size and obj.copy_to(binary file), applied after a.put/a.put_dir in that order,
    and a.no_manifest to skip OUT.manifest.json."""
    L = a.layout if isinstance(a.layout, dict) else json.load(open(a.layout)); V = L["volume"]; PL = V["places"]
    root = N(L["tree"])
    byp = {n.path() or "/": n for n in root.walk_dfs()}
    for p in a.drop or []:
        n = byp[p]; n.parent.children.remove(n)
    puts = list(a.put or [])
    for spec in a.put_dir or []:   # /IDX=localdir : every local file replaces/adds the same name in that disc dir
        dp, src = spec.split("=", 1); dp = dp.rstrip("/") or "/"
        local = sorted(f for f in os.listdir(src) if os.path.isfile(os.path.join(src, f)) and not f.startswith("."))
        puts += [f"{dp}/{f}={os.path.join(src, f)}" for f in local]
        if a.prune:
            for c in list(byp[dp].children):
                if not c.dir and c.name not in local: byp[dp].children.remove(c); print(f"  pruned {dp}/{c.name}")
    puts = [(spec.split("=", 1)[0], {"path": spec.split("=", 1)[1]}) for spec in puts]
    puts += [(p, {"obj": o}) for p, o in getattr(a, "put_obj", None) or []]
    for p, src in puts:
        size = src["obj"].size if "obj" in src else os.path.getsize(src["path"])
        if p in byp:
            n = byp[p]; n.src = src; n.size = size
        else:  # new file: append to parent's UDF order (creating new parent dirs at the END of their parent)
            mkdirs(byp, p.rsplit("/", 1)[0] or "/")
            par = byp[p.rsplit("/", 1)[0] or "/"]; nm = p.rsplit("/", 1)[1]
            sib = [c.iso_name for c in par.children]
            tpl = next((c for c in par.children if not c.dir), None) or next(c for c in par.parent.children if not c.dir)  # timestamps from a sibling (or parent's sibling file for a new dir)
            n = N({"name": nm, "dir": False, "iso_name": iso_short(nm, sib, False), "iso_date": tpl.iso_date,
                   "udf_times": tpl.udf_times, "udf_unique_id": None, "size": size, "src": src}, par)
            par.children.append(n); byp[p] = n
    if a.version_text is not None:
        vt = os.path.join(os.path.dirname(os.path.abspath(a.out)), "VERSION.TXT.build")
        open(vt, "wb").write(a.version_text.encode("ascii"))
        n = byp["/VERSION.TXT"]; n.src = {"path": vt}; n.size = os.path.getsize(vt)

    nodes = list(root.walk_dfs()); dirs = [n for n in nodes if n.dir]; files = [n for n in nodes if not n.dir]
    PS = PL["partition_start"]
    # unique ids: root 0, others BFS from 16 (as reference) unless all match the layout
    for i, n in enumerate(bfs(root)): n.uid_new = 0 if i == 0 else 15 + i
    # FE locations: lb 2.. DFS pre-order (FSD lb0, TD lb1)
    for i, n in enumerate(nodes): n.fe_lb = 2 + i
    # UDF directory FIDs (need FE lbs only)
    def fids(n):
        recs = []
        def fid(chars, icb_lb, name):
            nm = (b"\x08" + name.encode("latin-1")) if name else b""
            body = bytearray(38 + len(nm)); struct.pack_into("<HBB", body, 16, 1, chars, len(nm))
            body[20:36] = long_ad(SS, icb_lb); struct.pack_into("<H", body, 36, 0); body[38:] = nm
            body += b"\0" * ((-len(body)) % 4)
            return body
        recs.append(fid(0x0A, (n.parent or n).fe_lb, ""))
        for c in n.children: recs.append(fid(0x02 if c.dir else 0x00, c.fe_lb, c.name))
        return recs
    for n in dirs: n.fid_recs = fids(n); n.udf_len = sum(len(r) for r in n.fid_recs)
    dir_start = PL["udf_dir_start_lb"]
    if dir_start < 2 + len(nodes): dir_start = (2 + len(nodes) + 31) // 32 * 32
    lb = dir_start
    for n in bfs(root):
        if n.dir: n.udf_dir_lb = lb; lb += secs(n.udf_len)
    udf_dir_end = PS + lb
    # ISO + Joliet directories: path-table order (level, parent no., name)
    def pt_order(name_of):
        order = [root]; i = 0
        while i < len(order):
            n = order[i]; i += 1
            order += sorted([c for c in n.children if c.dir], key=lambda c: name_of(c))
        return order
    iso_order = pt_order(lambda c: iso_sort_key(c.iso_name))
    jol_order = pt_order(lambda c: c.name.encode("utf-16-be"))
    def iso_dir_sizes(order, joliet):
        for n in order:
            recs = [dir_record(0, 0, n.iso_dir_date, 2, b"\0"), dir_record(0, 0, n.iso_dir_date, 2, b"\1")]
            for c in n.children:
                nb = (c.name + ("" if c.dir else ";1")).encode("utf-16-be") if joliet else c.iso_name.encode("latin-1")
                recs.append(dir_record(0, 0, c.iso_date, 2 if c.dir else 0, nb))
            setattr(n, "jsize" if joliet else "isize", len(pack_records(recs)))
    iso_dir_sizes(iso_order, False); iso_dir_sizes(jol_order, True)
    def pt_bytes(order, joliet, big):
        idx = {id(n): i + 1 for i, n in enumerate(order)}; out = bytearray()
        for n in order:
            if n is root: nm = b"\0"
            else: nm = n.name.encode("utf-16-be") if joliet else n.iso_name.encode("latin-1")
            ext = n.jext if joliet else n.iext; par = idx[id(n.parent or n)]
            out += bytes([len(nm), 0]) + struct.pack(">IH" if big else "<IH", ext, par) + nm + (b"\0" if len(nm) % 2 else b"")
        return bytes(out)
    for n in iso_order: n.iext = 0
    for n in jol_order: n.jext = 0
    ipt = len(pt_bytes(iso_order, False, False)); jpt = len(pt_bytes(jol_order, True, False))
    iso_meta = 2 * secs(ipt) + 2 * secs(jpt) + sum(secs(n.isize) for n in iso_order) + sum(secs(n.jsize) for n in jol_order)
    data_start = max(PL["data_start"], udf_dir_end + iso_meta)
    p = data_start - iso_meta
    iL, iM = p, p + secs(ipt); p += 2 * secs(ipt)
    jL, jM = p, p + secs(jpt); p += 2 * secs(jpt)
    for n in iso_order: n.iext = p; p += secs(n.isize)
    for n in jol_order: n.jext = p; p += secs(n.jsize)
    assert p == data_start
    # file extents, DFS pre-order of UDF order
    p = data_start
    for n in files: n.lba = p; p += secs(n.size)
    data_end = p
    total = (data_end + PL["tail_gap"] + PL["tail_avdp_block"] + 15) // 16 * 16
    tail0 = total - PL["tail_avdp_block"]
    part_len = (total - 1) - PS
    cap = CAP[a.size_limit]
    print(f"layout: FEs {len(nodes)} (lb 2..{1+len(nodes)}), UDF dirs lb {dir_start}..{lb-1}, ISO meta {data_start-iso_meta}..{data_start-1}, "
          f"data {data_start}..{data_end-1}, tail AVDP {tail0}..{total-1}")
    print(f"image: {total:,} sectors = {total*SS:,} B ({total*SS/1e9:.3f} GB); limit {a.size_limit} {cap:,} sectors")
    if total > cap: raise SystemExit(f"TOO BIG for {a.size_limit}: over by {total-cap:,} sectors ({(total-cap)*SS/1e6:.1f} MB)")

    S = {}  # lba -> sector bytes
    def put(lba, data):
        for k in range(secs(len(data))): S[lba + k] = pad(data[k * SS:(k + 1) * SS], SS)
    # --- ISO9660 PVD / Joliet SVD / terminator
    def vd(t, ptsz, pl, pm, rootrec, f):
        b = bytearray(SS); b[0] = t; b[1:6] = b"CD001"; b[6] = 1
        if "flags" in f: b[7] = bytes.fromhex(f["flags"])[0]
        b[8:40] = bytes.fromhex(f["system_id"]); b[40:72] = bytes.fromhex(f["volume_id"]); b[80:88] = both32(total)
        if "escape" in f: b[88:120] = bytes.fromhex(f["escape"])
        b[120:124] = both16(1); b[124:128] = both16(1); b[128:132] = both16(SS); b[132:140] = both32(ptsz)
        struct.pack_into("<I", b, 140, pl); struct.pack_into(">I", b, 148, pm); b[156:190] = rootrec
        for k, o, n in (("volume_set_id", 190, 128), ("publisher_id", 318, 128), ("preparer_id", 446, 128),
                        ("application_id", 574, 128), ("copyright_file", 702, 37), ("abstract_file", 739, 37),
                        ("biblio_file", 776, 37), ("created", 813, 17), ("modified", 830, 17), ("expires", 847, 17),
                        ("effective", 864, 17), ("app_use", 883, 512)):
            b[o:o + n] = bytes.fromhex(f[k])
        b[881] = 1
        return bytes(b)
    put(16, vd(1, ipt, iL, iM, dir_record(root.iext, root.isize, root.iso_dir_date, 2, b"\0"), V["iso"]))
    put(17, vd(2, jpt, jL, jM, dir_record(root.jext, root.jsize, root.iso_dir_date, 2, b"\0"), V["joliet"]))
    put(18, bytes([255]) + b"CD001\x01")
    for i, ident in enumerate(V["vrs"]): put(19 + i, b"\0" + ident.encode() + b"\x01")
    # path tables + directories
    put(iL, pt_bytes(iso_order, False, False)); put(iM, pt_bytes(iso_order, False, True))
    put(jL, pt_bytes(jol_order, True, False)); put(jM, pt_bytes(jol_order, True, True))
    for joliet, order in ((False, iso_order), (True, jol_order)):
        for n in order:
            ext, size = (n.jext, n.jsize) if joliet else (n.iext, n.isize)
            par = n.parent or n; pext, psize = (par.jext, par.jsize) if joliet else (par.iext, par.isize)
            recs = [dir_record(ext, size, n.iso_dir_date, 2, b"\0"), dir_record(pext, psize, par.iso_dir_date, 2, b"\1")]
            kids = sorted(n.children, key=(lambda c: (c.name + ("" if c.dir else ";1")).encode("utf-16-be")) if joliet
                          else (lambda c: iso_sort_key(c.iso_name)))
            for c in kids:
                nb = (c.name + ("" if c.dir else ";1")).encode("utf-16-be") if joliet else c.iso_name.encode("latin-1")
                if c.dir: ce, cs = (c.jext, c.jsize) if joliet else (c.iext, c.isize)
                else: ce, cs = c.lba, c.size
                recs.append(dir_record(ce, cs, c.iso_date, 2 if c.dir else 0, nb))
            put(ext, pack_records(recs))
    # --- UDF
    def avdp(loc):
        b = bytearray(512); b[16:24] = extent_ad(PL["vds_len"], PL["main_vds"]); b[24:32] = extent_ad(PL["vds_len"], PL["reserve_vds"])
        return udf_tag(b, 2, loc)
    put(PL["avdp"], avdp(PL["avdp"]))
    for k in range(tail0, total): put(k, avdp(k))
    up, lv, pd, iu = V["udf_pvd"], V["lvd"], V["pd"], V["iuvd"]
    def vds(base):
        b = bytearray(512); struct.pack_into("<II", b, 16, up["vdsn"], up["num"]); b[24:56] = dstring(up["volume_id"], 32)
        struct.pack_into("<HHHHII", b, 56, up["vsn"], up["max_vsn"], up["ilevel"], up["max_ilevel"], up["charset_list"], up["max_charset_list"])
        b[72:200] = bytes.fromhex(V["udf_pvd_volume_set_raw"]); b[200:264] = charspec(up["desc_charset"]); b[264:328] = charspec(up["expl_charset"])
        b[344:376] = regid(up["app_id"]); b[376:388] = ts(up["recorded"]); b[388:420] = regid(up["impl_id"])
        b[420:484] = bytes.fromhex(up["impl_use"]); struct.pack_into("<IH", b, 484, 0, up["flags"])
        put(base, udf_tag(b, 1, base))
        b = bytearray(446); struct.pack_into("<I", b, 16, lv["vdsn"]); b[20:84] = charspec(lv["desc_charset"]); b[84:212] = dstring(lv["lv_id"], 128)
        struct.pack_into("<I", b, 212, SS); b[216:248] = regid(lv["domain"]); b[248:264] = long_ad(PL["fsd_len"], 0)
        struct.pack_into("<II", b, 264, 6, 1); b[272:304] = regid(lv["impl_id"]); b[304:432] = bytes.fromhex(lv["impl_use"])
        b[432:440] = extent_ad(PL["lvid_len"], PL["lvid"]); b[440:446] = bytes([1, 6]) + struct.pack("<HH", 1, pd["part_num"])
        put(base + 1, udf_tag(b, 6, base + 1))
        b = bytearray(512); struct.pack_into("<IHH", b, 16, pd["vdsn"], pd["flags"], pd["part_num"]); b[24:56] = regid(pd["contents"])
        b[56:184] = bytes.fromhex(pd["contents_use"]); struct.pack_into("<III", b, 184, pd["access"], PS, part_len)
        b[196:228] = regid(pd["impl_id"]); b[228:356] = bytes.fromhex(pd["impl_use"])
        put(base + 2, udf_tag(b, 5, base + 2))
        b = bytearray(512); struct.pack_into("<I", b, 16, iu["vdsn"]); b[20:52] = regid(iu["impl_id"])
        b[52:116] = charspec(iu["lvi_charset"]); b[116:244] = dstring(iu["lv_id"], 128)
        b[244:280] = dstring(iu["info1"], 36); b[280:316] = dstring(iu["info2"], 36); b[316:352] = dstring(iu["info3"], 36)
        b[352:384] = regid(iu["lvi_impl_id"]); b[384:512] = bytes.fromhex(iu["lvi_impl_use"])
        put(base + 3, udf_tag(b, 4, base + 3))
        b = bytearray(24); struct.pack_into("<II", b, 16, V["usd"]["vdsn"], 0)
        tail = V["usd"].get("tail_main" if base == PL["main_vds"] else "tail_reserve")
        put(base + 4, udf_tag(b, 7, base + 4) + (bytes.fromhex(tail) if tail else b""))
        put(base + 5, udf_tag(bytearray(512), 8, base + 5))
    vds(PL["main_vds"]); vds(PL["reserve_vds"])
    li = V["lvid"]
    b = bytearray(80 + 8 + 174); b[16:28] = ts(li["recorded"]); struct.pack_into("<I", b, 28, li["integrity_type"])
    struct.pack_into("<Q", b, 40, li["unique_id"]); b[48:72] = bytes.fromhex(li["lvcu_rest"])
    struct.pack_into("<IIII", b, 72, 1, 174, 0, part_len); o = 88
    b[o:o + 32] = regid(li["impl_id"]); struct.pack_into("<IIHHH", b, o + 32, len(files), len(dirs), li["min_read"], li["min_write"], li["max_write"])
    b[o + 46:o + 174] = bytes.fromhex(li["iu_rest"])
    put(PL["lvid"], udf_tag(b, 9, PL["lvid"])); put(PL["lvid"] + 1, udf_tag(bytearray(512), 8, PL["lvid"] + 1))
    f = V["fsd"]; b = bytearray(512); b[16:28] = ts(f["recorded"])
    struct.pack_into("<HHIIII", b, 28, f["ilevel"], f["max_ilevel"], f["charset_list"], f["max_charset_list"], f["fs_num"], f["fsd_num"])
    b[48:112] = charspec(f["lvi_charset"]); b[112:240] = dstring(f["lv_id"], 128); b[240:304] = charspec(f["fs_charset"])
    b[304:336] = dstring(f["fs_id"], 32); b[336:368] = bytes.fromhex(f["copyright_raw"]) if "copyright_raw" in f else dstring(f["copyright"], 32)
    b[368:400] = bytes.fromhex(f["abstract_raw"]) if "abstract_raw" in f else dstring(f["abstract"], 32)  # empty dstring stored as 08..01
    b[400:416] = long_ad(SS, root.fe_lb); b[416:448] = regid(f["domain"])
    put(PS, udf_tag(b, 256, 0)); put(PS + 1, udf_tag(bytearray(512), 8, 1))
    fe0 = V["fe"]; icb = fe0["icb"]
    for n in nodes:
        if n.dir: length, ads = n.udf_len, [(n.udf_len, n.udf_dir_lb)]
        else:
            length, ads, left, pos = n.size, [], n.size, n.lba - PS
            while left > 0:
                c = min(left, MAX_EXT); ads.append((c, pos)); left -= c; pos += secs(c)
        b = bytearray(176 + 8 * len(ads))
        struct.pack_into("<IHHHBB", b, 16, icb["prior"], icb["strategy"], icb["param"], icb["max"], 0, 4 if n.dir else 5)
        struct.pack_into("<H", b, 34, icb["flags"])
        struct.pack_into("<IIIHBBI", b, 36, fe0["uid"], fe0["gid"], fe0["perm"], fe0["links"], 0, 0, 0)
        struct.pack_into("<QQ", b, 56, length, secs(length))
        b[72:84], b[84:96], b[96:108] = (ts(t) for t in n.udf_times)
        struct.pack_into("<I", b, 108, fe0["checkpoint"]); b[128:160] = regid(fe0["impl_id"])
        struct.pack_into("<QII", b, 160, n.uid_new, 0, 8 * len(ads))
        for k, (ln, pos) in enumerate(ads): b[176 + 8 * k:184 + 8 * k] = short_ad(ln, pos)
        put(PS + n.fe_lb, udf_tag(b, 261, n.fe_lb))
    for n in dirs:
        data = bytearray()
        for r in n.fid_recs:
            r = bytearray(r); data += udf_tag(r, 257, n.udf_dir_lb + len(data) // SS)
        put(PS + n.udf_dir_lb, bytes(data))
    for n in nodes:
        if n.udf_unique_id is not None and n.uid_new != n.udf_unique_id:
            print(f"  note: unique id {n.path() or '/'} {n.udf_unique_id} -> {n.uid_new}")
    # --- write image
    ref = open(L["ref_image"], "rb") if any("ref" in n.src for n in files) else None
    with open(a.out, "wb") as w:
        w.truncate(total * SS)
        for lba in sorted(S): w.seek(lba * SS); w.write(S[lba])
        for n in files:
            w.seek(n.lba * SS); left = n.size
            if "obj" in n.src: n.src["obj"].copy_to(w); continue
            if "ref" in n.src: r = ref; r.seek(n.src["ref"][0] * SS)
            else: r = open(n.src["path"], "rb")
            while left > 0:
                c = r.read(min(left, 1 << 23)); assert c, n.path(); w.write(c); left -= len(c)
            # tail of last sector is zero (truncate already zero-filled)
    if ref: ref.close()
    if getattr(a, "no_manifest", False): print(f"wrote {a.out}"); return total
    man = {"image": os.path.abspath(a.out), "sectors": total, "files": [
        {"path": n.path(), "lba": n.lba, "size": n.size, "src": n.src} for n in files]}
    json.dump(man, open(a.out + ".manifest.json", "w"), indent=1)
    print(f"wrote {a.out} and {a.out}.manifest.json")
    return total

def cmd_verify(a):
    A, B = open(a.a, "rb"), open(a.b, "rb")
    sa, sb = os.path.getsize(a.a), os.path.getsize(a.b)
    print(f"sizes {sa:,} vs {sb:,}")
    lba = 0; diffs = []; run = None; blk = 1 << 24
    while True:
        x, y = A.read(blk), B.read(blk)
        if not x and not y: break
        if x != y:
            for k in range(0, max(len(x), len(y)), SS):
                if x[k:k + SS] != y[k:k + SS]:
                    s = lba + k // SS
                    if run and run[1] == s - 1: run[1] = s
                    else:
                        run = [s, s]; diffs.append(run)
        lba += blk // SS
    if not diffs: print("IDENTICAL"); return
    print(f"{len(diffs)} differing runs:"); [print(f"  sectors {s}..{e}") for s, e in diffs[:50]]
    sys.exit(1)

if __name__ == "__main__":
    ap = argparse.ArgumentParser(); sp = ap.add_subparsers(dest="cmd", required=True)
    p = sp.add_parser("layout"); p.add_argument("ref"); p.add_argument("-o", "--out", required=True)
    p = sp.add_parser("build"); p.add_argument("layout"); p.add_argument("out")
    p.add_argument("--put", action="append", help="/DISC/PATH=local_file (replace or add)")
    p.add_argument("--put-dir", action="append", help="/DISC/DIR=local_dir (replace/add every file in it)")
    p.add_argument("--prune", action="store_true", help="with --put-dir: drop disc files the local dir lacks")
    p.add_argument("--drop", action="append")
    p.add_argument("--size-limit", default="dvd+r", choices=list(CAP)); p.add_argument("--version-text")
    p = sp.add_parser("verify"); p.add_argument("a"); p.add_argument("b")
    a = ap.parse_args()
    {"layout": cmd_layout, "build": cmd_build, "verify": cmd_verify}[a.cmd](a)
