#!/usr/bin/env python3
# /// script
# requires-python = ">=3.8"
# dependencies = []
# ///
"""splice_disc.py - make a map disc image from a kiwi-tools release and your own factory disc image.

  python3 splice_disc.py FACTORY.iso [-o OUT.iso]        (Windows: py splice_disc.py FACTORY.iso)

FACTORY.iso is an exact image of the map DVD that came with your car; any file name will do. The release holds only
what is not on that disc. This script copies everything else from your image, writes the new image next to the
current folder (or to -o), and checks its sha256 against the one recorded in the release before it gives it its
final name. Nothing is uploaded or downloaded.

Standalone on purpose: Python 3.8 or later, standard library only, the same on macOS, Windows and Linux. It runs from
the release folder (it finds the *.recipe.json and *.data.NNN files next to itself), so unlike the other kiwi-tools
scripts it does not look for the repository.

Options:
  -o OUT.iso        where to write the image (default: the name the release gives it, in the current folder)
  --recipe FILE     which recipe to use when the folder holds more than one
  --force           overwrite OUT.iso if it exists
  --skip-checks     skip the sha256 checks of the downloaded parts and of your factory image before splicing
                    (the finished image is always checked)
"""
import argparse
import hashlib
import json
import os
import shutil
import sys
import time
import zlib

FORMAT = "kiwi-splice-1"
BUF = 8 << 20
POPCOUNT = [bin(x).count("1") for x in range(256)]
BIT = {1 << k: k for k in range(8)}


def say(msg=""):
    print(msg, flush=True)


def fail(msg):
    say("")
    say("ERROR: " + msg)
    sys.exit(1)


def human(n):
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1000 or unit == "GB":
            return ("%d %s" % (n, unit)) if unit == "B" else ("%.2f %s" % (n, unit))
        n /= 1000.0


class Progress:
    def __init__(self, label, total):
        self.label, self.total, self.done, self.t0, self.last = label, max(total, 1), 0, time.time(), 0.0

    def add(self, n):
        self.done += n
        now = time.time()
        if now - self.last >= 2 or self.done >= self.total:
            self.last = now
            pct = 100.0 * self.done / self.total
            sys.stdout.write("\r  %s: %5.1f%% of %s" % (self.label, pct, human(self.total)))
            sys.stdout.flush()

    def end(self):
        sys.stdout.write("\r  %s: done, %s in %.0f s%s\n" % (self.label, human(self.total), time.time() - self.t0, " " * 10))
        sys.stdout.flush()


def sha256_file(path, label):
    size = os.path.getsize(path)
    p = Progress(label, size)
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            b = f.read(BUF)
            if not b:
                break
            h.update(b)
            p.add(len(b))
    p.end()
    return h.hexdigest()


class DataStream:
    """The release's literal bytes: its parts read in order, decompressed, as one stream."""

    def __init__(self, paths, compression):
        if compression not in ("zlib", "none"):
            fail("this release uses compression '%s', which this script does not know; download the splice_disc.py "
                 "that came with it" % compression)
        self.paths, self.i, self.f = list(paths), 0, None
        self.z = zlib.decompressobj() if compression == "zlib" else None
        self.flushed = False
        self.buf, self.pos = b"", 0
        self.sha = hashlib.sha256()

    def _raw(self):
        while True:
            if self.f is None:
                if self.i >= len(self.paths):
                    return b""
                self.f = open(self.paths[self.i], "rb")
                self.i += 1
            b = self.f.read(BUF)
            if b:
                return b
            self.f.close()
            self.f = None

    def _more(self):
        if self.z is None:
            return self._raw()
        if self.z.unconsumed_tail:
            return self.z.decompress(self.z.unconsumed_tail, BUF)
        raw = self._raw()
        if raw:
            return self.z.decompress(raw, BUF)
        if not self.flushed:
            self.flushed = True
            return self.z.flush()
        return None

    def read(self, n):
        out = []
        while n > 0:
            if self.pos >= len(self.buf):
                more = self._more()
                if more is None or (more == b"" and self.z is None):
                    fail("the release data ended early: a data part is missing or damaged (download it again)")
                self.buf, self.pos = more, 0
                continue
            take = self.buf[self.pos:self.pos + n]
            self.pos += len(take)
            n -= len(take)
            out.append(take)
        b = b"".join(out)
        self.sha.update(b)
        return b


