#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.13"
# dependencies = ["numpy==2.5.3"]
# ///
"""make_release.py - stage a shareable release of a built disc image: the files that are ours, a recipe for the rest.

  make_release.py BUILT.iso FACTORY.iso OUTDIR [--title TEXT] [--version-text TEXT] [--factory-label TEXT]
                  [--compress xz|zstd|zlib] [--part-size BYTES] [--encumbered FILE] [--report FILE] [--no-self-test]
                  [--no-zip]

The recipe works file by file. Each file of BUILT.iso is one of:
  take     the same file on the factory disc, unchanged (LOADING.KWI, firmware, voice, symbols): nothing shipped;
  patch    a changed factory file that still holds factory content, as listed in --encumbered (default
           [encumbered.txt](/pipelines/release/encumbered.txt): ALLDATA.KWI, the NZ zone indexes): pieces copied from that
           factory file, each with its offset, length and sha256 (in ALLDATA.KWI also its record and offset in it),
           and pieces of our own bytes. A piece is found by
           whole 2048-byte blocks (a block moved by whole blocks, like the ALLDATA support tail, is found where it
           went) and, in a block that is at least half the same as its factory counterpart, by runs of 32 or more
           equal bytes that are not one repeated byte;
  replace  any other changed factory file (COVERAGE pictures, REGION.KWI, VERSION.TXT, rebuilt indexes): in full;
  new      a file the factory disc doesn't have (ZSOURCE/, new indexes): in full.
Factory files that are not on BUILT.iso are listed as dropped, and the volume descriptor fields that differ (the
disc's own volume id) are listed too, so the user's splice_disc.py can rebuild the image from their own factory
disc with iso_build.py, the same way the assemble stage did.

OUTDIR is emptied and then holds, for a GitHub Release or any other download page (every file under 2 GiB):
  <name>.recipe.json    the file list above, the volume fields and the data's frames
  <name>.data.000 ...   our bytes, in file order, compressed in independent frames of 32 MiB and split into parts of
                        at most --part-size (default 1 GiB)
  splice_disc.py, iso_build.py, iso_profile.py   the user's tool (Python 3.9+, standard library; zstd data needs
                        Python 3.14+ or the zstandard package)
  README.md             for the people who download it ([RELEASE_README.md](/pipelines/release/RELEASE_README.md))
  SHA256SUMS
and, beside OUTDIR, <name>-release.zip: the folder's files in one archive (top folder <name>-release/) for upload
(stored, not compressed again; fixed dates and modes, so the same folder gives the same zip; --no-zip skips it). Users run `python3 splice_disc.py <their factory image>` in that folder. A factory disc that differs from ours gets
warnings, not a refusal: a taken file that differs is used as it is, a patch piece that moved is looked for (in
ALLDATA.KWI through the user's own Management Header Table: pieces carry their record and offset in it) and used where
it is found, and the result is compared with BUILT.iso's sha256, then file by file.

The last step splices OUTDIR's own splice_disc.py with FACTORY.iso into a temporary image next to OUTDIR and checks
it is identical to BUILT.iso (needs room for one more image; --no-self-test skips it). Nothing here reads the clock;
compressed bytes can differ between library versions, so the recipe also has each frame's uncompressed sha256.
"""
import os, sys, pathlib  # noqa: E401  kiwi-tools path bootstrap: makes every src/<area>/ importable, sets KIWI_WORK
_REPO = next(p for p in pathlib.Path(__file__).resolve().parents if (p / "pyproject.toml").is_file())
sys.path[:0] = [str(d) for d in sorted((_REPO / "src").iterdir()) if d.is_dir() and str(d) not in sys.path]
os.environ.setdefault("KIWI_WORK", str(_REPO.parent))  # work folder: inputs and outputs live outside the repo
import argparse, concurrent.futures, contextlib, fnmatch, hashlib, io, json, lzma, re, shutil, struct, subprocess, zipfile, zlib
import numpy as np
import iso_build

SS = 2048
MINRUN = 32                    # shortest run of equal bytes copied from the factory file inside a changed block
FRAME = 32 << 20               # uncompressed bytes per independently compressed frame
FORMAT = "kiwi-release-2"
HERE = pathlib.Path(__file__).resolve().parent
TOOLS = [HERE / "splice_disc.py", _REPO / "src/disc/iso_build.py", _REPO / "src/disc/iso_profile.py"]


