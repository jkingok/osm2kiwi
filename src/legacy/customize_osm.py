#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.13"
# dependencies = []
# ///
"""Prado OSM customizations, applied after osmium extract, before osm2mp.
Trickle-down edits as code: renames + easter-egg trap street. Idempotent on
renames; the trap road is inserted once per fresh extract (build_mp re-extracts)."""
import os, sys, pathlib  # noqa: E401  kiwi-tools path bootstrap: makes every src/<area>/ importable, sets KIWI_WORK
_REPO = next(p for p in pathlib.Path(__file__).resolve().parents if (p / "pyproject.toml").is_file())
sys.path[:0] = [str(d) for d in sorted((_REPO / "src").iterdir()) if d.is_dir() and str(d) not in sys.path]
os.environ.setdefault("KIWI_WORK", str(_REPO.parent))  # work folder: inputs and outputs live outside the repo
import sys
f = sys.argv[1] if len(sys.argv) > 1 else "lakelands.osm"
data = open(f, encoding="utf-8").read()

# --- renames (hit name tag + any addr:street referencing them) ---
renames = [('"Mulga Drive"', '"Garry Drive"'),
           ('"Merrit Road"', '"Joshua Road"')]
for a, b in renames:
    data = data.replace(f'v={a}', f'v={b}')

# --- trap street: Agloe Way, near the Mulga/Merrit area ---
NID, WID = 8000000000001, 8000000000101
nodes = [(NID,   -32.49180, 115.76900),
         (NID+1, -32.49185, 115.76940),
         (NID+2, -32.49190, 115.76980)]
if 'v="Agloe Way"' not in data:
    nx = "".join(f'  <node id="{i}" version="1" visible="true" lat="{la}" lon="{lo}"/>\n'
                 for i, la, lo in nodes)
    wx = (f'  <way id="{WID}" version="1" visible="true">\n'
          + "".join(f'    <nd ref="{i}"/>\n' for i, _, _ in nodes)
          + '    <tag k="highway" v="residential"/>\n'
          + '    <tag k="name" v="Agloe Way"/>\n'
          + '  </way>\n')
    iway = data.find("<way")
    data = data[:iway] + nx + data[iway:]
    irel = data.find("<relation")
    if irel == -1: irel = data.rfind("</osm>")
    data = data[:irel] + wx + data[irel:]

open(f, "w", encoding="utf-8").write(data)
print("customizations applied to", f)
