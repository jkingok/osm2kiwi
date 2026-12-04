#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.13"
# dependencies = []
# ///
import os, sys, pathlib  # noqa: E401  kiwi-tools path bootstrap: makes every src/<area>/ importable, sets KIWI_WORK
_REPO = next(p for p in pathlib.Path(__file__).resolve().parents if (p / "pyproject.toml").is_file())
sys.path[:0] = [str(d) for d in sorted((_REPO / "src").iterdir()) if d.is_dir() and str(d) not in sys.path]
os.environ.setdefault("KIWI_WORK", str(_REPO.parent))  # work folder: inputs and outputs live outside the repo
import sys,struct,re
for fn in sys.argv[1:]:
    with open(fn,'rb') as f: b=f.read(65536)
    print('=====',fn.split('/')[-1], b[:4], b[8:24].hex())
    for m in re.finditer(b'DCTF',b):
        o=m.start(); typ=b[o+4:o+8]; n=struct.unpack('>I',b[o+12:o+16])[0]
        if n>200: continue
        recs=[]
        for i in range(n):
            r=b[o+16+16*i:o+32+16*i]
            recs.append('%s.%s.%s%d%s'%(r[0:4].decode('latin1'),r[4:8].decode('latin1'),r[8:10].decode('latin1'),struct.unpack('>H',r[10:12])[0] if r[10:12].isascii()==False or not r[10:12].isalpha() else 0, ('+'+r[10:12].decode('latin1')) if r[10:12].isalpha() else '') + ('' if r[12:16]==b'\0\0\0\0' else '['+r[12:16].hex()+']'))
        print(' @%x %s n=%d: %s'%(o,typ.decode('latin1'),n,' '.join(recs)))
