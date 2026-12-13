#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.13"
# dependencies = ["numpy==2.5.3"]
# ///
"""make_release.py - stage a shareable release of a built disc image: only what is not on the factory disc.

  make_release.py BUILT.iso FACTORY.iso OUTDIR [--title TEXT] [--factory-label TEXT] [--part-size BYTES]
                  [--report FILE] [--no-self-test]

OUTDIR is emptied and then holds, for a GitHub Release or any other download page (every file well under 2 GiB):
  <name>.recipe.json   how to rebuild BUILT.iso byte for byte: ranges copied from the factory image, fills, literal data
  <name>.data.000 ...  the literal data, zlib-compressed and split into parts of at most --part-size (default 1 GiB)
  splice_disc.py       the user's tool (Python 3.8+, standard library only; macOS, Windows, Linux)
  README.md            for the people who download it ([RELEASE_README.md](/pipelines/release/RELEASE_README.md))
  SHA256SUMS
Users run `python3 splice_disc.py <their factory image>` in that folder; the result is checked against BUILT.iso's sha256.

What goes into the data. Everything else is read from the user's own factory disc:
  - a 2048-byte sector that is anywhere on the factory disc is copied from there (it is never shipped);
  - a sector of one repeated byte is written as a fill;
  - any other sector is compared with its factory counterpart: the factory sector at the same position, and the
    continuations of the copied runs before and after it (a block moved by whole sectors, like the ALLDATA support
    tail). If at least half of it equals the best counterpart, it becomes one "X" step: the counterpart is read from
    the factory disc and only a bitmap of the differing bytes and those bytes are shipped (patched headers, management
    tables, the edge of a moved block); otherwise runs of 32 or more equal bytes are still copied and the rest is
    shipped.
So the release never holds a factory sector, nor a run of 32 bytes equal to the factory bytes at that place, and in
a factory-derived sector not even one such byte. --report lists, per disc file, how many bytes come from the factory
disc and how many are shipped.

The last step splices OUTDIR's own splice_disc.py with FACTORY.iso into a temporary image next to OUTDIR and checks it
(needs room for one more image; --no-self-test skips it). Nothing here reads the clock. The zlib stream can differ
between zlib builds, so the parts' sha256 are per machine; the recipe also records the sha256 of the uncompressed data.
"""
import os, sys, pathlib  # noqa: E401  kiwi-tools path bootstrap: makes every src/<area>/ importable, sets KIWI_WORK
_REPO = next(p for p in pathlib.Path(__file__).resolve().parents if (p / "pyproject.toml").is_file())
sys.path[:0] = [str(d) for d in sorted((_REPO / "src").iterdir()) if d.is_dir() and str(d) not in sys.path]
os.environ.setdefault("KIWI_WORK", str(_REPO.parent))  # work folder: inputs and outputs live outside the repo
import argparse, bisect, hashlib, json, shutil, struct, subprocess, zlib
import numpy as np

SS = 2048
CH = 4096                      # sectors per sequential read (8 MiB)
MINRUN = 32                    # shortest run of factory bytes taken from the factory disc in a mostly-new sector
FORMAT = "kiwi-splice-1"
HERE = pathlib.Path(__file__).resolve().parent


def h64(b):
    return int.from_bytes(hashlib.blake2b(b, digest_size=8).digest(), "little") | 1      # 0 marks fills


def uniform(s):
    return s.count(s[:1]) == len(s)


class Sectors:
    """Random-access sector reader with read-ahead (one per access pattern, so they don't evict each other)."""
    def __init__(self, path):
        self.f = open(path, "rb"); self.n = os.path.getsize(path) // SS; self.base = 0; self.buf = b""

    def get(self, lba):
        if not 0 <= lba < self.n: return None
        k = lba - self.base
        if not 0 <= k < len(self.buf) // SS:
            self.f.seek(lba * SS); self.buf = self.f.read(256 * SS); self.base = lba; k = 0
        return self.buf[k * SS:(k + 1) * SS]


def chunks(path):
    with open(path, "rb") as f:
        i = 0
        while True:
            c = f.read(CH * SS)
            if not c: return
            yield i, c
            i += len(c) // SS


