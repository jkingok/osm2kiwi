#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.13"
# dependencies = []
# ///
import os, sys, pathlib  # noqa: E401  kiwi-tools path bootstrap: makes every src/<area>/ importable, sets KIWI_WORK
_REPO = next(p for p in pathlib.Path(__file__).resolve().parents if (p / "pyproject.toml").is_file())
sys.path[:0] = [str(d) for d in sorted((_REPO / "src").iterdir()) if d.is_dir() and str(d) not in sys.path]
os.environ.setdefault("KIWI_WORK", str(_REPO.parent))  # work folder: inputs and outputs live outside the repo
import json,sys,struct
prof,img,path=sys.argv[1:4]; nbytes=int(sys.argv[4]) if len(sys.argv)>4 else 1<<20
d=json.load(open(prof))
for e in d['udf_tree']:
    if e['path']==path: fe=e['fe'];break
f=open(img,'rb');f.seek((257+fe['ads'][0]['pos'])*2048);b=f.read(nbytes)
def c(o,n): return b[o:o+n].split(b'\0')[0].decode('latin-1').strip()
print('file size',fe['info_len'])
print('sysid',repr(c(12,52)),'author',repr(c(76,52)),'sysident',b[128:160].hex())
print('fmt',repr(c(160,64)),'datver',repr(c(224,64)))
print('title',repr(c(288,128)))
print('contents',b[416:424].hex(),'media',repr(c(424,32)),'cov',b[456:472].hex(),'lss',struct.unpack('>HH',b[472:476]),'bg',b[476:478].hex(),'resv',b[478:492].hex())
print('levelinfo',b[492:748].hex())
print('resv748 nonzero',any(b[748:2048]))
o=2048;i=1
while o<2048*8:
    r=b[o:o+18]
    if r[:4]==b'\xff'*4: 
        o+=18;i+=1
        if r==b'\xff'*18 and b[o:o+18]==b'\xff'*18 and b[o+18:o+36]==b'\xff'*18: break
        continue
    dsa,bs=struct.unpack('>IH',r[:6]);nm=r[6:].split(b'\0')[0].decode('latin-1')
    print(f'  rec{i:2d} dsa={dsa:#x} bs={bs} name={nm!r}')
    o+=18;i+=1
