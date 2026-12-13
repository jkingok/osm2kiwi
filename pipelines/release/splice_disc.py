#!/usr/bin/env python3
"""splice_disc.py - make the map disc image of this release from your own factory disc image.

  python3 splice_disc.py FACTORY.iso [-o OUT.iso] [--force]        (Windows: py splice_disc.py FACTORY.iso)

Needs Python 3.9 or later and nothing else (a release with zstd data needs Python 3.14+, or `pip install
zstandard`), and the files of this release in one folder: <name>.recipe.json, <name>.data.000 ..., iso_build.py
and iso_profile.py. Your factory image can have any name.

The recipe lists every file of the new disc: files taken from your factory disc as they are, files patched from
pieces of a factory file and our own bytes, files replaced or added in full. This script reads the file system of
your factory image, checks the files and pieces it needs against the maker's factory disc, writes the new image
with iso_build.py (the tool that built the maker's image) and compares it with the maker's image.

A factory disc that is not the same as the maker's gets warnings, not a refusal: a taken file that differs is used
as it is, a patch piece that moved is looked for, and if the image is not identical to the maker's in the end you
are told so and keep it to try. It stops only when it cannot make an image at all (a file it needs is missing, a
download is damaged, or the disk is full).
"""
import sys
if sys.version_info < (3, 9):
    sys.exit("splice_disc.py needs Python 3.9 or later (you have %d.%d); see python.org/downloads" % sys.version_info[:2])
import argparse, contextlib, glob, hashlib, io, json, lzma, os, shutil, types, zlib

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.dont_write_bytecode = True     # leave the release folder as downloaded (no __pycache__ beside the tools)
SS = 2048
FORMAT = "kiwi-release-2"
STEP = 8 << 20


def say(*a): print(*a, flush=True)


class Stop(Exception):
    pass


def decompressor(kind):
    if kind == "xz": return lambda b, n: lzma.decompress(b)
    if kind == "zlib": return lambda b, n: zlib.decompress(b)
    if kind == "zstd":
        try:
            from compression import zstd                   # Python 3.14+
            return lambda b, n: zstd.decompress(b)
        except ImportError:
            pass
        try:
            import zstandard
            return lambda b, n: zstandard.ZstdDecompressor().decompress(b, max_output_size=n)
        except ImportError:
            raise Stop("this release's data is zstd-compressed: use Python 3.14 or later, "
                       "or install the zstandard package (python3 -m pip install zstandard) and run this again")
    raise Stop(f"unknown compression {kind!r}: this release needs a newer splice_disc.py")


class Data:
    """Our bytes: independently compressed frames spread over the data parts; read by offset."""
    def __init__(self, d, folder):
        self.d = d; self.dec = decompressor(d["compression"]); self.frame = d["frame"]
        self.parts = [os.path.join(folder, p["name"]) for p in d["parts"]]
        self.starts, pos = [], 0                       # where each part starts in the compressed stream
        for p in d["parts"]: self.starts.append(pos); pos += p["size"]
        self.cpos, pos = [], 0                         # where each frame starts in the compressed stream
        for f in d["frames"]: self.cpos.append(pos); pos += f[1]
        self.cache = (-1, b"")

    def check(self):
        bad = []
        for p, path in zip(self.d["parts"], self.parts):
            if not os.path.isfile(path): bad.append(f"{p['name']} is missing")
            elif os.path.getsize(path) != p["size"]:
                bad.append(f"{p['name']} has {os.path.getsize(path):,} bytes, not {p['size']:,} (download it again)")
        if bad: raise Stop("the release is not complete:\n  " + "\n  ".join(bad))

    def _raw(self, pos, n):
        out = bytearray()
        while n:
            i = max(k for k, s in enumerate(self.starts) if s <= pos)
            with open(self.parts[i], "rb") as f:
                f.seek(pos - self.starts[i]); c = f.read(min(n, self.d["parts"][i]["size"] - (pos - self.starts[i])))
            if not c: raise Stop(f"{self.d['parts'][i]['name']} ends early (download it again)")
            out += c; pos += len(c); n -= len(c)
        return bytes(out)

    def _frame(self, k):
        if self.cache[0] != k:
            usize, csize, sha = self.d["frames"][k]
            try: b = self.dec(self._raw(self.cpos[k], csize), usize)
            except (lzma.LZMAError, zlib.error, ValueError, RuntimeError) as e: b = repr(e).encode()
            if len(b) != usize or hashlib.sha256(b).hexdigest() != sha:
                part = max(i for i, s in enumerate(self.starts) if s <= self.cpos[k])
                raise Stop(f"{self.d['parts'][part]['name']} is damaged (download it again)")
            self.cache = (k, b)
        return self.cache[1]

    def ranges(self, off, n):
        while n:
            k, o = divmod(off, self.frame); b = self._frame(k)[o:o + n]
            if not b: raise Stop("the recipe asks for more data than the release has")
            yield b; off += len(b); n -= len(b)


