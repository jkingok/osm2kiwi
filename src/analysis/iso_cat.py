#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.13"
# dependencies = []
# ///
import os, sys, pathlib  # noqa: E401  kiwi-tools path bootstrap: makes every src/<area>/ importable, sets KIWI_WORK
_REPO = next(p for p in pathlib.Path(__file__).resolve().parents if (p / "pyproject.toml").is_file())
sys.path[:0] = [str(d) for d in sorted((_REPO / "src").iterdir()) if d.is_dir() and str(d) not in sys.path]
os.environ.setdefault("KIWI_WORK", str(_REPO.parent))  # work folder: inputs and outputs live outside the repo
import json,sys
prof,img,path=sys.argv[1:4]
d=json.load(open(prof))
for e in d['udf_tree']:
    if e['path']==path:
        fe=e['fe'];f=open(img,'rb');out=b'';n=fe['info_len']
        for ad in fe['ads']:
            f.seek((257+ad['pos'])*2048);out+=f.read(min(ad['len'],n));n-=ad['len']
        sys.stdout.buffer.write(out)
