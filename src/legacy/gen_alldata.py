#!/usr/bin/env python3
"""Display-pipeline write test: reshape a few DC7 links in parcel 280 into a bold
8-point star through the parcel centre (same byte sizes -> no reflow -> file stays
valid), then splice the parcel back into a copy of ALLDATA2_edit as lakelands/ALLDATA.KWI.
Format Explorer should render the star over the Lakelands network = proof our write
path produces renderable road geometry."""
import os, sys, pathlib  # noqa: E401  kiwi-tools path bootstrap: makes every src/<area>/ importable, sets KIWI_WORK
_REPO = next(p for p in pathlib.Path(__file__).resolve().parents if (p / "pyproject.toml").is_file())
sys.path[:0] = [str(d) for d in sorted((_REPO / "src").iterdir()) if d.is_dir() and str(d) not in sys.path]
os.environ.setdefault("KIWI_WORK", str(_REPO.parent))  # work folder: inputs and outputs live outside the repo
import struct, shutil, os
import kiwi_parcel as K

PARCEL_OFF=0x02706860; PARCEL_SZ=56672
SRC="ALLDATA2_edit.KWI"; OUT="lakelands/ALLDATA.KWI"

def set_shape_coords(ml, pts):
    mm=struct.unpack_from('>I',ml,0)[0]; hdr=(mm&0xff)*2; shp=struct.unpack_from('>H',ml,6)[0]*2
    b=bytearray(ml); i=hdr; end=hdr+shp; k=0
    while i+6<=end and k<len(pts):
        flag=struct.unpack_from('>H',b,i)[0]
        struct.pack_into('>H',b,i+2,pts[k][0]); struct.pack_into('>H',b,i+4,pts[k][1])
        i+=6+2*(flag&0xff); k+=1
    return bytes(b)

# load parcel, find 4 two-node DC7 links, reshape into an 8-point star
d=open("parcel280.bin","rb").read()
m=K.parse(d)
dc7=next(dc for dc in m['road']['dcs'] if dc['idx']==7)
star=[[(200,2048),(3896,2048)],   # horizontal
      [(2048,200),(2048,3896)],   # vertical
      [(200,200),(3896,3896)],    # diagonal
      [(3896,200),(200,3896)]]    # anti-diagonal
picked=0
for idx,ml in enumerate(dc7['mlinks']):
    mm=struct.unpack_from('>I',ml,0)[0]; nodes=struct.unpack_from('>H',ml,4)[0]&0x7ff
    if nodes==2 and picked<4:
        dc7['mlinks'][idx]=set_shape_coords(ml, star[picked]); picked+=1
print(f"reshaped {picked} two-node DC7 links into an 8-point star")
out=K.serialize(m)
assert len(out)==PARCEL_SZ, f"size changed {len(out)} != {PARCEL_SZ}"
print(f"re-serialized parcel {len(out)} B (unchanged) -> safe splice, no reflow")

# splice into a copy of the full file
os.makedirs("lakelands",exist_ok=True)
shutil.copyfile(SRC,OUT)
with open(OUT,"r+b") as f:
    f.seek(PARCEL_OFF); f.write(out)
print(f"wrote {OUT} ({os.path.getsize(OUT):,} B)")

# verify: re-read spliced parcel, re-decode star link
with open(OUT,"rb") as f:
    f.seek(PARCEL_OFF); chk=f.read(PARCEL_SZ)
m2=K.parse(chk); dc7b=next(dc for dc in m2['road']['dcs'] if dc['idx']==7)
sh=K.decode_shape(dc7b['mlinks'][[i for i,ml in enumerate(dc7b['mlinks']) if (struct.unpack_from('>H',ml,4)[0]&0x7ff)==2][0]][struct.unpack_from('>H',dc7b['mlinks'][0],0)[0]&0 or 0:])
print("verify re-read OK:", chk==out, "| DCs:", len(m2['road']['dcs']), "names:", len(m2['name']['records']))
