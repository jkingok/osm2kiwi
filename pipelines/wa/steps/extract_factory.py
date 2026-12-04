#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.13"
# dependencies = []
# ///
"""extract_factory.py FACTORY.iso OUTDIR - copy the reference-disc files the build reads
(ALLDATA.KWI, INDEXDAT.KWI, IDX/ZONESEL.IDX, IDX/ZN*SRC.IDX, IDX/ARGSR001.IDX) out of the
factory ISO. Everything else on the disc is carried by iso_build.py straight from the ISO."""
import os, sys, pathlib  # noqa: E401  kiwi-tools path bootstrap: makes every src/<area>/ importable, sets KIWI_WORK
_REPO = next(p for p in pathlib.Path(__file__).resolve().parents if (p / "pyproject.toml").is_file())
sys.path[:0] = [str(d) for d in sorted((_REPO / "src").iterdir()) if d.is_dir() and str(d) not in sys.path]
os.environ.setdefault("KIWI_WORK", str(_REPO.parent))  # work folder: inputs and outputs live outside the repo
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
from iso_read import ISO
NEED = ['/ALLDATA.KWI', '/INDEXDAT.KWI', '/IDX/ZONESEL.IDX', '/IDX/ARGSR001.IDX'] + \
       ['/IDX/ZN%sSRC.IDX' % z for z in ('SAD', 'ITS', 'FWY', 'POI', 'ARC')]
iso = ISO(sys.argv[1]); out = sys.argv[2]
for p in NEED:
    ext, size = iso.find(p)
    dst = os.path.join(out, p.lstrip('/')); os.makedirs(os.path.dirname(dst), exist_ok=True)
    iso.f.seek(ext * 2048); left = size
    with open(dst, 'wb') as f:
        while left:
            b = iso.f.read(min(left, 16 << 20)); f.write(b); left -= len(b)
    print(p, size)
