#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.13"
# dependencies = ["numpy==2.5.3"]
# ///
"""selftest_release.py [TMPDIR] - check make_release.py and splice_disc.py on synthetic disc images (no factory data).

Builds a small fake "factory" ISO 9660 image and a fake "built" image from it the way the pipeline does (firmware
copied, ALLDATA head patched, new parcels, the support tail moved by whole sectors but starting mid-sector, new
REGION, an added file, a changed volume id), then checks that:
  1. the release rebuilds the built image byte for byte from the factory image (make_release's own self-test);
  2. the shipped data holds the new bytes and not the factory ones (per-file counts from --report);
  3. a factory image changed where the release does not read it still works, with a warning;
  4. a factory image changed where the release does read it is refused, and no image is left behind;
  5. a missing data part is reported before anything is written.
Runs in a few seconds; exit 0 = all passed.
"""
import os, sys, pathlib  # noqa: E401  kiwi-tools path bootstrap: makes every src/<area>/ importable, sets KIWI_WORK
_REPO = next(p for p in pathlib.Path(__file__).resolve().parents if (p / "pyproject.toml").is_file())
sys.path[:0] = [str(d) for d in sorted((_REPO / "src").iterdir()) if d.is_dir() and str(d) not in sys.path]
os.environ.setdefault("KIWI_WORK", str(_REPO.parent))  # work folder: inputs and outputs live outside the repo
import random, struct, subprocess, tempfile

SS = 2048
HERE = pathlib.Path(__file__).resolve().parent
rng = random.Random(1)


def rnd(n): return rng.randbytes(n)
def both16(v): return struct.pack("<H", v) + struct.pack(">H", v)
def both32(v): return struct.pack("<I", v) + struct.pack(">I", v)


def rec(lba, size, name, isdir=False):
    r = bytearray(33 + len(name) + (len(name) + 1) % 2)
    r[0] = len(r); r[2:10] = both32(lba); r[10:18] = both32(size); r[25] = 2 if isdir else 0
    r[28:32] = both16(1); r[32] = len(name); r[33:33 + len(name)] = name
    return bytes(r)


def iso(sectors, files, volid):
    """files: [(name, lba, bytes)] in a flat root directory at sector 18; returns the image as bytes."""
    img = bytearray(sectors * SS)
    d = rec(18, SS, b"\0", True) + rec(18, SS, b"\1", True)
    for name, lba, data in sorted(files):
        d += rec(lba, len(data), name.encode() + b";1")
        img[lba * SS:lba * SS + len(data)] = data
    img[18 * SS:18 * SS + len(d)] = d
    pvd = bytearray(SS); pvd[0] = 1; pvd[1:6] = b"CD001"; pvd[6] = 1
    pvd[40:72] = volid.ljust(32).encode(); pvd[80:88] = both32(sectors); pvd[156:190] = rec(18, SS, b"\0", True)
    img[16 * SS:17 * SS] = pvd
    img[17 * SS:17 * SS + 7] = b"\xffCD001\x01"
    return bytes(img)


def make_images(tmp):
    loading = rnd(400 * SS)
    head = rnd(3 * SS)
    fac_parcels = rnd(1200 * SS)
    tail = rnd(790 * SS - 96)
    fac_all = head + fac_parcels + rnd(96) + tail
    region_f = rnd(300 * SS)
    factory = iso(3000, [("LOADING.KWI", 20, loading), ("ALLDATA.KWI", 420, fac_all), ("REGION.KWI", 2420, region_f)],
                  "464210-2900")

    h = bytearray(head)
    for o in (2, 3, 40, 41, 2050, 2051, 4100):             # patched header and table entries
        h[o] ^= 0x5A
    parcels = bytearray(rnd(600 * SS))
    parcels[100 * SS:101 * SS] = b"\xff" * SS              # a fill sector
    o = (3 + 200) * SS + 500                                 # 40 bytes equal to the factory sector at the same place
    parcels[200 * SS + 500:200 * SS + 540] = fac_all[o:o + 40]
    o = (3 + 300) * SS                                       # a sector 70 % equal to the factory one (a patched table)
    parcels[300 * SS:301 * SS] = fac_all[o:o + SS]
    for k in range(0, SS, 3): parcels[300 * SS + k] ^= 0xFF
    our_all = bytes(h) + bytes(parcels) + rnd(96) + tail     # tail moved down 600 sectors, still 96 bytes into one
    region = rnd(250 * SS + 77)
    built = iso(2200, [("LOADING.KWI", 20, loading), ("ALLDATA.KWI", 420, our_all), ("REGION.KWI", 1820, region),
                       ("NEW.TXT", 2080, b"made from open data\n" * 50)], "464210-9926")
    fp, bp = tmp / "factory disc (mine).iso", tmp / "BUILT_test.iso"
    fp.write_bytes(factory); bp.write_bytes(built)
    return fp, bp


