#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.13"
# dependencies = []
# ///
"""verify_outputs.py WORK EXPECTED - compare build outputs with expected sha256 values.
EXPECTED lines: '<sha256>  <path relative to WORK>'. For *.gz the hash is of the
decompressed content (gzip headers carry a timestamp); for *.pkl lines are skipped
(pickle bytes are not part of the result; .npz likewise, its zip entries carry a timestamp). Exit 1 on any mismatch or missing file."""
import os, sys, pathlib  # noqa: E401  kiwi-tools path bootstrap: makes every src/<area>/ importable, sets KIWI_WORK
_REPO = next(p for p in pathlib.Path(__file__).resolve().parents if (p / "pyproject.toml").is_file())
sys.path[:0] = [str(d) for d in sorted((_REPO / "src").iterdir()) if d.is_dir() and str(d) not in sys.path]
os.environ.setdefault("KIWI_WORK", str(_REPO.parent))  # work folder: inputs and outputs live outside the repo
import gzip, hashlib, os, sys
work, exp = sys.argv[1], sys.argv[2]
bad = 0; n = 0
for line in open(exp):
    line = line.strip()
    if not line or line.startswith('#'): continue
    h, rel = line.split(None, 1)
    p = os.path.join(work, rel)
    if not os.path.exists(p):
        print('MISSING ', rel); bad += 1; continue
    d = hashlib.sha256()
    with (gzip.open(p, 'rb') if p.endswith('.gz') else open(p, 'rb')) as f:
        for b in iter(lambda: f.read(1 << 20), b''): d.update(b)
    ok = d.hexdigest() == h; n += 1
    print('OK      ' if ok else 'DIFFERS ', rel)
    bad += not ok
print('%d checked, %d bad' % (n, bad))
sys.exit(1 if bad else 0)
