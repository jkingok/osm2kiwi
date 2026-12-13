#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.13"
# dependencies = ["numpy==2.5.3"]
# ///
"""selftest_release.py [TMPDIR] [--python PY ...] - check make_release.py and splice_disc.py on synthetic discs.

Makes a small fake "factory" UDF-bridge image with iso_build.py (no factory data) and a "built" image from it the way
the assemble stage does: ALLDATA.KWI with a patched head, new parcels and its support tail moved by whole blocks,
INDEXDAT.KWI with a new stamp, a new REGION.KWI and coverage pictures, the search index folder replaced (one index
kept, one dropped, one added), a new ZSOURCE/ folder, a new VERSION.TXT and volume id. Then it checks that:
  1. the release has the expected take / patch / replace / new / drop lists (only files in encumbered.txt are
     patched: a changed REGION.KWI that is still mostly factory bytes ships in full), rebuilds the built image byte for
     byte from the factory image (make_release's own self-test), also from the unpacked zip and with each Python given
     by --python;
  2. another edition of the factory disc (a firmware file changed, ALLDATA's support tail at another place, an extra
     file) gives warnings, still an image, ALLDATA found again, the firmware used as it is and the extra file left out;
  3. a factory disc without a file the release needs stops with a clear message and leaves no image behind;
  4. a missing or damaged data part is reported;
  5. zlib and (where available) zstd releases rebuild the image too;
  6. an earlier edition, like the 2014 disc (464210-2410) against the 2017 one (464210-2900): fewer parcels, the
     Denso support records in ALLDATA spaced differently and record 21's cell mask differing where the 2017 disc
     has 0xff filler, gives an image whose every file is identical to the built image (pieces found through the
     disc's own record table); the same recipe without record anchors stops.
Runs in under a minute; exit 0 = all passed.
"""
import os, sys, pathlib  # noqa: E401  kiwi-tools path bootstrap: makes every src/<area>/ importable, sets KIWI_WORK
_REPO = next(p for p in pathlib.Path(__file__).resolve().parents if (p / "pyproject.toml").is_file())
sys.path[:0] = [str(d) for d in sorted((_REPO / "src").iterdir()) if d.is_dir() and str(d) not in sys.path]
os.environ.setdefault("KIWI_WORK", str(_REPO.parent))  # work folder: inputs and outputs live outside the repo
import argparse, contextlib, copy, hashlib, io, json, random, shutil, struct, subprocess, tempfile, types
import iso_build

SS = 2048
HERE = pathlib.Path(__file__).resolve().parent
rng = random.Random(1)


def rnd(n): return rng.randbytes(n)
def sha(p): return hashlib.sha256(open(p, "rb").read()).hexdigest()


def hx(s, n): return s.encode("ascii").ljust(n, b" ").hex()
def iso17(t): return (t + "00").encode().hex() + "00"
def ts(): return {"type_tz": 0x1000 | 540, "y": 2017, "mo": 3, "d": 31, "h": 15, "mi": 28, "s": 0, "cs": 0, "hus": 0, "us": 0}
def regid(i, suffix="0000000000000000"): return {"flags": 0, "id": i, "suffix": suffix}
CS = {"type": 0, "info": "OSTA Compressed Unicode"}
D7 = [117, 3, 31, 15, 28, 0, 36]