def run(*args, ok=True):
    r = subprocess.run([sys.executable, *map(str, args)], capture_output=True, text=True)
    if (r.returncode == 0) != ok:
        print(r.stdout, r.stderr); raise SystemExit(f"FAIL: {args[0]} exit {r.returncode}")
    return r.stdout + r.stderr


def main():
    tmp = pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else tempfile.mkdtemp(prefix="kiwi_release_test_"))
    tmp.mkdir(parents=True, exist_ok=True)
    fp, bp = make_images(tmp)
    rel, rep = tmp / "release", tmp / "report.tsv"
    out = run(HERE / "make_release.py", bp, fp, rel, "--title", "Test disc", "--part-size", str(1 << 20), "--report", rep)
    assert "self-test OK" in out, out
    steps = (rel / "BUILT_test.recipe.json").read_text()
    assert all(f'["{k}",' in steps for k in "FXDZ"), "not every kind of step was exercised"
    print("1 ok: the release rebuilds the built image")

    cnt = {l.split("\t")[0]: list(map(int, l.split("\t")[1:])) for l in rep.read_text().splitlines()[1:]}
    tot, fac, fill, pat, new = cnt["/ALLDATA.KWI"]
    assert fac >= 790 * SS - 96 + 3 * SS - 7 and fill == SS, cnt["/ALLDATA.KWI"]     # tail + head from the factory
    assert pat <= SS and new <= 599 * SS, cnt["/ALLDATA.KWI"]                     # only new parcels and patches shipped
    assert cnt["/LOADING.KWI"][1] == 400 * SS, cnt["/LOADING.KWI"]                # firmware never shipped
    assert cnt["/REGION.KWI"][4] >= 250 * SS, cnt["/REGION.KWI"]
    print("2 ok: shipped only new bytes and patches;", {k: v[3] + v[4] for k, v in cnt.items()})

    img = bytearray(fp.read_bytes()); img[2990 * SS] ^= 1                         # padding the release never reads
    f2 = tmp / "factory_other.iso"; f2.write_bytes(img)
    o = run(rel / "splice_disc.py", f2, "-o", tmp / "out2.iso")
    assert "WARNING" in o and "OK:" in o and (tmp / "out2.iso").read_bytes() == bp.read_bytes(), o
    print("3 ok: a factory image that differs only where it is not read still works, with a warning")

    img = bytearray(fp.read_bytes()); img[100 * SS] ^= 1                          # inside LOADING.KWI
    f3 = tmp / "factory_bad.iso"; f3.write_bytes(img)
    o = run(rel / "splice_disc.py", f3, "-o", tmp / "out3.iso", ok=False)
    assert "differ from the expected factory disc" in o and not (tmp / "out3.iso").exists() \
        and not (tmp / "out3.iso.partial").exists(), o
    print("4 ok: a factory image that differs where it is read is refused and nothing is left behind")

    part = sorted(rel.glob("*.data.*"))[-1]; part.rename(tmp / part.name)
    o = run(rel / "splice_disc.py", fp, "-o", tmp / "out4.iso", ok=False)
    assert "missing release file" in o and not (tmp / "out4.iso.partial").exists(), o
    (tmp / part.name).rename(part)
    print("5 ok: a missing data part is reported before anything is written")
    print(f"all passed ({tmp})")


if __name__ == "__main__":
    main()