# ---------------------------------------------------------------- compression
def compressor(kind):
    if kind == "xz": return lambda b: lzma.compress(b, preset=6)
    if kind == "zlib": return lambda b: zlib.compress(b, 9)
    try:
        from compression import zstd                       # Python 3.14+
        return lambda b: zstd.compress(b, level=19)
    except ImportError:
        try:
            import zstandard
            return lambda b: zstandard.ZstdCompressor(level=19).compress(b)
        except ImportError:
            raise SystemExit("--compress zstd needs Python 3.14+ or the zstandard package")


def _compress(kind, b):        # top level, so worker processes can run it
    return compressor(kind)(b)


class Data:
    """Our bytes as one stream: frames of FRAME bytes compressed in parallel, written in order into parts."""
    def __init__(self, outdir, stem, part_size, kind):
        self.dir, self.stem, self.part_size, self.kind = outdir, stem, part_size, kind
        self.n = 0; self.buf = bytearray(); self.frames = []; self.parts = []; self.f = None
        self.pool = concurrent.futures.ProcessPoolExecutor(max(1, min(8, os.cpu_count() or 1)))
        self.pending = []

    def write(self, b):
        self.buf += b; self.n += len(b)
        while len(self.buf) >= FRAME:
            self._submit(bytes(self.buf[:FRAME])); del self.buf[:FRAME]

    def _submit(self, raw):
        self.pending.append((len(raw), hashlib.sha256(raw).hexdigest(), self.pool.submit(_compress, self.kind, raw)))
        while len(self.pending) > 2 * self.pool._max_workers: self._drain_one()

    def _drain_one(self):
        n, sha, fut = self.pending.pop(0); c = fut.result()
        self.frames.append([n, len(c), sha]); self._put(c)
        print(f"\r  compressed {sum(x[0] for x in self.frames) / 2**20:,.0f} MiB of {self.n / 2**20:,.0f}", end="", flush=True)

    def _put(self, c):
        while c:
            if self.f is None:
                name = f"{self.stem}.data.{len(self.parts):03d}"
                self.f = open(os.path.join(self.dir, name), "wb"); self.parts.append([name, 0, hashlib.sha256()])
            p = self.parts[-1]; w = c[:self.part_size - p[1]]
            self.f.write(w); p[1] += len(w); p[2].update(w); c = c[len(w):]
            if p[1] >= self.part_size: self.f.close(); self.f = None

    def close(self):
        if self.buf: self._submit(bytes(self.buf)); self.buf = bytearray()
        while self.pending: self._drain_one()
        if self.frames: print()
        if self.f: self.f.close()
        self.pool.shutdown()
        return {"compression": self.kind, "frame": FRAME, "size": self.n,
                "parts": [{"name": n, "size": s, "sha256": h.hexdigest()} for n, s, h in self.parts],
                "frames": self.frames}


# ---------------------------------------------------------------- disc files
class Disc:
    """An image's files, by disc path, from its layout (the same reader iso_build.py uses)."""
    def __init__(self, path):
        with contextlib.redirect_stdout(io.StringIO()): self.L = iso_build.layout_of(path)
        self.f = open(path, "rb"); self.size = os.path.getsize(path); self.files = {}
        def walk(n, pre):
            p = pre + "/" + n["name"] if pre or n["name"] else ""
            if n["dir"]:
                for c in n["children"]: walk(c, p)
            else: self.files[p] = (n["src"]["ref"][0] * SS, n["src"]["ref"][1])
        walk(self.L["tree"], "")

    def read(self, path, off, n):
        s, size = self.files[path]; n = max(0, min(n, size - off)); self.f.seek(s + off); return self.f.read(n)

    def chunks(self, path):
        return self.ranges(path, 0, self.files[path][1])

    def ranges(self, path, off, n, step=8 << 20):
        s, size = self.files[path]; assert 0 <= off and off + n <= size, (path, off, n)
        while n:
            self.f.seek(s + off); c = self.f.read(min(step, n)); assert c, path
            off += len(c); n -= len(c); yield c

    def sha(self, path):
        h = hashlib.sha256()
        for c in self.chunks(path): h.update(c)
        return h.hexdigest()


def volume_diff(a, b, key=()):
    """[[key path, new value]] for every field of b that differs from a ("places" is worked out again)."""
    if isinstance(a, dict) and isinstance(b, dict) and a.keys() == b.keys():
        return [d for k in b if k != "places" for d in volume_diff(a[k], b[k], key + (k,))]
    return [] if a == b else [[list(key), b]]


