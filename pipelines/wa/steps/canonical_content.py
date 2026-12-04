#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.13"
# dependencies = []
# ///
"""canonical_content.py IN.json.gz OUT.json.gz - put osm_levels.py output in a canonical order.

GEOS returns the same pieces in a platform-dependent order (and closed rings may start at a
different vertex), so the same OSM data gives differently ordered JSON on macOS/arm64 and
Linux/x86-64. The KIWI encoder draws whatever it is given, so order carries no meaning.
This step fixes the order: road records and background elements sorted, closed rings
rotated to start at their smallest vertex (direction kept), so every platform writes the
same bytes. The output gzip carries mtime 0."""
import os, sys, pathlib  # noqa: E401  kiwi-tools path bootstrap: makes every src/<area>/ importable, sets KIWI_WORK
_REPO = next(p for p in pathlib.Path(__file__).resolve().parents if (p / "pyproject.toml").is_file())
sys.path[:0] = [str(d) for d in sorted((_REPO / "src").iterdir()) if d.is_dir() and str(d) not in sys.path]
os.environ.setdefault("KIWI_WORK", str(_REPO.parent))  # work folder: inputs and outputs live outside the repo
import gzip, json, sys


def key(x):
    return json.dumps(x, separators=(',', ':'))


def rot(r):
    # closed ring of [x, y] points (first == last): rotate to the smallest vertex
    if len(r) > 3 and r[0] == r[-1]:
        body = r[:-1]
        i = min(range(len(body)), key=lambda k: (body[k][0], body[k][1]))
        body = body[i:] + body[:i]
        return body + [body[0]]
    return r


def canon(rec):
    rec = dict(rec)
    rec['roads'] = sorted(rec['roads'], key=key)
    bg = []
    for slot, typ, shape, elems in rec['bg']:
        if shape == 8:
            elems = [rot(p) for p in elems]
        bg.append([slot, typ, shape, sorted(elems, key=key)])
    rec['bg'] = sorted(bg, key=key)
    return rec


def main(src, dst):
    data = json.load(gzip.open(src, 'rt'))
    out = [canon(r) for r in data]
    raw = json.dumps(out, separators=(',', ':')).encode()
    with open(dst, 'wb') as f:
        with gzip.GzipFile(fileobj=f, mode='wb', mtime=0, filename='') as g:
            g.write(raw)


if __name__ == '__main__':
    main(sys.argv[1], sys.argv[2])
