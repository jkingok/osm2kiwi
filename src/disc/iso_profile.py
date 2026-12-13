#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.9"
# dependencies = []
# ///
"""iso_profile.py - dump EVERY structural field of a UDF-bridge (ISO9660+Joliet+UDF 1.02) DVD image.

Produces a JSON "profile" used by iso_build.py to mimic the reference disc exactly:
volume descriptors (PVD/SVD/VDST), UDF VRS, AVDPs, main+reserve VDS (PVD/IUVD/PD/LVD/USD/TD),
LVID, FSD, path tables, directory records (ISO+Joliet), UDF FE/FID, and the sector map
(where every structure and every file extent sits, in order).

Usage: python3 iso_profile.py <image.iso> [out.json]
"""
import os, sys, pathlib  # noqa: E401  kiwi-tools path bootstrap: makes every src/<area>/ importable, sets KIWI_WORK
_REPO = next((p for p in pathlib.Path(__file__).resolve().parents if (p / "pyproject.toml").is_file()), None)
if _REPO:  # this file also ships in a release folder (no repo there): Python 3.9+, standard library only
    sys.path[:0] = [str(d) for d in sorted((_REPO / "src").iterdir()) if d.is_dir() and str(d) not in sys.path]
    os.environ.setdefault("KIWI_WORK", str(_REPO.parent))  # work folder: inputs and outputs live outside the repo
import struct, sys, json, os
SS = 2048

def u16(b, o): return struct.unpack_from("<H", b, o)[0]
def u32(b, o): return struct.unpack_from("<I", b, o)[0]
def u64(b, o): return struct.unpack_from("<Q", b, o)[0]
def s(b): return b.decode("latin-1")
def strip(b): return s(b).rstrip(" \x00")

def iso_date17(b):  # PVD dec-datetime
    return {"text": s(b[:16]), "tz": struct.unpack("b", b[16:17])[0]}
def iso_date7(b):
    return list(b[:6]) + [struct.unpack("b", b[6:7])[0]]

def dstring(b):
    n = b[-1]
    if n == 0: return ""
    comp = b[0]; body = b[1:n]
    if comp == 8: return s(body)
    if comp == 16: return body.decode("utf-16-be")
    return body.hex()
def charspec(b): return {"type": b[0], "info": strip(b[1:64])}
def regid(b): return {"flags": b[0], "id": strip(b[1:24]), "suffix": b[24:32].hex()}
def ts(b):
    tz = u16(b, 0)
    return {"type_tz": tz, "y": u16(b, 2), "mo": b[4], "d": b[5], "h": b[6], "mi": b[7], "s": b[8],
            "cs": b[9], "hus": b[10], "us": b[11]}
def extent_ad(b, o): return {"len": u32(b, o), "loc": u32(b, o + 4)}
def long_ad(b, o): return {"len": u32(b, o), "loc": u32(b, o + 4), "part": u16(b, o + 8), "iu": b[o + 10:o + 16].hex()}
def tag(b):
    return {"id": u16(b, 0), "ver": u16(b, 2), "serial": u16(b, 6), "crclen": u16(b, 10), "loc": u32(b, 12)}

class Img:
    def __init__(s, p):
        s.f = open(p, "rb"); s.size = os.path.getsize(p); s.nsec = s.size // SS
        s.map = []  # (start, count, what)
    def rd(s, lba, n=1):
        s.f.seek(lba * SS); return s.f.read(n * SS)
    def mark(s, lba, n, what): s.map.append([lba, n, what])