def h64(b):
    return int.from_bytes(hashlib.blake2b(b, digest_size=8).digest(), "little") | 1


def uniform(b):
    return b.count(b[:1]) == len(b)


def pieces_for(built, factory, path):
    """Pieces of built file `path` against the factory file of the same path: ["copy", factory offset, length]
    and ["data", length], in file order, merged."""
    fsize = factory.files[path][1]; bsize = built.files[path][1]
    nf, nb = (fsize + SS - 1) // SS, (bsize + SS - 1) // SS
    H = np.zeros(nf, np.uint64)
    for j, c in enumerate(_blocks(factory, path)):
        if len(c) == SS and not uniform(c): H[j] = h64(c)
    order = np.argsort(H, kind="stable"); Hs = H[order]
    fblock = lambda off: factory.read(path, off, SS)
    M = np.full(nb, -1, np.int64); prev = -1
    for j, c in enumerate(_blocks(built, path)):
        if prev >= 0 and prev + SS < fsize and fblock(prev + SS)[:len(c)] == c:
            prev += SS; M[j] = prev; continue
        prev = -1
        if len(c) == SS and not uniform(c):
            h = np.uint64(h64(c)); k = int(np.searchsorted(Hs, h))
            while k < len(Hs) and Hs[k] == h:
                off = int(order[k]) * SS
                if fblock(off) == c: prev = off; break
                k += 1
        M[j] = prev
    out = []
    def add(kind, a, n):
        if n <= 0: return
        o = out[-1] if out else None
        if kind == "data":
            if o and o[0] == "data": o[1] += n
            else: out.append(["data", n])
        elif o and o[0] == "copy" and o[1] + o[2] == a: o[2] += n
        else: out.append(["copy", a, n])
    for j in range(nb):
        if M[j] >= 0:
            add("copy", int(M[j]), min(SS, bsize - j * SS)); continue
        c = built.read(path, j * SS, SS); best = None
        for cand in {int(M[j - 1]) + SS if j and M[j - 1] >= 0 else -1,
                     int(M[j + 1]) - SS if j + 1 < nb and M[j + 1] >= SS else -1, j * SS}:
            if 0 <= cand < fsize:
                f = factory.read(path, cand, len(c))
                eq = np.frombuffer(f.ljust(len(c), b"\0"), np.uint8) == np.frombuffer(c, np.uint8)
                if len(f) < len(c): eq[len(f):] = False
                if best is None or eq.sum() > best[1].sum(): best = (cand, eq)
        runs = []
        if best is not None:   # runs of MINRUN+ equal bytes that are not one repeated byte (zero padding is shipped)
            edges = np.flatnonzero(np.diff(np.concatenate(([0], best[1].astype(np.int8), [0]))))
            runs = [(int(s), int(e)) for s, e in zip(edges[::2], edges[1::2])
                    if e - s >= MINRUN and not uniform(c[s:e])]
        if sum(e - s for s, e in runs) * 2 < len(c):
            add("data", 0, len(c)); continue
        k = 0
        for s, e in runs:
            add("data", 0, s - k); add("copy", best[0] + s, e - s); k = e
        add("data", 0, len(c) - k)
    return out


def _blocks(disc, path):
    rest = b""
    for c in disc.chunks(path):
        c = rest + c; k = len(c) // SS * SS
        for i in range(0, k, SS): yield c[i:i + SS]
        rest = c[k:]
    if rest: yield rest



# ---------------------------------------------------------------- KIWI records (ALLDATA.KWI)
FILLER = 64                    # a run of this many one-repeated bytes or more inside a small record is shipped, not copied
SMALL_RECORD = 1 << 20         # records below this size have their filler runs shipped (record 21's cell mask)
TABLE = (2048, 2048 + 18 * 40) # the Management Header Table: record addresses, shipped whole (a factory byte left in an
                               # address, like the 32-byte unit that kiwi_compact keeps, would be wrong on another edition)


