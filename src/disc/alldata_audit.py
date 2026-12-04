#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.13"
# dependencies = []
# ///
"""alldata_audit.py CANDIDATE FACTORY - 2048-B block hashes of CANDIDATE found in FACTORY
(same rule as kiwi-tools/src/disc/iso_audit.py: zero/constant blocks ignored). Prints matching
regions so they can be traced to a structure."""
import os, sys, pathlib  # noqa: E401  kiwi-tools path bootstrap: makes every src/<area>/ importable, sets KIWI_WORK
_REPO = next(p for p in pathlib.Path(__file__).resolve().parents if (p / "pyproject.toml").is_file())
sys.path[:0] = [str(d) for d in sorted((_REPO / "src").iterdir()) if d.is_dir() and str(d) not in sys.path]
os.environ.setdefault("KIWI_WORK", str(_REPO.parent))  # work folder: inputs and outputs live outside the repo
import sys, hashlib
SS = 2048
def it(path):
    with open(path, 'rb') as f:
        i = 0
        while True:
            buf = f.read(1 << 24)
            if not buf: break
            for k in range(0, len(buf) - SS + 1, SS):
                b = buf[k:k + SS]
                if b.count(b[0]) != SS: yield i, hashlib.md5(b).digest()
                i += 1
fac = {h for _, h in it(sys.argv[2])}
hits = [i for i, h in it(sys.argv[1]) if h in fac]
print('matching blocks', len(hits))
runs = []
for i in hits:
    if runs and runs[-1][1] == i - 1: runs[-1][1] = i
    else: runs.append([i, i])
for a, b in runs[:40]: print('  blocks %d-%d  bytes %d-%d' % (a, b, a * SS, (b + 1) * SS))
sys.exit(1 if hits else 0)