def pvd_fields(d):
    return {
        "type": d[0], "version": d[6], "flags_or_unused": d[7],
        "system_id": s(d[8:40]), "volume_id": s(d[40:72]),
        "escape": d[88:120].hex(),
        "space_size": u32(d, 80), "set_size": u16(d, 120), "seq_no": u16(d, 124), "block_size": u16(d, 128),
        "path_table_size": u32(d, 132), "L_path": u32(d, 140), "L_path_opt": u32(d, 144),
        "M_path": struct.unpack_from(">I", d, 148)[0], "M_path_opt": struct.unpack_from(">I", d, 152)[0],
        "root_record": d[156:190].hex(),
        "volume_set_id": s(d[190:318]), "publisher_id": s(d[318:446]), "preparer_id": s(d[446:574]),
        "application_id": s(d[574:702]), "copyright_file": s(d[702:739]), "abstract_file": s(d[739:776]),
        "biblio_file": s(d[776:813]),
        "created": iso_date17(d[813:830]), "modified": iso_date17(d[830:847]),
        "expires": iso_date17(d[847:864]), "effective": iso_date17(d[864:881]),
        "fs_version": d[881], "reserved882": d[882], "app_use_nonzero": d[883:1395].rstrip(b"\x00 ").hex(),
        "app_use_fill": "space" if d[883:1395] == b" " * 512 else ("zero" if not any(d[883:1395]) else "mixed"),
        "tail_nonzero": any(d[1395:]),
    }