def fake_volume(volid):
    """Every volume field iso_build.py writes, with made-up values."""
    blank = {k: "00" * n for k, n in (("system_id", 32), ("volume_set_id", 128), ("publisher_id", 128), ("preparer_id", 128),
                                      ("application_id", 128), ("copyright_file", 37), ("abstract_file", 37),
                                      ("biblio_file", 37), ("app_use", 512))}
    dates = {"created": iso17("20170331152800"), "modified": iso17("20170331152800"),
             "expires": "30" * 16 + "00", "effective": "30" * 16 + "00"}
    iso = dict(blank, **dates, volume_id=hx(volid, 32), publisher_id=hx("SYNTHETIC TEST DISC", 128))
    jol = dict(blank, **dates, flags="00", escape=(b"%/E" + b"\0" * 29).hex(),
               volume_id=volid.encode("utf-16-be").ljust(32, b"\0").hex())
    osta = regid("*OSTA UDF Compliant", "0201030000000000")
    return {
        "iso": iso, "joliet": jol, "vrs": ["BEA01", "NSR02", "TEA01"],
        "udf_pvd": {"vdsn": 0, "num": 0, "volume_id": volid, "vsn": 1, "max_vsn": 1, "ilevel": 2, "max_ilevel": 2,
                    "charset_list": 1, "max_charset_list": 1, "desc_charset": CS, "expl_charset": CS, "app_id": regid(""),
                    "recorded": ts(), "impl_id": regid("*SYNTHETIC"), "impl_use": "00" * 64, "flags": 0},
        "udf_pvd_volume_set_raw": (b"\x08" + b"0000000000000000SYNTH").ljust(127, b"\0").hex() + "16",
        "lvd": {"vdsn": 1, "desc_charset": CS, "lv_id": volid, "domain": osta, "impl_id": regid("*SYNTHETIC"),
                "impl_use": "00" * 128},
        "pd": {"vdsn": 2, "flags": 1, "part_num": 0, "contents": regid("+NSR02"), "contents_use": "00" * 128,
               "access": 1, "start": 288, "impl_id": regid("*SYNTHETIC"), "impl_use": "00" * 128},
        "iuvd": {"vdsn": 3, "impl_id": regid("*UDF LV Info", "0201000000000000"), "lvi_charset": CS, "lv_id": volid,
                 "info1": "", "info2": "", "info3": "", "lvi_impl_id": regid("*SYNTHETIC"), "lvi_impl_use": "00" * 128},
        "usd": {"vdsn": 4, "tail_main": "00" * 2024, "tail_reserve": "00" * 2024},
        "lvid": {"recorded": ts(), "integrity_type": 1, "unique_id": 100, "lvcu_rest": "00" * 24,
                 "impl_id": regid("*SYNTHETIC"), "min_read": 0x102, "min_write": 0x102, "max_write": 0x102,
                 "iu_rest": "00" * 128},
        "fsd": {"recorded": ts(), "ilevel": 3, "max_ilevel": 3, "charset_list": 1, "max_charset_list": 1, "fs_num": 0,
                "fsd_num": 0, "lvi_charset": CS, "lv_id": volid, "fs_charset": CS, "fs_id": volid, "copyright": "",
                "abstract": "", "domain": osta, "copyright_raw": "00" * 32, "abstract_raw": "00" * 32},
        "fe": {"uid": 0xFFFFFFFF, "gid": 0xFFFFFFFF, "perm": 0x14A5, "links": 1, "checkpoint": 1,
               "impl_id": regid("*SYNTHETIC"), "icb": {"prior": 0, "strategy": 4, "param": 0, "max": 1, "flags": 0x0230}},
        "places": {"main_vds": 32, "reserve_vds": 48, "vds_len": 16 * SS, "lvid": 64, "lvid_len": 2 * SS, "fsd_len": SS,
                   "avdp": 256, "partition_start": 288, "udf_dir_start_lb": 64, "data_start": 0, "tail_gap": 0,
                   "tail_avdp_block": 16},
    }


class Files:
    def __init__(self, d): self.d = d; os.makedirs(d, exist_ok=True)

    def __call__(self, name, data):
        p = os.path.join(self.d, name.strip("/").replace("/", "__")); open(p, "wb").write(data); return p


def node(name, kids=None, path=None, iso_name=None):
    n = {"name": name, "dir": kids is not None, "udf_unique_id": None, "udf_times": [ts(), ts(), ts()], "iso_date": D7}
    if kids is not None:
        n.update(iso_dir_date=D7, children=kids, iso_name=iso_name or name.upper())
    else:
        n.update(iso_name=iso_name or (name.upper() + ";1"), size=os.path.getsize(path), src={"path": path})
    return n


def build(layout, out, **kw):
    a = dict(layout=layout, out=out, put=None, put_dir=None, prune=False, drop=None, size_limit="none", version_text=None)
    a.update(kw)
    with contextlib.redirect_stdout(io.StringIO()): iso_build.cmd_build(types.SimpleNamespace(**a))