def kiwi_records(read):
    """{record number: byte offset} of the internal Management Header records of an ALLDATA.KWI (KIWI spec 5.2: 18-byte
    records from byte 2048, DSA = sector << 8 | 32-byte unit, an empty file name = data in this file). Another factory
    edition keeps the same record numbers but may space the Denso support records (4, 6, 7, 21, 27) differently."""
    t = read(2048, 18 * 40); recs = {}
    for i in range(len(t) // 18):
        dsa, = struct.unpack_from(">I", t, 18 * i)
        if dsa in (0, 0xFFFFFFFF) or any(t[18 * i + 6:18 * i + 18]): continue
        recs[i + 1] = (dsa >> 8) * SS + (dsa & 0xFF) * 32
    return recs


def anchor_pieces(pieces, factory, path, recs):
    """The Management Header Table shipped whole, copy pieces cut at every record start, filler at the end of a record (padding up to the next one) and filler
    runs inside small records shipped as data, so each copy piece lies inside one record and can be found again
    through the downloader's own record table (anchor_of)."""
    fsize = factory.files[path][1]
    starts = sorted(set(o for o in recs.values() if 0 < o < fsize))
    out = []
    def add(kind, a, n):
        if n <= 0: return
        o = out[-1] if out else None
        if kind == "data":
            if o and o[0] == "data": o[1] += n
            else: out.append(["data", n])
        else: out.append(["copy", a, n])
    for p in pieces:
        if p[0] != "copy": add("data", 0, p[1]); continue
        a, n = p[1], p[2]
        cuts = sorted({a, a + n} | {s for s in starts + [TABLE[0], TABLE[1]] if a < s < a + n})
        for x, y in zip(cuts, cuts[1:]):
            if TABLE[0] <= x < TABLE[1]: add("data", 0, y - x); continue      # the record table: always ours
            k = max((i for i, s in enumerate(starts) if s <= x), default=None)
            if k is None: add("copy", x, y - x); continue
            end = starts[k + 1] if k + 1 < len(starts) else fsize
            if end - starts[k] < SMALL_RECORD:
                b = factory.read(path, x, y - x); k0 = 0
                for m in re.finditer(rb"(.)\1{%d,}" % (FILLER - 1), b, re.S):
                    add("copy", x + k0, m.start() - k0); add("data", 0, m.end() - m.start()); k0 = m.end()
                add("copy", x + k0, y - x - k0)
            elif y == end:                       # trailing padding of a large record
                t = factory.read(path, max(x, y - (1 << 16)), min(y - x, 1 << 16))
                m = re.search(rb"(.)\1*\Z", t, re.S); pad = m.end() - m.start() if m else 0
                if pad < FILLER: pad = 0
                add("copy", x, y - x - pad); add("data", 0, pad)
            else:
                add("copy", x, y - x)
    return out


def anchor_of(off, recs):
    """[record, offset from its start] for the record a copy piece at `off` lies in, or [] before the first record."""
    best = max(((o, r) for r, o in recs.items() if o <= off), default=None)
    return [best[1], off - best[0]] if best else []


# ---------------------------------------------------------------- main
def sha_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for c in iter(lambda: f.read(1 << 23), b""): h.update(c)
    return h.hexdigest()


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("built"); ap.add_argument("factory"); ap.add_argument("outdir")
    ap.add_argument("--title", help="one line for the README and the splice script (default: the image name)")
    ap.add_argument("--version-text", default="", help="the disc's VERSION.TXT, for the README")
    ap.add_argument("--factory-label", help="how the README names the factory disc (default: its file name)")
    ap.add_argument("--compress", default="xz", choices=["xz", "zstd", "zlib"],
                    help="xz (default) works with any Python 3.9+; zstd needs Python 3.14+ or the zstandard package")
    ap.add_argument("--part-size", type=int, default=1 << 30, help="largest data part in bytes (default 1 GiB)")
    ap.add_argument("--encumbered", default=str(HERE / "encumbered.txt"),
                    help="disc paths or glob patterns of changed files that keep factory content, to be patched "
                         "(default: encumbered.txt beside this script); every other changed file ships in full")
    ap.add_argument("--no-zip", action="store_true", help="don't write OUTDIR.zip")
    ap.add_argument("--report", help="also write a per-file table (TSV) here")
    ap.add_argument("--no-self-test", action="store_true")
    a = ap.parse_args()
    for p in (a.built, a.factory):
        if not os.path.isfile(p): raise SystemExit(f"no such image: {p} (run the assemble stage first)")
    if not 0 < a.part_size < 2 << 30: raise SystemExit("--part-size must be under 2 GiB (GitHub's limit per file)")
    stem = pathlib.Path(a.built).stem; out = pathlib.Path(a.outdir)
    if out.exists(): shutil.rmtree(out)
    zipped = out.with_name(f"{stem}-release.zip")
    if zipped.exists(): zipped.unlink()
    out.mkdir(parents=True)

    print(f"release of {a.built} against {a.factory}")
    built, factory = Disc(a.built), Disc(a.factory)
    data = Data(str(out), stem, a.part_size, a.compress)
    enc = encumbrances(a.encumbered)
    files, report = [], []
    fsha = {}
    for path, (_, size) in built.files.items():
        sha = built.sha(path); e = {"path": path, "how": "new", "size": size, "sha256": sha}; recs = {}
        if path in factory.files:
            fsha[path] = factory.sha(path); fsize = factory.files[path][1]
            if fsha[path] == sha: e["how"] = "take"
            elif enc(path):
                e["how"], e["pieces"] = "patch", pieces_for(built, factory, path)
                if path == "/ALLDATA.KWI":
                    recs = {r: o for r, o in kiwi_records(lambda o, n: factory.read(path, o, n)).items() if o < fsize}
                if recs: e["pieces"] = anchor_pieces(e["pieces"], factory, path, recs)
            else: e["how"] = "replace"
        elif enc(path):
            print(f"\r  note: {path} is listed as encumbered but is not on the factory disc; shipped in full")
        if e["how"] in ("new", "replace"):
            e["data"] = data.n
            for c in built.chunks(path): data.write(c)
            report.append([path, e["how"], size, 0, size])
        elif e["how"] == "patch":
            off = 0; copied = 0
            for p in e["pieces"]:
                if p[0] == "copy":
                    h = hashlib.sha256()
                    for c in factory.ranges(path, p[1], p[2]): h.update(c)
                    p += [h.hexdigest(), hashlib.sha256(factory.read(path, p[1], min(p[2], SS))).hexdigest()[:16]]
                    if recs: p += anchor_of(p[1], recs)
                    copied += p[2]
                else:
                    p[:] = ["data", data.n, p[1]]
                    for c in built.ranges(path, off, p[2]): data.write(c)
                off += p[2]
            report.append([path, "patch", size, copied, size - copied])
        else:
            report.append([path, "take", size, size, 0])
        files.append(e)
        print(f"\r  {e['how']:<8} {path}{' ' * 20}")
    drop = [p for p in factory.files if p not in built.files]
    recipe = {
        "format": FORMAT, "title": a.title or stem, "stem": stem, "version_text": a.version_text,
        "made_by": f"kiwi-tools {_commit()}",
        "output": {"name": pathlib.Path(a.built).name, "size": os.path.getsize(a.built), "sha256": sha_file(a.built)},
        "factory": {"label": a.factory_label or pathlib.Path(a.factory).stem, "size": factory.size,
                    "volume_id": factory.L["volume"]["udf_pvd"]["volume_id"]},
        "volume": volume_diff(factory.L["volume"], built.L["volume"]),
        "drop": drop,
        "data": data.close(),
        "files": files,
    }
    for p in drop: report.append([p, "drop", factory.files[p][1], 0, 0])
    _write_recipe(out / f"{stem}.recipe.json", recipe)
    for t in TOOLS: shutil.copyfile(t, out / t.name)
    _readme(out, recipe, a)
    with open(out / "SHA256SUMS", "w", newline="\n") as f:
        for p in sorted(out.iterdir()):
            if p.name != "SHA256SUMS": f.write(f"{sha_file(p)}  {p.name}\n")
    shipped = sum(r[4] for r in report); took = sum(r[3] for r in report)
    print(f"release -> {out}: {sum(p.stat().st_size for p in out.iterdir()):,} bytes on disk; "
          f"{shipped:,} bytes of ours, {took:,} bytes read from the factory disc")
    for how in ("take", "patch", "replace", "new", "drop"):
        names = [r[0] for r in report if r[1] == how]
        if names: print(f"  {how:<8} {len(names):>4}  {', '.join(names[:6])}{' ...' if len(names) > 6 else ''}")
    if a.report:
        with open(a.report, "w", newline="\n") as f:
            f.write("path\thow\tbytes\tfrom_factory_disc\tshipped\n")
            for r in report: f.write("\t".join(map(str, r)) + "\n")
        print(f"  per-file table -> {a.report}")
    if not a.no_self_test: _self_test(out, a, recipe)
    if not a.no_zip: _zip(out, zipped)


def _write_recipe(path, r):
    """One file per line, so a diff of two releases reads well."""
    head = {k: v for k, v in r.items() if k not in ("files", "data", "drop")}
    lines = ["{"] + [f" {json.dumps(k)}: {json.dumps(v)}," for k, v in head.items()]
    d = {k: v for k, v in r["data"].items() if k != "frames"}
    lines += [f' "data": {json.dumps(d)[:-1]}, "frames": [']
    lines += [f"  {json.dumps(x)}," for x in r["data"]["frames"]]
    if r["data"]["frames"]: lines[-1] = lines[-1][:-1]
    lines += [" ]},", ' "drop": [']
    lines += [f"  {json.dumps(x)}," for x in r["drop"]]
    if r["drop"]: lines[-1] = lines[-1][:-1]
    lines += [" ],", ' "files": [']
    lines += [f"  {json.dumps(x)}," for x in r["files"]]
    if r["files"]: lines[-1] = lines[-1][:-1]
    lines += [" ]", "}"]
    text = "\n".join(lines) + "\n"
    assert json.loads(text) == r
    path.write_text(text, encoding="utf-8", newline="\n")


def encumbrances(path):
    """A test for disc paths listed (exactly or by glob pattern) in the encumbrance file."""
    pats = []
    for line in open(path, encoding="utf-8"):
        line = line.split("#", 1)[0].strip()
        if line: pats.append(line if line.startswith("/") else "/" + line)
    return lambda p: any(fnmatch.fnmatchcase(p, x) for x in pats)


def _zip(out, z):
    """<stem>-release.zip beside OUTDIR, holding OUTDIR's files in one folder <stem>-release/; deterministic: no
    clock, fixed modes."""
    top = z.stem; tmp = z.with_name(z.name + ".partial")
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_STORED, allowZip64=True) as zf:
        for p in sorted(out.iterdir()):
            if not p.is_file() or p.name.startswith("."): continue
            info = zipfile.ZipInfo(f"{top}/{p.name}", date_time=(1980, 1, 1, 0, 0, 0))
            info.external_attr = (0o100755 if p.suffix == ".py" else 0o100644) << 16
            info.create_system = 3                       # Unix, so the modes above are kept
            with open(p, "rb") as src, zf.open(info, "w", force_zip64=p.stat().st_size > 0x7FFFFFFF) as dst:
                shutil.copyfileobj(src, dst, 1 << 23)
    os.replace(tmp, z)
    size = z.stat().st_size
    print(f"zip -> {z}: {size:,} bytes" + ("" if size < 2 << 30 else
          "\n  WARNING: over 2 GiB, GitHub's limit for one release file: upload the folder's files instead"))