def index_factory(path):
    n = os.path.getsize(path) // SS
    H = np.zeros(n, np.uint64)
    for i, c in chunks(path):
        for k in range(len(c) // SS):
            s = c[k * SS:(k + 1) * SS]
            if not uniform(s): H[i + k] = h64(s)
    order = np.argsort(H, kind="stable")
    return H[order], order


def match_sectors(built, factory, Hs, order):
    """Per built sector: factory LBA with identical bytes (>= 0), -1 none, -2 a fill."""
    n = os.path.getsize(built) // SS
    M = np.full(n, -1, np.int64); fac = Sectors(factory); prev = -1
    for i, c in chunks(built):
        for k in range(len(c) // SS):
            s = c[k * SS:(k + 1) * SS]
            if uniform(s): M[i + k] = -2; prev = -1; continue
            if prev >= 0 and fac.get(prev + 1) == s:
                prev += 1; M[i + k] = prev; continue
            h = np.uint64(h64(s)); j = int(np.searchsorted(Hs, h)); prev = -1
            while j < len(Hs) and Hs[j] == h:
                lba = int(order[j])
                if fac.get(lba) == s: prev = lba; break
                j += 1
            M[i + k] = prev
        print(f"\r  matched {min(i + CH, n):,}/{n:,} sectors", end="", flush=True)
    print()
    return M


class Data:
    """Literal bytes: one zlib stream split into parts; sha256 of the uncompressed stream and of each part."""
    def __init__(self, outdir, stem, part_size):
        self.dir, self.stem, self.part_size = outdir, stem, part_size
        self.z = zlib.compressobj(6); self.sha = hashlib.sha256(); self.n = 0
        self.parts = []; self.f = None

    def write(self, b):
        self.sha.update(b); self.n += len(b); self._put(self.z.compress(b))

    def _put(self, c):
        while c:
            if self.f is None:
                name = f"{self.stem}.data.{len(self.parts):03d}"
                self.f = open(os.path.join(self.dir, name), "wb"); self.parts.append([name, 0, hashlib.sha256()])
            p = self.parts[-1]; w = c[:self.part_size - p[1]]
            self.f.write(w); p[1] += len(w); p[2].update(w); c = c[len(w):]
            if p[1] >= self.part_size: self.f.close(); self.f = None

    def close(self):
        self._put(self.z.flush())
        if self.f: self.f.close()
        return [{"name": n, "size": s, "sha256": h.hexdigest()} for n, s, h in self.parts]


def iso_files(path):
    """(start byte, end byte, path) of every file extent, from the Joliet tree (ISO 9660 names if there is none)."""
    f = open(path, "rb")
    def rd(lba, n): f.seek(lba * SS); return f.read(n)
    root, joliet, lba = None, False, 16
    while True:
        d = rd(lba, SS)
        if len(d) < SS or d[1:6] != b"CD001" or d[0] == 255: break
        if d[0] == 1 and root is None: root = d[156:190]
        if d[0] == 2 and d[88:91] in (b"%/@", b"%/C", b"%/E"): root, joliet = d[156:190], True
        lba += 1
    out, seen = [], set()
    def walk(rec, prefix):
        ext, size = struct.unpack_from("<I", rec, 2)[0], struct.unpack_from("<I", rec, 10)[0]
        if ext in seen: return
        seen.add(ext); d = rd(ext, size); i = 0
        while i < len(d):
            ln = d[i]
            if ln == 0: i = (i // SS + 1) * SS; continue
            r = d[i:i + ln]; name = r[33:33 + r[32]]; i += ln
            if name in (b"\0", b"\1"): continue
            name = (name.decode("utf-16-be") if joliet else name.decode("latin-1")).split(";")[0]
            if r[25] & 2: walk(r, prefix + "/" + name)
            else:
                s = struct.unpack_from("<I", r, 2)[0] * SS
                out.append((s, s + struct.unpack_from("<I", r, 10)[0], prefix + "/" + name))
    if root: walk(root, "")
    return sorted(out)


class Recipe:
    """Ops in image order, merged; per-file byte counts for the report."""
    def __init__(self, data, files):
        self.ops, self.data, self.pos = [], data, 0
        self.used = hashlib.sha256(); self.used_n = 0
        self.files = files; self.starts = [s for s, _, _ in files]
        self.count = {}                       # path -> [factory, fill, shipped in factory-derived sectors, shipped]

    def _tally(self, n, col, p=None):
        p = self.pos if p is None else p
        while n > 0:
            j = bisect.bisect_right(self.starts, p) - 1
            if j >= 0 and p < self.files[j][1]: name, end = self.files[j][2], self.files[j][1]
            else:
                name = "(ISO and UDF file system, padding)"
                end = self.starts[j + 1] if j + 1 < len(self.starts) else p + n
            k = min(n, end - p); self.count.setdefault(name, [0, 0, 0, 0])[col] += k; p += k; n -= k

    def F(self, off, b):
        n = len(b); self.used.update(b); self.used_n += n; self._tally(n, 0)
        o = self.ops[-1] if self.ops else None
        if o and o[0] == "F" and o[1] + o[2] == off: o[2] += n
        else: self.ops.append(["F", off, n])
        self.pos += n

    def Z(self, n, byte):
        self._tally(n, 1); o = self.ops[-1] if self.ops else None
        if o and o[0] == "Z" and o[2] == byte: o[1] += n
        else: self.ops.append(["Z", n, byte])
        self.pos += n

    def X(self, off, fac, b, eq):
        """One sector, mostly factory: its factory counterpart, then a bitmap of the bytes that differ and those bytes."""
        n = len(b); self.used.update(fac); self.used_n += n
        diff = ~eq; nd = int(diff.sum())
        self.data.write(np.packbits(diff, bitorder="little").tobytes() + np.frombuffer(b, np.uint8)[diff].tobytes())
        self._tally(n - nd, 0); self._tally(nd, 2, self.pos + n - nd)      # (by count; a sector rarely spans two files)
        self.ops.append(["X", off, n]); self.pos += n

    def D(self, b):
        n = len(b); self.data.write(b); self._tally(n, 3)
        o = self.ops[-1] if self.ops else None
        if o and o[0] == "D": o[1] += n
        else: self.ops.append(["D", n])
        self.pos += n


def runs(mask):
    """[(start, end, equal?)] of a boolean array."""
    cut = np.flatnonzero(np.diff(mask.view(np.int8))) + 1
    b = [0, *cut.tolist(), len(mask)]
    return [(b[k], b[k + 1], bool(mask[b[k]])) for k in range(len(b) - 1)]


def f_of(lba, cands, want):
    return cands[want.index(lba)].get(lba)


def build(built, factory, M, rec):
    n = len(M); idx = np.arange(n); hit = M >= 0
    prev = np.maximum.accumulate(np.where(hit, idx, -1))
    nxt = np.minimum.accumulate(np.where(hit, idx, n)[::-1])[::-1]
    cands = [Sectors(factory), Sectors(factory), Sectors(factory)]       # same position, after the run before, before the run after
    for i, c in chunks(built):
        for k in range(len(c) // SS):
            j = i + k; s = c[k * SS:(k + 1) * SS]; m = int(M[j])
            if m >= 0: rec.F(m * SS, s); continue
            if m == -2: rec.Z(SS, s[0]); continue
            a = np.frombuffer(s, np.uint8); best = (-1, None, None)
            want = [j, int(M[prev[j]]) + j - int(prev[j]) if prev[j] >= 0 else None,
                    int(M[nxt[j]]) - (int(nxt[j]) - j) if nxt[j] < n else None]
            for lba, r in zip(want, cands):
                if lba is None or lba in (best[1],): continue
                f = r.get(lba)
                if f is None: continue
                eq = a == np.frombuffer(f, np.uint8); e = int(eq.sum())
                if e > best[0]: best = (e, lba, eq)
            e, lba, eq = best
            if e < MINRUN: rec.D(s); continue
            if e * 2 >= SS: rec.X(lba * SS, f_of(lba, cands, want), s, eq); continue
            for x, y, v in runs(eq):
                if v and y - x >= MINRUN: rec.F(lba * SS + x, s[x:y])
                else: rec.D(s[x:y])
        print(f"\r  recipe {min(i + CH, n):,}/{n:,} sectors, {len(rec.ops):,} steps, {rec.data.n / 1e6:,.1f} MB shipped", end="", flush=True)
    print()


def sha_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 23), b""): h.update(b)
    return h.hexdigest()


def write_recipe(path, head, ops):
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(head, indent=1)[:-2] + ',\n "ops": [\n')
        f.write(",\n".join(json.dumps(o, separators=(",", ":")) for o in ops))
        f.write("\n ]\n}\n")


def main():
    ap = argparse.ArgumentParser(description="Stage a release (only what is not on the factory disc) and its splice script.")
    ap.add_argument("built"); ap.add_argument("factory"); ap.add_argument("outdir")
    ap.add_argument("--title", help="one line for the README and the splice script (default: the image name)")
    ap.add_argument("--version-text", default="", help="the disc's VERSION.TXT, for the README")
    ap.add_argument("--factory-label", help="how the README names the factory disc (default: its file name)")
    ap.add_argument("--part-size", type=int, default=1 << 30, help="largest data part in bytes (default 1 GiB)")
    ap.add_argument("--report", help="per-file TSV of factory and shipped bytes (keep it out of OUTDIR)")
    ap.add_argument("--no-self-test", action="store_true")
    a = ap.parse_args()
    if not 1 << 20 <= a.part_size < 2 << 30: raise SystemExit("--part-size must be between 1 MiB and 2 GiB")
    for p in (a.built, a.factory):
        if not os.path.isfile(p): raise SystemExit(f"no such image: {p} (run the assemble stage first)")
        if os.path.getsize(p) % SS: raise SystemExit(f"{p}: size is not a whole number of 2048-byte sectors")
    stem = pathlib.Path(a.built).stem; out = pathlib.Path(a.outdir)
    if out.exists(): shutil.rmtree(out)
    out.mkdir(parents=True)

    print(f"release: {a.built} against {a.factory} -> {out}")
    print("  indexing the factory disc"); Hs, order = index_factory(a.factory)
    print("  matching sectors"); M = match_sectors(a.built, a.factory, Hs, order)
    data = Data(str(out), stem, a.part_size)
    rec = Recipe(data, iso_files(a.built))
    build(a.built, a.factory, M, rec)
    parts = data.close()
    assert rec.pos == os.path.getsize(a.built)

    commit = subprocess.run(["git", "-C", str(_REPO), "rev-parse", "--short", "HEAD"], capture_output=True, text=True).stdout.strip()
    built_sha, fac_sha = sha_file(a.built), sha_file(a.factory)
    label = a.factory_label or pathlib.Path(a.factory).stem
    head = {"format": FORMAT, "title": a.title or stem, "stem": stem, "version_text": a.version_text,
            "made_by": f"kiwi-tools {commit or '?'} pipelines/release/make_release.py",
            "output": {"name": pathlib.Path(a.built).name, "size": os.path.getsize(a.built), "sha256": built_sha},
            "factory": {"label": label, "size": os.path.getsize(a.factory), "sha256": fac_sha,
                        "used_bytes": rec.used_n, "used_sha256": rec.used.hexdigest()},
            "data": {"compression": "zlib", "size": data.n, "sha256": data.sha.hexdigest(), "parts": parts}}
    write_recipe(out / f"{stem}.recipe.json", head, rec.ops)
    shutil.copyfile(HERE / "splice_disc.py", out / "splice_disc.py")
    readme = (HERE / "RELEASE_README.md").read_text(encoding="utf-8")
    for k, v in {"TITLE": head["title"], "STEM": stem, "OUTPUT": head["output"]["name"], "OUTPUT_SHA256": built_sha,
                 "OUTPUT_SIZE": f"{head['output']['size']:,}", "VERSION_TEXT": a.version_text or "(see the image)",
                 "FACTORY_LABEL": label, "FACTORY_SIZE": f"{head['factory']['size']:,}", "FACTORY_SHA256": fac_sha,
                 "PARTS": "\n".join(f"| `{p['name']}` | map data, part {k + 1} of {len(parts)} ({p['size']:,} bytes) |" for k, p in enumerate(parts)) or "| (no data parts) | |",
                 "COMMIT": commit or "?"}.items():
        readme = readme.replace("@@" + k + "@@", v)
    (out / "README.md").write_text(readme, encoding="utf-8", newline="\n")
    names = sorted(p.name for p in out.iterdir())
    with open(out / "SHA256SUMS", "w", newline="\n") as f:
        for nm in names: f.write(f"{sha_file(out / nm)}  {nm}\n")

    if a.report:
        with open(a.report, "w", newline="\n") as f:
            f.write("path\tbytes\tfrom_factory_disc\tfill\tshipped_in_factory_derived_sectors\tshipped_other\n")
            for name in sorted(rec.count):
                c = rec.count[name]; f.write(f"{name}\t{sum(c)}\t" + "\t".join(map(str, c)) + "\n")
    t = [sum(c[k] for c in rec.count.values()) for k in range(4)]
    print(f"  {len(rec.ops):,} steps; from the factory disc {t[0]:,} B, fills {t[1]:,} B, shipped {t[2] + t[3]:,} B "
          f"({t[2]:,} B of it inside factory-derived sectors); data parts {sum(p['size'] for p in parts):,} B in {len(parts)} file(s)")
    for nm in names: print(f"    {nm}  {os.path.getsize(out / nm):,} B")

    if not a.no_self_test:
        tmp = out.parent / f".{stem}.selftest.iso"
        print(f"  self-test: splicing {a.factory} with the release into {tmp}")
        r = subprocess.run([sys.executable, str(out / "splice_disc.py"), a.factory, "-o", str(tmp), "--force"])
        if tmp.exists(): tmp.unlink()
        if r.returncode: raise SystemExit("release self-test FAILED: the splice did not reproduce the built image")
        print(f"  self-test OK: the release rebuilds {head['output']['name']} (sha256 {built_sha})")


if __name__ == "__main__":
    main()