class Factory:
    def __init__(self, path):
        import iso_build
        self.path = path
        try:
            with contextlib.redirect_stdout(io.StringIO()): self.L = iso_build.layout_of(path)
        except Exception as e:
            raise Stop(f"cannot read the file system of {path} ({type(e).__name__}: {e}); is it an image of the "
                       f"factory map DVD, read in full?")
        self.f = open(path, "rb"); self.files = {}
        def walk(n, pre):
            p = pre + "/" + n["name"] if pre or n["name"] else ""
            if n["dir"]:
                for c in n["children"]: walk(c, p)
            else: self.files[p] = (n["src"]["ref"][0] * SS, n["src"]["ref"][1])
        walk(self.L["tree"], "")

    def ranges(self, path, off, n):
        s, size = self.files[path]
        if off < 0 or off + n > size: raise Stop(f"{path} on your factory disc is too short for this release")
        while n:
            self.f.seek(s + off); c = self.f.read(min(STEP, n))
            if not c: raise Stop(f"your factory image ends inside {path} (was the whole disc read?)")
            yield c; off += len(c); n -= len(c)

    def sha(self, path, off=0, n=None):
        h = hashlib.sha256()
        for c in self.ranges(path, off, self.files[path][1] - off if n is None else n): h.update(c)
        return h.hexdigest()


def relocate(fac, path, pieces):
    """Look for copy pieces that are not where the recipe says: at the same place within a 2048-byte block, matched by
    the hash of their first (up to) 2048 bytes, confirmed by the hash of the whole piece. {piece index: new offset}"""
    size, s0 = fac.files[path][1], fac.files[path][0]
    want = {}
    for i, p in pieces:
        want.setdefault((p[1] % SS, min(p[2], SS)), {}).setdefault(p[4], []).append((i, p))
    found = {}
    for (mod, n), heads in want.items():
        for off in range(mod, size - n + 1, SS):
            fac.f.seek(s0 + off)
            for i, p in heads.get(hashlib.sha256(fac.f.read(n)).hexdigest()[:16], []):
                if i not in found and off + p[2] <= size and fac.sha(path, off, p[2]) == p[3]:
                    found[i] = off
            if len(found) == len(pieces): return found
    return found


class Out:
    """One file of the new disc, written by iso_build.py when it gets there."""
    def __init__(self, e, fac, data, note):
        self.e, self.fac, self.data, self.note, self.size = e, fac, data, note, e["size"]

    def copy_to(self, w):
        e = self.e; self.note(e["path"])
        if e["how"] in ("new", "replace"):
            for c in self.data.ranges(e["data"], e["size"]): w.write(c)
            return
        for p in e["pieces"]:
            src = self.fac.ranges(e["path"], p[1], p[2]) if p[0] == "copy" else self.data.ranges(p[1], p[2])
            for c in src: w.write(c)


def find_recipe(path):
    if path: return path
    found = sorted(glob.glob(os.path.join(HERE, "*.recipe.json")))
    if len(found) != 1:
        raise Stop("put splice_disc.py in the folder with the release's .recipe.json file" if not found else
                   "more than one .recipe.json here: choose one with --recipe")
    return found[0]


def ask_path():
    try: p = input("Path to your factory disc image (you can drag the file here): ").strip()
    except EOFError: p = ""
    if len(p) > 1 and p[0] == p[-1] and p[0] in "'\"": p = p[1:-1]
    return p.replace("\\ ", " ") if not os.path.exists(p) else p


