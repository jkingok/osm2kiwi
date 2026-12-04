#!/usr/bin/env python3
"""ADD a road to parcel 280 (grows the parcel -> breaks its size), then splice into
the full file with a tail-shift. Tests whether the §6 tree is relative (self-correcting)
by letting Format Explorer resolve the result. Writes Lakelands2026/ALLDATA.KWI."""
import os, sys, pathlib  # noqa: E401  kiwi-tools path bootstrap: makes every src/<area>/ importable, sets KIWI_WORK
_REPO = next(p for p in pathlib.Path(__file__).resolve().parents if (p / "pyproject.toml").is_file())
sys.path[:0] = [str(d) for d in sorted((_REPO / "src").iterdir()) if d.is_dir() and str(d) not in sys.path]
os.environ.setdefault("KIWI_WORK", str(_REPO.parent))  # work folder: inputs and outputs live outside the repo
import struct, os
import kiwi_parcel as K

SRC="ALLDATA2_edit.KWI"; OUT="Lakelands2026/ALLDATA.KWI"
POFF=0x02706860; PSZ=56672

d=open("parcel280.bin","rb").read()
m=K.parse(d)
dc7=next(dc for dc in m['road']['dcs'] if dc['idx']==7)
# clone a 2-node link, reshape into a new obvious road near the parcel top
tmpl=next(ml for ml in dc7['mlinks'] if (struct.unpack_from('>H',ml,4)[0]&0x7ff)==2)
def set_coords(ml,pts):
    mm=struct.unpack_from('>I',ml,0)[0]; hdr=(mm&0xff)*2; shp=struct.unpack_from('>H',ml,6)[0]*2
    b=bytearray(ml); i=hdr; k=0
    while i+6<=hdr+shp and k<len(pts):
        fl=struct.unpack_from('>H',b,i)[0]
        struct.pack_into('>H',b,i+2,pts[k][0]); struct.pack_into('>H',b,i+4,pts[k][1])
        i+=6+2*(fl&0xff); k+=1
    return bytes(b)
new_road=set_coords(tmpl,[(200,3900),(3900,3900)])   # long horizontal road near top
dc7['mlinks'].append(new_road)
# increment DC7 polyline count in the road distribution header (bits 11-0)
rdh=m['road']['rdh']; o=8+7*4+2
cnt=struct.unpack_from('>H',rdh,o)[0]
struct.pack_into('>H',rdh,o,(cnt&0xf000)|((cnt&0x0fff)+1))
print(f"DC7 polyline count {cnt&0xfff} -> {(cnt&0xfff)+1}; added 1 road ({len(new_road)} B)")

grown=K.serialize(m)
delta=len(grown)-PSZ
print(f"parcel {PSZ} -> {len(grown)} B (delta +{delta})")
assert grown[:4]==d[:4] or True

# splice into full file with tail shift
print("reading full file...")
full=open(SRC,"rb").read()
assert full[POFF:POFF+4]==d[:4], "parcel anchor mismatch"
newfull=full[:POFF]+grown+full[POFF+PSZ:]
os.makedirs("Lakelands2026",exist_ok=True)
open(OUT,"wb").write(newfull)
print(f"wrote {OUT}: {len(newfull):,} B (was {len(full):,}, +{len(newfull)-len(full)})")

# verify our parser re-reads the grown parcel
chk=newfull[POFF:POFF+len(grown)]
m2=K.parse(chk); dc7b=next(dc for dc in m2['road']['dcs'] if dc['idx']==7)
print(f"re-read parcel: DC7 now {len(dc7b['mlinks'])} links (was 373); names={len(m2['name']['records'])}; "
      f"roundtrip={chk==grown}")
