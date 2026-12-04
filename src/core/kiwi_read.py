#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.13"
# dependencies = []
# ///
"""kiwi_read.py - independent hand-written parcel reader -> OO model.
Verification path for the writer (must stay independent of the Kaitai serializer).
Covers what we've reversed; geometry/background flagged TODO."""
import os, sys, pathlib  # noqa: E401  kiwi-tools path bootstrap: makes every src/<area>/ importable, sets KIWI_WORK
_REPO = next(p for p in pathlib.Path(__file__).resolve().parents if (p / "pyproject.toml").is_file())
sys.path[:0] = [str(d) for d in sorted((_REPO / "src").iterdir()) if d.is_dir() and str(d) not in sys.path]
os.environ.setdefault("KIWI_WORK", str(_REPO.parent))  # work folder: inputs and outputs live outside the repo
import struct
from dataclasses import dataclass, field

@dataclass
class FrameMgmt:      # Basic Data Frame Management Record (points to a sub-frame)
    kind: str; off_sws: int; size_sws: int
    @property
    def off(self): return self.off_sws*2
    @property
    def size(self): return self.size_sws*2

@dataclass
class DisplayClass:
    idx: int; offset: int; polylines: int

@dataclass
class NameRec:
    off: int; cls: int; name: str; total: int

@dataclass
class Parcel:
    data: bytes
    hdr_sws: int = 0
    frames: list = field(default_factory=list)       # FrameMgmt
    rdh: dict = field(default_factory=dict)          # road distribution header
    dclasses: list = field(default_factory=list)     # DisplayClass
    names: list = field(default_factory=list)         # NameRec

def u1(d,o): return d[o]
def u2(d,o): return struct.unpack_from('>H',d,o)[0]

def parse(data):
    p=Parcel(data=data)
    p.hdr_sws=u2(data,0); hdr=p.hdr_sws*2
    # frame-mgmt records: start where off*2 == hdr (road frame follows the dist header)
    start=None
    for o in range(8,hdr-6,2):
        if u2(data,o)==0 and u2(data,o+2)*2==hdr:
            start=o; break
    kinds=["road","background","name","addlA","addlB"]
    if start is not None:
        o=start; i=0
        while i<len(kinds):
            off=u2(data,o+2)
            if off==0xffff: break
            p.frames.append(FrameMgmt(kinds[i],off,u2(data,o+4)))
            o+=6; i+=1
    # road distribution header (at road frame)
    rf=next((f.off for f in p.frames if f.kind=="road"),hdr)
    p.rdh=dict(header_size=u2(data,rf), total_intersections=u2(data,rf+2),
               num_dc=u1(data,rf+4), count_add=u1(data,rf+5),
               route_planning_level=u2(data,rf+6)>>10)
    for i in range(p.rdh['num_dc']):
        o=rf+8+i*4; off=u2(data,o); cnt=u2(data,o+2)&0x0fff
        if off!=0xffff and cnt: p.dclasses.append(DisplayClass(i,off,cnt))
    # name frame records
    nf=next((f.off for f in p.frames if f.kind=="name"),None)
    if nf is not None:
        o=nf
        while o<len(data)-14:
            sz=u2(data,o); cls=u2(data,o+2); tot=sz*2
            if (cls&0xff)!=0x20 or tot<14 or o+tot>len(data): break
            hdrn,nl=(14,u2(data,o+12)) if (cls>>8)==0x04 else (16,u2(data,o+14))
            if tot!=hdrn+nl*2: break
            nm=data[o+hdrn:o+hdrn+nl*2]
            if not all(b in (0,9) or 32<=b<127 for b in nm): break
            p.names.append(NameRec(o,cls,nm.rstrip(b'\x00').decode('latin-1'),tot))
            o+=tot
    return p

if __name__=="__main__":
    p=parse(open("parcel280.bin","rb").read())
    print(f"Parcel: dist-header {p.hdr_sws*2}B")
    print("Sub-frames (the layout the writer must reproduce):")
    for f in p.frames: print(f"  {f.kind:10s} off=0x{f.off:05x} size={f.size:6d}B")
    print(f"Road dist header: {p.rdh}")
    print(f"Display classes w/ roads: {[(d.idx,d.polylines) for d in p.dclasses]}")
    print(f"Name records: {len(p.names)}  (e.g. {[n.name for n in p.names[:3]]})")
    # coverage check: do sub-frames tile the parcel?
    print("TODO reads for round-trip: MultiLink geometry (road), building polygons (background)")