def _commit():
    try:
        return subprocess.run(["git", "-C", str(_REPO), "rev-parse", "--short=12", "HEAD"], capture_output=True,
                              text=True, check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return "unknown"


def _readme(out, r, a):
    t = (HERE / "RELEASE_README.md").read_text(encoding="utf-8")
    parts = "\n".join(f"| `{p['name']}` | part {i + 1} of {len(r['data']['parts'])} of the data |"
                      for i, p in enumerate(r["data"]["parts"]))
    count = lambda how: sum(1 for f in r["files"] if f["how"] == how)
    py = "Python 3.14 or later, or Python 3.9 or later with `pip install zstandard`" if r["data"]["compression"] == "zstd" \
        else "Python 3.9 or later"
    for k, v in {"TITLE": r["title"], "COMMIT": r["made_by"].split()[-1], "VERSION_TEXT": r["version_text"] or "-",
                 "FACTORY_LABEL": r["factory"]["label"], "FACTORY_VOLUME": r["factory"]["volume_id"],
                 "STEM": r["stem"], "PARTS": parts, "OUTPUT": r["output"]["name"],
                 "OUTPUT_SIZE": f"{r['output']['size']:,}", "OUTPUT_SHA256": r["output"]["sha256"], "PYTHON": py,
                 "TAKE": str(count("take")), "PATCH": str(count("patch"))}.items():
        t = t.replace(f"@@{k}@@", v)
    (out / "README.md").write_text(t, encoding="utf-8", newline="\n")


def _self_test(out, a, r):
    tmp = out.parent / f".{r['stem']}.selftest.iso"
    print(f"self-test: splicing {a.factory} with the release into {tmp}")
    try:
        res = subprocess.run([sys.executable, str(out / "splice_disc.py"), a.factory, "-o", str(tmp), "--force"])
        if res.returncode != 0 or not tmp.exists() or sha_file(tmp) != r["output"]["sha256"]:
            raise SystemExit("self-test FAILED: the release does not rebuild the image from this factory disc")
        print("self-test OK: identical to", a.built)
    finally:
        if tmp.exists(): tmp.unlink()


if __name__ == "__main__":
    main()
