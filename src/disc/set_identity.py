#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.13"
# dependencies = []
# ///
"""set_identity.py - give a build its own release identity, the way a factory release bump does
(see ISO_COMPARE.md: volume id, VERSION.TXT, ALLDATA data version, INDEXDAT build stamp change together).

  set_identity.py layout IN_LAYOUT.json OUT_LAYOUT.json --volume-id 464210-9926
      Rewrites the volume id in the ISO PVD, Joliet SVD (UCS-2BE), UDF PVD, LVD and FSD (lv_id, fs_id).
  set_identity.py indexdat IN_INDEXDAT.KWI OUT_INDEXDAT.KWI --stamp 2026-11-27T15:45:00
      Rewrites the BCD build stamp at bytes 12-19 (yyyy mm dd hh mm ss 00; factory: 20 17 03 31 15 28 00 00).
VERSION.TXT is set by iso_build.py --version-text; the ALLDATA data version by kiwi_compact.py --data-version."""
import os, sys, pathlib  # noqa: E401  kiwi-tools path bootstrap: makes every src/<area>/ importable, sets KIWI_WORK
_REPO = next(p for p in pathlib.Path(__file__).resolve().parents if (p / "pyproject.toml").is_file())
sys.path[:0] = [str(d) for d in sorted((_REPO / "src").iterdir()) if d.is_dir() and str(d) not in sys.path]
os.environ.setdefault("KIWI_WORK", str(_REPO.parent))  # work folder: inputs and outputs live outside the repo
import sys, json, argparse, re

def bcd(n): return ((n // 10) << 4) | (n % 10)

def do_layout(a):
    v = a.volume_id
    assert re.fullmatch(r"\d{6}-\d{4}", v), "keep the factory format NNNNNN-NNNN"
    L = json.load(open(a.inp)); n = 0
    def walk(x):
        nonlocal n
        if isinstance(x, dict):
            for k, val in list(x.items()):
                if k in ("volume_id", "lv_id", "fs_id") and isinstance(val, str):
                    if val == "464210-2900" or re.fullmatch(r"\d{6}-\d{4}", val):
                        x[k] = v; n += 1
                    elif re.fullmatch(r"[0-9a-f]{64}", val):
                        raw = bytes.fromhex(val)
                        if raw[0] == 0:   # Joliet UCS-2BE
                            x[k] = v.encode("utf-16-be").ljust(32, b"\0").hex(); n += 1
                        else:
                            x[k] = v.encode("ascii").ljust(32, b"\0").hex(); n += 1
                else: walk(val)
        elif isinstance(x, list):
            for i in x: walk(i)
    walk(L)
    json.dump(L, open(a.out, "w"), indent=1)
    print(f"volume id -> {v} in {n} fields")
    assert n == 7, "expected 7 fields: ISO PVD, Joliet SVD, UDF PVD volume_id; lv_id x3 (LVD, IUVD, FSD); FSD fs_id"

def do_indexdat(a):
    b = bytearray(open(a.inp, "rb").read())
    assert b[:11] == b"DCTR2.30_AU", "not a Denso INDEXDAT.KWI"
    m = re.fullmatch(r"(\d\d)(\d\d)-(\d\d)-(\d\d)T(\d\d):(\d\d):(\d\d)", a.stamp)
    vals = [int(x) for x in m.groups()]
    old = b[12:20].hex()
    b[12:20] = bytes(bcd(x) for x in vals) + b"\0"
    open(a.out, "wb").write(b)
    print(f"INDEXDAT stamp {old} -> {b[12:20].hex()}")

ap = argparse.ArgumentParser(); sp = ap.add_subparsers(dest="cmd", required=True)
p = sp.add_parser("layout"); p.add_argument("inp"); p.add_argument("out"); p.add_argument("--volume-id", required=True)
p = sp.add_parser("indexdat"); p.add_argument("inp"); p.add_argument("out"); p.add_argument("--stamp", required=True)
a = ap.parse_args(); {"layout": do_layout, "indexdat": do_indexdat}[a.cmd](a)