def bmp(pixels):
    return b"BM" + bytes(52) + bytes(range(256)) * 4 + pixels       # 1078-byte header and palette, then pixels


def kiwi_alldata(r, edition):
    """A fake ALLDATA.KWI: Data Volume and Management Header Table (KIWI spec 5.2: 18-byte records from byte 2048),
    the parcel management frame, parcels, then the Denso support records 4, 6, 7, 21 and 27, each followed by zero
    padding. Edition 3 is like the 2014 disc against the 2017 one: fewer parcels, the support records spaced
    differently, and record 21's cell mask holding a fill pattern where the 2017 disc has 0xff."""
    head, frame = bytearray(r.randbytes(4096)), r.randbytes(20000)
    parcels = r.randbytes(300 * SS)[:(280 if edition == 3 else 300) * SS]
    if edition == 2: parcels += random.Random(8).randbytes(3 * SS)      # the tail starts 3 blocks later
    def row(old):
        return ((b"\x55\x55\xff\xff" * 16) if old else b"\xff" * 64) + b"\xff" * 64 * 32 + b"\xff\xff\x55\x55" * 16
    recs = {4: r.randbytes(11296), 6: r.randbytes(3000), 7: r.randbytes(600 * SS + 448),
            21: r.randbytes(1240) + b"".join(row(edition == 3) for _ in range(20)) + bytes(20), 27: r.randbytes(4704)}
    lo = 1312 if edition == 3 else 672
    gaps = {4: 1888, 6: 64, 7: 640, 21: 992} if edition == 3 else {4: 96, 6: 2016, 7: 640, 21: 2976}
    t = len(head) + len(frame) + len(parcels); pos = t + (-t % SS) + lo
    body = bytearray(head + frame + parcels + bytes(pos - t)); at = {}
    for n, b in recs.items():
        at[n] = len(body); body += b + bytes(gaps.get(n, 0)); body += bytes(-len(body) % 32)
    table = bytearray(b"\xff" * 18 * 40)
    def put(n, off, size, name=b""):
        table[18 * (n - 1):18 * n] = struct.pack(">IH", ((off // SS) << 8) | (off % SS) // 32, size) + name.ljust(12, b"\0")
    put(1, 4096, 10); put(2, 0, 5, b"REGION.KWI")
    for n, off in at.items(): put(n, off, -(-len(recs[n]) // SS))
    body[2048:2048 + len(table)] = table
    return bytes(body), at


def factory_files(f, edition=1):
    """The fake factory disc: firmware, ALLDATA (head, frame, parcels, support tail), indexes, coverage, ..."""
    r = random.Random(7)                       # same bytes for every edition, except where an edition differs
    alldata, at = kiwi_alldata(r, edition)
    loading = r.randbytes(40000)
    indexdat = b"DCTR2.30_AU\0" + bytes.fromhex("2017033115280000") + r.randbytes(30000)
    sym, region, au, wa, argsr, old = (r.randbytes(n) for n in (9000, 60000, 20000, 20000, 5000, 5000))
    if edition == 2:
        loading = loading[:1000] + b"EDITION2" + loading[1008:]
    tree = node("", [
        node("LOADING.KWI", path=f("LOADING.KWI", loading)),
        node("TOYOTA_EGA", [node("SYM.DAT", path=f("SYM.DAT", sym))], iso_name="TOYOTA~1"),
        node("ALLDATA.KWI", path=f("ALLDATA.KWI", alldata)),
        node("INDEXDAT.KWI", path=f("INDEXDAT.KWI", indexdat)),
        node("REGION.KWI", path=f("REGION.KWI", region)),
        node("COVERAGE", [node("AU.BMP", path=f("AU.BMP", bmp(au))),
                          node("WA.BMP", path=f("WA.BMP", bmp(wa)))]),
        node("IDX", [node("ARGSR001.IDX", path=f("ARGSR001.IDX", argsr)),
                     node("OLD001.IDX", path=f("OLD001.IDX", old))]),
        node("VERSION.TXT", path=f("VERSION.TXT", b"COMMENT=ver.2900;")),
    ] + ([node("EXTRA.KWI", path=f("EXTRA.KWI", random.Random(9).randbytes(3000)))] if edition == 2 else []))
    return tree, dict(alldata=alldata, at=at)


def make_discs(w):
    f = Files(os.path.join(w, "src"))
    tree, p = factory_files(f)
    build({"ref_image": "", "volume": fake_volume("464210-2900"), "tree": tree}, os.path.join(w, "factory.iso"))
    f2 = Files(os.path.join(w, "src2")); tree2, _ = factory_files(f2, edition=2)
    build({"ref_image": "", "volume": fake_volume("464210-3100"), "tree": tree2}, os.path.join(w, "factory_other.iso"))
    f3 = Files(os.path.join(w, "src2014")); tree3, _ = factory_files(f3, edition=3)
    build({"ref_image": "", "volume": fake_volume("464210-2410"), "tree": tree3}, os.path.join(w, "factory_2014.iso"))

    # the built disc, made like the assemble stage: from the factory layout, with puts
    L = iso_build.layout_of(os.path.join(w, "factory.iso"))
    for k, v in (("iso", hx("464210-9926", 32)), ("joliet", "464210-9926".encode("utf-16-be").ljust(32, b"\0").hex())):
        L["volume"][k]["volume_id"] = v
    for k, fld in (("udf_pvd", "volume_id"), ("lvd", "lv_id"), ("iuvd", "lv_id"), ("fsd", "lv_id"), ("fsd", "fs_id")):
        L["volume"][k][fld] = "464210-9926"
    o = Files(os.path.join(w, "ours"))
    # ALLDATA as kiwi_compact.py writes it: the factory head with our record addresses, our parcels, then the
    # support tail (record 4 to the end) moved as one block by whole 2048-byte blocks
    fa, at = p["alldata"], p["at"]
    shift = -40 * SS
    head = bytearray(fa[:24096]); head[100:108] = b"OURHEAD!"; head[3000:3004] = b"\0\0\x10\x00"
    for n, off in at.items():
        struct.pack_into(">I", head, 2048 + 18 * (n - 1), (((off + shift) // SS) << 8) | ((off + shift) % SS) // 32)
    alldata = bytes(head) + rnd(150 * SS) + bytes(40 * SS) + rnd(50 * SS + 300)
    alldata += bytes(at[4] + shift - len(alldata))
    alldata += fa[at[4]:]
    idx = Files(os.path.join(w, "idx"))
    idx("ARGSR001.IDX", _factory_bytes(w, "ARGSR001.IDX"))
    idx("NEW001.IDX", rnd(7000))
    indexdat = bytearray(_factory_bytes(w, "INDEXDAT.KWI")); indexdat[12:20] = bytes.fromhex("2026121315450000")
    region = bytearray(_factory_bytes(w, "REGION.KWI")); region[30000:30010] = b"OUR ROUTES"   # mostly factory, not listed
    puts = [f"/ALLDATA.KWI={o('ALLDATA.KWI', alldata)}", f"/REGION.KWI={o('REGION.KWI', bytes(region))}"]
    build(L, os.path.join(w, "built.iso"), put=puts + [
        f"/INDEXDAT.KWI={o('INDEXDAT.KWI', bytes(indexdat))}",
        f"/COVERAGE/AU.BMP={o('AU.BMP', bmp(rnd(20000)))}", f"/COVERAGE/WA.BMP={o('WA.BMP', bmp(rnd(20000)))}",
        f"/ZSOURCE/SOURCES.TXT={o('SOURCES.TXT', b'osm.pbf sha256 ...' * 50)}",
        f"/ZSOURCE/BUILD.SH={o('BUILD.SH', rnd(3000))}"], put_dir=[f"/IDX={os.path.join(w, 'idx')}"], prune=True,
        version_text="COMMENT=ver.9926;")
    os.remove(os.path.join(w, "VERSION.TXT.build"))      # iso_build.py's copy of --version-text
    return alldata


def _factory_bytes(w, name):
    return open(os.path.join(w, "src", name), "rb").read()


def run(cmd, **kw):
    r = subprocess.run([str(c) for c in cmd], capture_output=True, text=True, **kw)
    return r.returncode, r.stdout + r.stderr


def disc_file(iso, path):
    with contextlib.redirect_stdout(io.StringIO()): L = iso_build.layout_of(iso)
    n = L["tree"]
    for part in path.strip("/").split("/"): n = next(c for c in n["children"] if c["name"] == part)
    with open(iso, "rb") as f:
        f.seek(n["src"]["ref"][0] * SS); return f.read(n["src"]["ref"][1])


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("tmp", nargs="?")
    ap.add_argument("--python", action="append", default=[], help="also run splice_disc.py with this Python")
    a = ap.parse_args()
    w = a.tmp or tempfile.mkdtemp(prefix="kiwi_release_test_")
    if os.path.exists(w): shutil.rmtree(w)
    os.makedirs(w)
    ok = True
    def check(cond, what):
        nonlocal ok
        print(("PASS " if cond else "FAIL ") + what); ok &= bool(cond)

    alldata = make_discs(w)
    fac, other, built, rel = (os.path.join(w, n) for n in ("factory.iso", "factory_other.iso", "built.iso", "release"))
    code, log = run([sys.executable, HERE / "make_release.py", built, fac, rel, "--report", os.path.join(w, "report.tsv")])
    print(log[-1500:] if code else "")
    check(code == 0 and "self-test OK" in log, "1 release made, and it rebuilds the image exactly (make_release self-test)")
    r = json.load(open(os.path.join(rel, "built.recipe.json")))
    how = {e["path"]: e["how"] for e in r["files"]}
    want = {"/LOADING.KWI": "take", "/TOYOTA_EGA/SYM.DAT": "take", "/IDX/ARGSR001.IDX": "take",
            "/ALLDATA.KWI": "patch", "/INDEXDAT.KWI": "replace", "/REGION.KWI": "replace", "/COVERAGE/AU.BMP": "replace",
            "/VERSION.TXT": "replace", "/IDX/NEW001.IDX": "new", "/ZSOURCE/SOURCES.TXT": "new", "/ZSOURCE/BUILD.SH": "new"}
    check(all(how.get(k) == v for k, v in want.items()) and r["drop"] == ["/IDX/OLD001.IDX"],
          f"1 file lists: {sorted(how.items())}, drop {r['drop']}")
    ad = next(e for e in r["files"] if e["path"] == "/ALLDATA.KWI")
    shipped = sum(p[2] for p in ad["pieces"] if p[0] == "data")
    check(shipped < len(alldata) - 150 * SS, f"1 ALLDATA ships {shipped:,} of {len(alldata):,} bytes (the tail is copied)")
    vol = sorted("/".join(k) for k, _ in r["volume"])
    check(vol == ["fsd/fs_id", "fsd/lv_id", "iso/volume_id", "iuvd/lv_id", "joliet/volume_id", "lvd/lv_id",
                  "udf_pvd/volume_id"], f"1 volume fields that change: {vol}")
    zp = os.path.join(w, "built-release.zip"); unz = os.path.join(w, "unzipped")
    if os.path.exists(zp):
        import zipfile
        with zipfile.ZipFile(zp) as zf:
            names = zf.namelist(); zf.extractall(unz)
        code, log = run([sys.executable, os.path.join(unz, "built-release", "splice_disc.py"), fac, "-o",
                         os.path.join(w, "zip.iso")], cwd=w)
        check(sorted(names) == sorted("built-release/" + n for n in os.listdir(rel)) and code == 0
              and sha(os.path.join(w, "zip.iso")) == r["output"]["sha256"],
              f"1 built-release.zip holds built-release/ ({len(names)} files) and its splice rebuilds the image")
    else:
        check(False, "1 built-release.zip written")
    for py in a.python:
        out = os.path.join(w, "py.iso")
        code, log = run([py, os.path.join(rel, "splice_disc.py"), fac, "-o", out, "--force"])
        check(code == 0 and sha(out) == r["output"]["sha256"], f"1 splice with {py}: identical")
        if code: print(log[-1500:])

    # 2. another edition
    out = os.path.join(w, "other.iso")
    code, log = run([sys.executable, os.path.join(rel, "splice_disc.py"), other, "-o", out])
    print("   | " + log.strip().replace("\n", "\n   | "))
    check(code == 2 and os.path.exists(out), "2 other edition: image written, with a warning that it differs")
    check("LOADING.KWI is not the same" in log and "found at another place" in log and "EXTRA.KWI" in log,
          "2 warnings name LOADING.KWI, the moved ALLDATA pieces and the extra file")
    check(disc_file(out, "/ALLDATA.KWI") == alldata, "2 ALLDATA.KWI on the new image is exactly ours")
    check(disc_file(out, "/LOADING.KWI") == disc_file(other, "/LOADING.KWI"), "2 LOADING.KWI is the other edition's")

    # 6. an earlier edition (like the 2014 disc against the 2017 one)
    e14 = os.path.join(w, "factory_2014.iso"); out = os.path.join(w, "e2014.iso")
    code, log = run([sys.executable, os.path.join(rel, "splice_disc.py"), e14, "-o", out])
    print("   | " + log.strip().replace("\n", "\n   | "))
    check(code == 0 and "every file is identical" in log and os.path.exists(out),
          "6 2014-style edition (records spaced differently, record 21 differs in filler): every file identical")
    check(disc_file(out, "/ALLDATA.KWI") == alldata, "6 ALLDATA.KWI on the new image is exactly ours")
    ad["pieces"] = [p[:5] if p[0] == "copy" else p for p in ad["pieces"]]          # a recipe without record anchors
    old_rel = os.path.join(w, "rel_noanchor"); shutil.copytree(rel, old_rel)
    with open(os.path.join(old_rel, "built.recipe.json"), "w") as f: json.dump(r, f)
    code, log = run([sys.executable, os.path.join(old_rel, "splice_disc.py"), e14, "-o", os.path.join(w, "na.iso")])
    check(code == 1 and "too short" in log, "6 without record anchors the same disc stops (the bug this fixes)")

    # 3. a factory disc without a needed file
    f3 = Files(os.path.join(w, "src3")); tree3, _ = factory_files(f3)
    tree3["children"] = [c for c in tree3["children"] if c["name"] != "LOADING.KWI"]
    build({"ref_image": "", "volume": fake_volume("464210-2900"), "tree": tree3}, os.path.join(w, "factory_short.iso"))
    out = os.path.join(w, "short.iso")
    code, log = run([sys.executable, os.path.join(rel, "splice_disc.py"), os.path.join(w, "factory_short.iso"), "-o", out])
    check(code == 1 and "LOADING.KWI" in log and not os.path.exists(out) and not os.path.exists(out + ".partial"),
          "3 missing LOADING.KWI: stopped, named, no image left")

    # 4. missing and damaged data parts
    part = os.path.join(rel, r["data"]["parts"][0]["name"]); keep = part + ".keep"; shutil.move(part, keep)
    code, log = run([sys.executable, os.path.join(rel, "splice_disc.py"), fac, "-o", os.path.join(w, "x.iso")])
    check(code == 1 and "is missing" in log, "4 missing data part reported")
    b = bytearray(open(keep, "rb").read()); b[len(b) // 2] ^= 0xFF; open(part, "wb").write(b)
    code, log = run([sys.executable, os.path.join(rel, "splice_disc.py"), fac, "-o", os.path.join(w, "x.iso")])
    check(code == 1 and "is damaged" in log and not os.path.exists(os.path.join(w, "x.iso")),
          "4 damaged data part reported, no image left")
    shutil.move(keep, part)

    # 5. other compressions
    kinds = ["zlib"]
    try:
        from compression import zstd  # noqa: F401
        kinds.append("zstd")
    except ImportError:
        try:
            import zstandard  # noqa: F401
            kinds.append("zstd")
        except ImportError:
            print("     (no zstd here: zstd not tested)")
    for kind in kinds:
        code, log = run([sys.executable, HERE / "make_release.py", built, fac, os.path.join(w, "rel_" + kind),
                         "--compress", kind])
        check(code == 0 and "self-test OK" in log, f"5 {kind} release rebuilds the image")
    print("ALL PASSED" if ok else "SOME CHECKS FAILED", f"(work folder {w})")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
