#!/usr/bin/env python3
"""kiwi_background.py - encode OSM polygons into a KIWI Background Data Frame (§7.3).
Clean-room: builds buildings/water/landuse from OSM only. Graphics record =
header(size SWS) | scale_flags+ncoords | typecode | flags(n) | startX | startY | ncoords*(int8 dx,int8 dy)*2^n."""
import os, sys, pathlib  # noqa: E401  kiwi-tools path bootstrap: makes every src/<area>/ importable, sets KIWI_WORK
_REPO = next(p for p in pathlib.Path(__file__).resolve().parents if (p / "pyproject.toml").is_file())
sys.path[:0] = [str(d) for d in sorted((_REPO / "src").iterdir()) if d.is_dir() and str(d) not in sys.path]
os.environ.setdefault("KIWI_WORK", str(_REPO.parent))  # work folder: inputs and outputs live outside the repo
import struct
def _enc_record(pts, typecode):
    pts=[p for i,p in enumerate(pts) if i==0 or p!=pts[i-1]]
    if len(pts)<2: return None
    # choose smallest n so all deltas fit signed byte
    for n in range(7):
        s=1<<n; ok=True; deltas=[]; px,py=pts[0]
        for x,y in pts[1:]:
            dx=round((x-px)/s); dy=round((y-py)/s)
            if not(-128<=dx<=127 and -128<=dy<=127): ok=False; break
            deltas.append((dx,dy)); px+=dx*s; py+=dy*s
        if ok: break
    nc=len(deltas)
    body=struct.pack(">HH",pts[0][0]&0x1fff,pts[0][1]&0x1fff)
    for dx,dy in deltas: body+=struct.pack(">bb",dx,dy)
    scale=(0b11111<<11)|nc          # all 5 display-scale flags + ncoords
    flags=n                          # name=0 aux=0 penup=0, mult const=n
    rest=struct.pack(">HHH",scale,typecode,flags)+body
    size_sws=(2+len(rest))//2
    return struct.pack(">H",size_sws&0xfff)+rest

def build_background(elements):
    """elements: list of (slot, typecode, shape_class, [polygon,...]) ; polygon=[(x,y),...]"""
    NSLOT=32
    elem_units={}   # slot -> bytes
    for slot,typecode,shape,polys in elements:
        recs=[_enc_record(p,typecode) for p in polys]; recs=[r for r in recs if r]
        if not recs: continue
        # one background type per element unit (type unit header: offset SWS, shape<<12|count)
        graphics=b"".join(recs)
        tuhdr=struct.pack(">HH", 3, (shape<<12)|(len(recs)&0xfff))  # unit offset = 3 SWS (after 2B numtypes + 4B this header)
        unit=struct.pack(">H",1)+tuhdr+graphics   # num_background_types=1
        if len(unit)%2: unit+=b"\x00"
        elem_units[slot]=unit
    # distribution header: size SWS + 32 element mgmt records (offset SWS, size SWS)
    hdr_sws=1+NSLOT*2; hdr_bytes=hdr_sws*2
    body=bytearray(); mgmt=bytearray()
    off_cursor=hdr_bytes
    emap={}
    for slot in range(NSLOT):
        if slot in elem_units:
            u=elem_units[slot]; emap[slot]=(off_cursor,len(u)); body+=u; off_cursor+=len(u)
    out=bytearray(); out+=struct.pack(">H",hdr_sws)
    for slot in range(NSLOT):
        if slot in emap:
            o,sz=emap[slot]; out+=struct.pack(">HH",o//2,sz//2)
        else:
            out+=struct.pack(">HH",0xffff,0)
    out+=body
    if len(out)%2: out+=b"\x00"
    return bytes(out)