def dir_records(img, lba, length, joliet=False):
    out = []; data = img.rd(lba, (length + SS - 1) // SS); o = 0
    while o < length:
        rl = data[o]
        if rl == 0:
            o = ((o // SS) + 1) * SS; continue
        r = data[o:o + rl]; nl = r[32]; nm = r[33:33 + nl]
        name = "\\0" if nm == b"\0" else "\\1" if nm == b"\1" else (nm.decode("utf-16-be") if joliet else s(nm))
        out.append({"off": o, "len": rl, "ear": r[1], "extent": u32(r, 2), "size": u32(r, 10),
                    "date": iso_date7(r[18:25]), "flags": r[25], "unit": r[26], "gap": r[27],
                    "volseq": u16(r, 28), "name": name, "su": r[33 + nl + ((nl + 1) % 2):].hex()})
        o += rl
    return out

def walk_iso(img, rootrec, joliet, label, acc):
    ext, size = u32(rootrec, 2), u32(rootrec, 10)
    def rec(ext, size, path):
        img.mark(ext, (size + SS - 1) // SS, f"{label} dir {path or '/'}")
        recs = dir_records(img, ext, size, joliet)
        acc.append({"path": path or "/", "extent": ext, "size": size, "records": recs})
        for r in recs:
            if r["name"] in ("\\0", "\\1"): continue
            if r["flags"] & 2: rec(r["extent"], r["size"], path + "/" + r["name"])
    rec(ext, size, "")

def path_table(img, lba, size, big=False):
    d = img.rd(lba, (size + SS - 1) // SS)[:size]; o = 0; out = []
    while o < size:
        nl = d[o]; ear = d[o + 1]
        ext = struct.unpack_from(">I" if big else "<I", d, o + 2)[0]
        par = struct.unpack_from(">H" if big else "<H", d, o + 6)[0]
        out.append({"ext": ext, "parent": par, "ear": ear, "name": d[o + 8:o + 8 + nl].hex()})
        o += 8 + nl + (nl & 1)
    return out

def udf_desc(img, lba, part_start=None):
    d = img.rd(lba); t = tag(d); i = t["id"]; r = {"lba": lba, "tag": t}
    if i == 1:
        r.update(kind="PVD", vdsn=u32(d, 16), num=u32(d, 20), volume_id=dstring(d[24:56]), vsn=u16(d, 56),
                 max_vsn=u16(d, 58), ilevel=u16(d, 60), max_ilevel=u16(d, 62), charset_list=u32(d, 64),
                 max_charset_list=u32(d, 68), volume_set_id=dstring(d[72:200]), volume_set_id_raw=d[72:200].hex(),
                 desc_charset=charspec(d[200:264]), expl_charset=charspec(d[264:328]),
                 abstract=extent_ad(d, 328), copyright=extent_ad(d, 336), app_id=regid(d[344:376]),
                 recorded=ts(d[376:388]), impl_id=regid(d[388:420]), impl_use=d[420:484].hex(),
                 predecessor=u32(d, 484), flags=u16(d, 488))
    elif i == 2:
        r.update(kind="AVDP", main=extent_ad(d, 16), reserve=extent_ad(d, 24))
    elif i == 4:
        iu = d[52:512]
        r.update(kind="IUVD", vdsn=u32(d, 16), impl_id=regid(d[20:52]), lvi_charset=charspec(iu[0:64]),
                 lv_id=dstring(iu[64:192]), info1=dstring(iu[192:228]), info2=dstring(iu[228:264]),
                 info3=dstring(iu[264:300]), lvi_impl_id=regid(iu[300:332]), lvi_impl_use=iu[332:460].hex())
    elif i == 5:
        r.update(kind="PD", vdsn=u32(d, 16), flags=u16(d, 20), part_num=u16(d, 22), contents=regid(d[24:56]),
                 contents_use=d[56:184].hex(), access=u32(d, 184), start=u32(d, 188), length=u32(d, 192),
                 impl_id=regid(d[196:228]), impl_use=d[228:356].hex())
    elif i == 6:
        mtl, npm = u32(d, 264), u32(d, 268)
        r.update(kind="LVD", vdsn=u32(d, 16), desc_charset=charspec(d[20:84]), lv_id=dstring(d[84:212]),
                 block_size=u32(d, 212), domain=regid(d[216:248]), fsd=long_ad(d, 248), map_table_len=mtl,
                 num_maps=npm, impl_id=regid(d[272:304]), impl_use=d[304:432].hex(),
                 integrity=extent_ad(d, 432), maps=d[440:440 + mtl].hex())
    elif i == 7:
        n = u32(d, 20)
        r.update(kind="USD", vdsn=u32(d, 16), extents=[extent_ad(d, 24 + 8 * k) for k in range(n)])
    elif i == 8:
        r.update(kind="TD")
    elif i == 9:
        np_, liu = u32(d, 72), u32(d, 76); o = 80
        free = [u32(d, o + 4 * k) for k in range(np_)]; o += 4 * np_
        sizes = [u32(d, o + 4 * k) for k in range(np_)]; o += 4 * np_
        iu = d[o:o + liu]
        r.update(kind="LVID", recorded=ts(d[16:28]), integrity_type=u32(d, 28), next=extent_ad(d, 32),
                 unique_id=u64(d, 40), lvcu_rest=d[48:72].hex(), num_parts=np_, free=free, sizes=sizes,
                 impl_id=regid(iu[0:32]), num_files=u32(iu, 32), num_dirs=u32(iu, 36),
                 min_read=u16(iu, 40), min_write=u16(iu, 42), max_write=u16(iu, 44), iu_rest=iu[46:].hex())
    else:
        r.update(kind=f"tag{i}", raw=d[:64].hex())
    return r

def udf_fe(img, lba, ps):
    d = img.rd(lba); t = tag(d)
    assert t["id"] in (261, 266), (lba, t)
    icb = d[16:36]; flags = u16(icb, 18); lea, lad = u32(d, 168), u32(d, 172)
    adt = flags & 7; ads = []; o = 176 + lea
    while o < 176 + lea + lad:
        if adt == 0: ads.append({"len": u32(d, o) & 0x3fffffff, "type": u32(d, o) >> 30, "pos": u32(d, o + 4)}); o += 8
        elif adt == 1: a = long_ad(d, o); ads.append(a); o += 16
        else: ads.append({"embedded": lad}); break
    return {"lba": lba, "tag": t, "icb": {"prior": u32(icb, 0), "strategy": u16(icb, 4), "param": u16(icb, 6),
            "max": u16(icb, 8), "ftype": icb[11], "parent": icb[12:18].hex(), "flags": flags},
            "uid": u32(d, 36), "gid": u32(d, 40), "perm": u32(d, 44), "links": u16(d, 48), "recfmt": d[50],
            "recattr": d[51], "reclen": u32(d, 52), "info_len": u64(d, 56), "blocks": u64(d, 64),
            "atime": ts(d[72:84]), "mtime": ts(d[84:96]), "attrtime": ts(d[96:108]), "checkpoint": u32(d, 108),
            "ea_icb": long_ad(d, 112), "impl_id": regid(d[128:160]), "unique_id": u64(d, 160),
            "lea": lea, "ea": d[176:176 + lea].hex(), "lad": lad, "ads": ads,
            "embedded": d[176 + lea:176 + lea + lad] if adt == 3 else None}

def udf_tree(img, root_icb_lb, ps, acc):
    def fe_at(lb, path):
        fe = udf_fe(img, ps + lb, ps); emb = fe.pop("embedded")
        img.mark(ps + lb, 1, f"UDF FE {path or '/'}")
        node = {"path": path or "/", "fe_lb": lb, "fe": fe}
        acc.append(node)
        if fe["icb"]["ftype"] == 4:  # directory
            if emb is not None: data = emb
            else:
                data = b""
                for a in fe["ads"]:
                    data += img.rd(ps + a["pos"], (a["len"] + SS - 1) // SS)[:a["len"]]
                    img.mark(ps + a["pos"], (a["len"] + SS - 1) // SS, f"UDF dir {path or '/'}")
            o = 0; fids = []
            while o < len(data):
                t = tag(data[o:]); assert t["id"] == 257, (path, o, t)
                lfi, liu = data[o + 19], u16(data, o + 36)
                nm = data[o + 38 + liu:o + 38 + liu + lfi]
                name = (nm[1:].decode("latin-1") if nm[:1] == b"\x08" else nm[1:].decode("utf-16-be")) if lfi else ""
                fid = {"off": o, "tag": t, "ver": u16(data, o + 16), "chars": data[o + 18], "icb": long_ad(data, o + 20),
                       "liu": liu, "iu": data[o + 38:o + 38 + liu].hex(), "comp": nm[:1].hex(), "name": name}
                fids.append(fid)
                o += (38 + liu + lfi + 3) & ~3
            node["fids"] = fids
            for fid in fids:
                if fid["chars"] & 8: continue  # parent
                fe_at(fid["icb"]["loc"], path + "/" + fid["name"])
        else:
            for a in fe["ads"]:
                if "pos" in a: img.mark(ps + a["pos"], (a["len"] + SS - 1) // SS, f"UDF file data {path}")
    fe_at(root_icb_lb, "")

def profile(path):
    img = Img(path); P = {"image": os.path.basename(path), "bytes": img.size, "sectors": img.nsec}
    P["system_area_nonzero"] = any(img.rd(0, 16)); img.mark(0, 16, "system area")
    vds = []; lba = 16
    while True:
        d = img.rd(lba)
        if d[1:6] == b"CD001":
            f = pvd_fields(d); f["lba"] = lba; vds.append(f); img.mark(lba, 1, f"ISO VD type {d[0]}")
            if d[0] == 255: lba += 1; break
        lba += 1
    P["iso_vds"] = vds
    vrs = []
    while True:
        d = img.rd(lba); ident = s(d[1:6])
        if ident in ("BEA01", "NSR02", "NSR03", "TEA01", "BOOT2", "CDW02"):
            vrs.append({"lba": lba, "id": ident, "type": d[0], "ver": d[6], "rest_nonzero": any(d[7:])})
            img.mark(lba, 1, f"UDF VRS {ident}"); lba += 1
            if ident == "TEA01": break
        else: break
    P["udf_vrs"] = vrs
    # AVDPs: 256, N-256, N-1
    av = {}
    for cand in (256, img.nsec - 256, img.nsec - 1):
        d = img.rd(cand)
        if u16(d, 0) == 2 and u32(d, 12) == cand:
            av[str(cand)] = udf_desc(img, cand); img.mark(cand, 1, "UDF AVDP")
    P["avdp"] = av
    a0 = next(iter(av.values()))
    seqs = {}
    for nm in ("main", "reserve"):
        e = a0[nm]; lst = []
        for k in range(e["len"] // SS):
            dd = udf_desc(img, e["loc"] + k); lst.append(dd)
            if dd["tag"]["id"] == 0: break
        img.mark(e["loc"], e["len"] // SS, f"UDF {nm} VDS")
        seqs[nm] = lst
    P["udf_vds"] = seqs
    pd = next(x for x in seqs["main"] if x["kind"] == "PD"); lvd = next(x for x in seqs["main"] if x["kind"] == "LVD")
    ps = pd["start"]
    lv = []
    e = lvd["integrity"]
    for k in range(e["len"] // SS):
        dd = udf_desc(img, e["loc"] + k); lv.append(dd)
        if dd["tag"]["id"] != 9: break
    img.mark(e["loc"], e["len"] // SS, "UDF LVID seq")
    P["lvid_seq"] = lv
    fsd_lba = ps + lvd["fsd"]["loc"]; fd = img.rd(fsd_lba)
    P["fsd"] = {"lba": fsd_lba, "tag": tag(fd), "recorded": ts(fd[16:28]), "ilevel": u16(fd, 28), "max_ilevel": u16(fd, 30),
                "charset_list": u32(fd, 32), "max_charset_list": u32(fd, 36), "fs_num": u32(fd, 40), "fsd_num": u32(fd, 44),
                "lvi_charset": charspec(fd[48:112]), "lv_id": dstring(fd[112:240]), "fs_charset": charspec(fd[240:304]),
                "fs_id": dstring(fd[304:336]), "copyright": dstring(fd[336:368]), "abstract": dstring(fd[368:400]),
                "root": long_ad(fd, 400), "domain": regid(fd[416:448]), "next": long_ad(fd, 448), "rest_nonzero": any(fd[464:])}
    img.mark(fsd_lba, 1, "UDF FSD")
    td = img.rd(fsd_lba + 1); P["fsd_next_tag"] = tag(td) if u16(td, 0) else None
    if u16(td, 0) == 8: img.mark(fsd_lba + 1, 1, "UDF FSD TD")
    # ISO trees
    pvd = vds[0]; P["iso_tree"] = []; walk_iso(img, bytes.fromhex(pvd["root_record"]), False, "ISO", P["iso_tree"])
    for v in vds:
        if v["type"] == 2:
            P["joliet_tree"] = []; walk_iso(img, bytes.fromhex(v["root_record"]), True, "Joliet", P["joliet_tree"])
    for v in vds:
        if v["type"] in (1, 2):
            lab = "ISO" if v["type"] == 1 else "Joliet"
            for k, big in (("L_path", False), ("L_path_opt", False), ("M_path", True), ("M_path_opt", True)):
                if v[k]:
                    img.mark(v[k], (v["path_table_size"] + SS - 1) // SS, f"{lab} {k}")
            v["path_table_L"] = path_table(img, v["L_path"], v["path_table_size"])
    P["udf_tree"] = []; udf_tree(img, P["fsd"]["root"]["loc"], ps, P["udf_tree"])
    # ISO file extents
    for r in (x for d in P["iso_tree"] for x in d["records"]):
        if not (r["flags"] & 2) and r["name"] not in ("\\0", "\\1"):
            img.mark(r["extent"], (r["size"] + SS - 1) // SS, f"ISO file data")
    # condense map
    m = sorted(img.map, key=lambda x: (x[0], x[2]))
    P["sector_map"] = m
    return P

if __name__ == "__main__":
    P = profile(sys.argv[1])
    out = sys.argv[2] if len(sys.argv) > 2 else None
    js = json.dumps(P, indent=1, default=str)
    if out: open(out, "w").write(js); print("wrote", out)
    else: print(js)