def find_recipe(folder, given):
    if given:
        return given
    found = sorted(f for f in os.listdir(folder) if f.endswith(".recipe.json"))
    if not found:
        fail("no *.recipe.json next to this script in %s; run it from the release folder you downloaded" % folder)
    if len(found) > 1:
        fail("this folder holds more than one release (%s); choose one with --recipe" % ", ".join(found))
    return os.path.join(folder, found[0])


def ask_factory_path():
    say("Which file is the image of your factory map disc?")
    say("(Tip: drag the file into this window, then press Enter.)")
    try:
        p = input("> ").strip()
    except EOFError:
        p = ""
    if len(p) >= 2 and p[0] == p[-1] and p[0] in "\"'":
        p = p[1:-1]
    return p.replace("\\ ", " ") if os.sep == "/" else p


def main():
    ap = argparse.ArgumentParser(description="Make a map disc image from this release and your factory disc image.")
    ap.add_argument("factory_iso", nargs="?", help="image of your factory map disc (any file name)")
    ap.add_argument("-o", "--out", help="output image (default: the release's file name, in the current folder)")
    ap.add_argument("--recipe", help="recipe file, when the folder holds more than one")
    ap.add_argument("--force", action="store_true", help="overwrite the output if it exists")
    ap.add_argument("--skip-checks", action="store_true", help="skip the checks before splicing (the result is always checked)")
    a = ap.parse_args()

    here = os.path.dirname(os.path.abspath(__file__))
    recipe_path = find_recipe(here, a.recipe)
    try:
        with open(recipe_path, "r", encoding="utf-8") as f:
            R = json.load(f)
    except (OSError, ValueError) as e:
        fail("cannot read %s: %s" % (recipe_path, e))
    if R.get("format") != FORMAT:
        fail("%s is in format '%s'; this script reads '%s'" % (recipe_path, R.get("format"), FORMAT))
    rdir = os.path.dirname(os.path.abspath(recipe_path))
    out_info, fac, data, ops = R["output"], R["factory"], R["data"], R["ops"]

    say("kiwi-tools disc splice: %s" % R.get("title", out_info["name"]))
    say("")

    # 1. the release's own files
    parts = []
    for p in data["parts"]:
        path = os.path.join(rdir, p["name"])
        if not os.path.isfile(path):
            fail("missing release file %s (download every %s.data.* file into %s)" % (p["name"], R["stem"], rdir))
        if os.path.getsize(path) != p["size"]:
            fail("%s is %d bytes, expected %d: the download is incomplete, download it again" % (p["name"], os.path.getsize(path), p["size"]))
        parts.append(path)
    if not a.skip_checks:
        say("Checking the release files")
        for p, path in zip(data["parts"], parts):
            if sha256_file(path, p["name"]) != p["sha256"]:
                fail("%s is damaged (sha256 differs); download it again" % p["name"])

    # 2. your factory disc image
    fpath = a.factory_iso or ask_factory_path()
    if not fpath or not os.path.isfile(fpath):
        fail("no such file: %r. Give the path of your factory disc image, for example:\n"
             "  python3 splice_disc.py \"/path/to/factory disc.iso\"" % fpath)
    fsize = os.path.getsize(fpath)
    need = max([op[1] + op[2] for op in ops if op[0] in "FX"] or [0])
    if fsize < need:
        fail("%s is %s, smaller than the factory disc this release needs (%s, sha256 %s). Is it the right disc, "
             "and a complete image?" % (fpath, human(fsize), human(fac["size"]), fac["sha256"]))
    say("")
    say("Your factory disc image: %s (%s)" % (fpath, human(fsize)))
    if not a.skip_checks:
        got = sha256_file(fpath, "sha256")
        if got == fac["sha256"] and fsize == fac["size"]:
            say("  matches the factory disc this release was made from (%s)" % fac.get("label", "factory disc"))
        else:
            say("  WARNING: it differs from the factory disc this release was made from")
            say("    expected %s, %d bytes (%s)" % (fac["sha256"], fac["size"], fac.get("label", "")))
            say("    yours    %s, %d bytes" % (got, fsize))
            say("  Trying anyway: only the parts the release uses have to match, and the result is checked.")

    # 3. where to write
    out = os.path.abspath(a.out or out_info["name"])
    if os.path.exists(out) and not a.force:
        fail("%s already exists; delete it, choose another name with -o, or add --force" % out)
    if os.path.exists(out) and os.path.samefile(out, fpath):
        fail("the output would overwrite your factory disc image")
    odir = os.path.dirname(out)
    if not os.path.isdir(odir):
        fail("no such folder: %s" % odir)
    free = shutil.disk_usage(odir).free
    if free < out_info["size"] + (64 << 20):
        fail("not enough free space in %s: need %s, have %s" % (odir, human(out_info["size"]), human(free)))
    tmp = out + ".partial"

    # 4. splice
    say("")
    say("Writing %s" % out)
    total = sum(op[2] if op[0] in "FX" else op[1] for op in ops)
    if total != out_info["size"]:
        fail("the recipe is inconsistent (%d bytes of steps for a %d-byte image); download it again" % (total, out_info["size"]))
    ds = DataStream(parts, data["compression"])
    sha_out, sha_fac = hashlib.sha256(), hashlib.sha256()
    prog = Progress("splice", total)
    try:
        with open(fpath, "rb") as F, open(tmp, "wb") as W:
            for op in ops:
                kind = op[0]
                if kind == "F":
                    F.seek(op[1])
                    left = op[2]
                    while left:
                        b = F.read(min(left, BUF))
                        if not b:
                            fail("your factory disc image ended early")
                        sha_fac.update(b); sha_out.update(b); W.write(b)
                        left -= len(b); prog.add(len(b))
                elif kind == "D":
                    left = op[1]
                    while left:
                        b = ds.read(min(left, BUF))
                        sha_out.update(b); W.write(b)
                        left -= len(b); prog.add(len(b))
                elif kind == "X":            # a factory sector with some bytes replaced: bitmap, then the new bytes
                    F.seek(op[1])
                    b = F.read(op[2])
                    if len(b) != op[2]:
                        fail("your factory disc image ended early")
                    sha_fac.update(b)
                    bm = ds.read((op[2] + 7) // 8)
                    new = ds.read(sum(POPCOUNT[x] for x in bm))
                    b, k = bytearray(b), 0
                    for i, x in enumerate(bm):
                        while x:
                            low = x & -x
                            b[i * 8 + BIT[low]] = new[k]
                            k += 1
                            x ^= low
                    sha_out.update(b); W.write(b); prog.add(len(b))
                elif kind == "Z":
                    left, fill = op[1], bytes([op[2]]) * min(op[1], BUF)
                    while left:
                        b = fill[:min(left, BUF)]
                        sha_out.update(b); W.write(b)
                        left -= len(b); prog.add(len(b))
                else:
                    fail("unknown step '%s' in the recipe; download the splice_disc.py that came with this release" % kind)
        prog.end()

        # 5. check
        problems = []
        if ds.sha.hexdigest() != data["sha256"]:
            problems.append("the release data is damaged: download the %s.data.* files again" % R["stem"])
        if sha_fac.hexdigest() != fac["used_sha256"]:
            problems.append("the parts of your factory disc image that the release uses differ from the expected "
                            "factory disc (%s): check that it is the right disc and that the image was read without "
                            "errors" % fac.get("label", fac["sha256"]))
        if sha_out.hexdigest() != out_info["sha256"] and not problems:
            problems.append("the result differs from the expected image for an unknown reason")
        if problems:
            for p in problems:
                say("ERROR: " + p)
            fail("the image is not right, so it was deleted. Do not burn anything from this run.")
    except BaseException:
        try:
            os.remove(tmp)
        except OSError:
            pass
        raise
    if os.path.exists(out):
        os.remove(out)
    os.replace(tmp, out)
    say("")
    say("OK: %s" % out)
    say("  %s, sha256 %s (as recorded in the release)" % (human(out_info["size"]), out_info["sha256"]))
    say("  Burn it to a blank single-layer DVD-R at the slowest speed and verify the disc; see README.md.")


if __name__ == "__main__":
    main()