def splice(a):
    import iso_build
    recipe_path = find_recipe(a.recipe)
    with open(recipe_path, encoding="utf-8") as f: r = json.load(f)
    if r.get("format") != FORMAT:
        raise Stop(f"{os.path.basename(recipe_path)} is not a {FORMAT} recipe: use the splice_disc.py from the same release")
    say(r["title"])
    folder = os.path.dirname(os.path.abspath(recipe_path))
    out = os.path.abspath(a.output or os.path.join(os.getcwd(), r["output"]["name"]))
    if os.path.exists(out) and not a.force: raise Stop(f"{out} already exists (use --force to replace it)")
    if not os.path.isfile(a.factory): raise Stop(f"no such file: {a.factory}")
    if os.path.abspath(a.factory) == out: raise Stop("the output would overwrite your factory image: choose -o")
    free = shutil.disk_usage(os.path.dirname(out)).free
    if free < r["output"]["size"] + (64 << 20):
        raise Stop(f"not enough free space in {os.path.dirname(out)}: {free:,} bytes free, about "
                   f"{r['output']['size']:,} needed")
    data = Data(r["data"], folder); data.check()

    say(f"reading {a.factory}")
    fac = Factory(a.factory); warn = []
    vol = fac.L["volume"]["udf_pvd"]["volume_id"]
    if vol != r["factory"]["volume_id"]:
        warn.append(f"your factory disc is {vol}; this release was made from {r['factory']['volume_id']}")
    need = [e["path"] for e in r["files"] if e["how"] in ("take", "patch")]
    missing = [p for p in need if p not in fac.files]
    if missing:
        raise Stop("your factory disc does not have these files, which this release needs:\n  " + "\n  ".join(missing))

    if not a.skip_checks:
        say("checking the files and pieces taken from your factory disc")
        for e in r["files"]:
            if e["how"] == "take":
                if fac.files[e["path"]][1] != e["size"] or fac.sha(e["path"]) != e["sha256"]:
                    warn.append(f"{e['path']} is not the same as on the maker's factory disc; yours is used as it is")
            elif e["how"] == "patch":
                bad = [(i, p) for i, p in enumerate(e["pieces"]) if p[0] == "copy" and
                       (p[1] + p[2] > fac.files[e["path"]][1] or fac.sha(e["path"], p[1], p[2]) != p[3])]
                if not bad: continue
                say(f"  {len(bad)} piece(s) of {e['path']} are not where expected; looking for them")
                moved = relocate(fac, e["path"], bad)
                for i, off in moved.items(): e["pieces"][i][1] = off
                lost = [p for i, p in bad if i not in moved]
                if moved:
                    warn.append(f"{e['path']}: {len(moved)} piece(s) found at another place on your factory disc")
                if lost:
                    warn.append(f"{e['path']}: {len(lost)} piece(s) ({sum(p[2] for p in lost):,} bytes) differ from the "
                                f"maker's factory disc and were not found elsewhere; your bytes are used as they are")
                    for p in lost:   # a piece past the end of the file cannot be read at all
                        if p[1] + p[2] > fac.files[e["path"]][1]:
                            raise Stop(f"{e['path']} on your factory disc is too short for this release")
    for w in warn: say("WARNING:", w)

    L = fac.L
    for key, value in r["volume"]:
        d = L["volume"]
        for k in key[:-1]: d = d[k]
        d[key[-1]] = value
    keep = {e["path"] for e in r["files"]}
    extra = [p for p in fac.files if p not in keep and p not in r["drop"]]
    if extra:
        say(f"note: {len(extra)} file(s) on your factory disc are not on the maker's and are left out: "
            + ", ".join(extra[:5]) + (" ..." if len(extra) > 5 else ""))
    drop = [p for p in fac.files if p not in keep]

    def note(path):   # iso_build's own output is captured below; this goes to the terminal
        print(f"  writing {path}", file=sys.__stdout__, flush=True)
    puts = [(e["path"], Out(e, fac, data, note)) for e in r["files"] if e["how"] != "take"]
    partial = out + ".partial"
    say(f"writing {out}")
    log = io.StringIO()
    try:
        with contextlib.redirect_stdout(log):
            iso_build.cmd_build(types.SimpleNamespace(layout=L, out=partial, put=None, put_dir=None, prune=False,
                                                      drop=drop, size_limit="none", version_text=None,
                                                      put_obj=puts, no_manifest=True))
    except BaseException:
        if os.path.exists(partial): os.remove(partial)
        sys.stdout.write(log.getvalue()); raise
    say("checking the new image")
    h = hashlib.sha256(); size = 0
    with open(partial, "rb") as f:
        for c in iter(lambda: f.read(STEP), b""): h.update(c); size += len(c)
    os.replace(partial, out)
    sha = h.hexdigest()
    if sha == r["output"]["sha256"]:
        say(f"OK: {out}\n    identical to the maker's image (sha256 {sha})")
        return 0
    say(f"WARNING: {out} is not identical to the maker's image (sha256 {sha}, {size:,} bytes; the maker's is "
        f"{r['output']['sha256']}, {r['output']['size']:,} bytes).")
    say("    That is expected when your factory disc differs (see the warnings above). The image may still work:"
        "\n    try it in the car with your factory disc at hand, as the README says.")
    return 2


def main():
    ap = argparse.ArgumentParser(description="Make this release's map disc image from your own factory disc image.")
    ap.add_argument("factory", nargs="?", help="your factory disc image (any name)")
    ap.add_argument("-o", "--output", help="where to write the new image (default: the release's image name, here)")
    ap.add_argument("--recipe", help="the .recipe.json to use (default: the one beside this script)")
    ap.add_argument("--force", action="store_true", help="replace the output if it exists")
    ap.add_argument("--skip-checks", action="store_true", help="don't check the factory files first (faster)")
    a = ap.parse_args()
    if not a.factory: a.factory = ask_path()
    try:
        return splice(a)
    except Stop as e:
        say(f"STOPPED: {e}")
        return 1
    except KeyboardInterrupt:
        say("stopped")
        return 1


if __name__ == "__main__":
    sys.exit(main())
