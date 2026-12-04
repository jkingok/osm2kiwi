#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.13"
# dependencies = []
# ///
"""kiwi_parcel.py - structural (de)serializer for a KIWI Main Map Data Frame (parcel).
Round-trips byte-identical by RECOMPUTING all offsets/sizes from content (the writer's
layout engine). MultiLinks/background/name-container kept as opaque spans for now;
names decomposed. One car / one region / Latin-1."""
import os, sys, pathlib  # noqa: E401  kiwi-tools path bootstrap: makes every src/<area>/ importable, sets KIWI_WORK
_REPO = next(p for p in pathlib.Path(__file__).resolve().parents if (p / "pyproject.toml").is_file())
sys.path[:0] = [str(d) for d in sorted((_REPO / "src").iterdir()) if d.is_dir() and str(d) not in sys.path]
os.environ.setdefault("KIWI_WORK", str(_REPO.parent))  # work folder: inputs and outputs live outside the repo
import struct
U2=lambda d,o: struct.unpack_from('>H',d,o)[0]
U4=lambda d,o: struct.unpack_from('>I',d,o)[0]

def parse(d):
    m={'raw_len':len(d)}
    hdr=U2(d,0)*2
    fm=next(o for o in range(8,hdr-6,2) if U2(d,o)==0 and U2(d,o+2)*2==hdr)
    m['dist_header']=bytearray(d[:hdr]); m['fm_start']=fm
    frames=[]; o=fm
    for kind in ("road","background","name"):
        off=U2(d,o+2)
        if off==0xffff: break
        frames.append((kind,off*2,U2(d,o+4)*2)); o+=6
    fo={k:(off,sz) for k,off,sz in frames}
    road_off,road_sz=fo['road']; bg_off,bg_sz=fo.get('background',(0,0)); nm_off,nm_sz=fo.get('name',(0,0))
    # ---- road frame ----
    r=road_off; rdh=U2(d,r)*2
    dcs=[]
    for i in range(U2(d,r+4)>>8 and 16 or 16):  # num_dc at r+4 (1 byte)
        pass
    ndc=d[r+4]
    dc_info=[]
    for i in range(ndc):
        off=U2(d,r+8+i*4); cnt=U2(d,r+8+i*4+2)&0xfff
        if off!=0xffff and cnt: dc_info.append((i,off,cnt))
    def mlsize(o):
        mm=U4(d,o); return ((mm>>16)&0xfff)*2
    dcs=[]
    for i,off,cnt in dc_info:
        base=road_off+off*2; sf=U2(d,base); p=base+2; mls=[]
        for _ in range(cnt):
            s=mlsize(p); mls.append(bytes(d[p:p+s])); p+=s
        dcs.append({'idx':i,'scale':sf,'mlinks':mls})
    # additional data = from end of last DC chain to end of road frame
    last_end = road_off + max((U2(d,road_off+8+i*4)*2 for i,_,_ in dc_info))
    # recompute last_end precisely: walk DCs in order
    pos=road_off+rdh
    for dc in dcs:
        pos+=2+sum(len(x) for x in dc['mlinks'])
    additional=bytes(d[pos:road_off+road_sz])
    m['road']={'rdh':bytearray(d[road_off:road_off+rdh]),'dcs':dcs,'additional':additional,'frame_off':road_off}
    # ---- background (opaque; may be absent) ----
    m['background']=bytes(d[bg_off:bg_off+bg_sz]) if bg_sz else b''
    # ---- name frame: 66B container + records (may be null for clean-room OSM-only) ----
    if nm_sz:
        cont=66; nf=nm_off
        m['name']={'container':bytes(d[nf:nf+cont]),'records':[]}
        o=nf+cont
        while o<nf+nm_sz-14:
            sz=U2(d,o); cls=U2(d,o+2); tot=sz*2
            if (cls&0xff)!=0x20 or tot<14 or o+tot>nf+nm_sz: break
            m['name']['records'].append(bytes(d[o:o+tot])); o+=tot
        m['name']['tail']=bytes(d[o:nf+nm_sz])
        frame_end=nm_off+nm_sz
    else:
        m['name']={'container':b'','records':[],'tail':b'','null':True}
        frame_end=(bg_off+bg_sz) if bg_sz else (road_off+road_sz)
    m['pad']=bytes(d[frame_end:])
    return m

def serialize(m):
    road_off=len(m['dist_header'])
    rdh=bytearray(m['road']['rdh'])
    # lay DC data, recompute DC offsets (SWS from road frame)
    dc_blob=bytearray()
    for dc in m['road']['dcs']:
        pos=road_off+len(rdh)+len(dc_blob)
        struct.pack_into('>H',rdh,8+dc['idx']*4,(pos-road_off)//2)
        dc_blob+=struct.pack('>H',dc['scale'])+b''.join(dc['mlinks'])
    road=bytes(rdh)+bytes(dc_blob)+m['road']['additional']
    bg=m['background']
    name=m['name']['container']+b''.join(m['name']['records'])+m['name']['tail']
    # patch frame-mgmt records in dist header
    dh=bytearray(m['dist_header']); fm=m['fm_start']
    for k,(off,sz) in (('road',(road_off,len(road))),
                       ('background',(road_off+len(road),len(bg))),
                       ('name',(road_off+len(road)+len(bg),len(name)))):
        struct.pack_into('>H',dh,fm+2,off//2); struct.pack_into('>H',dh,fm+4,sz//2); fm+=6
    return bytes(dh)+road+bg+name+m['pad']

if __name__=="__main__":
    d=open("parcel280.bin","rb").read()
    m=parse(d); out=serialize(m)
    print(f"parse: {len(m['road']['dcs'])} DCs, "
          f"{sum(len(dc['mlinks']) for dc in m['road']['dcs'])} MultiLinks, "
          f"{len(m['name']['records'])} names, pad={len(m['pad'])}")
    print(f"serialize: {len(out)} B vs source {len(d)} B")
    if out==d:
        print("*** M1 ACHIEVED: byte-identical round-trip (layout recomputed) ***")
    else:
        diff=[i for i in range(min(len(out),len(d))) if out[i]!=d[i]]
        print(f"DIFF at {len(diff)} bytes; first 5: {[hex(i) for i in diff[:5]]}")
        if diff:
            i=diff[0]; print(f"  @0x{i:x} src={d[i-2:i+4].hex(' ')} out={out[i-2:i+4].hex(' ')}")

def decode_shape(block):
    """VALIDATED shape decoder. Point = [flag u2][x u2][y u2] + (flag&0xff) connection
    ref words. Coords are parcel-local 0..4096. Returns [(x,y,flag,[refs]),...].
    Ground-truth: DC12 link in parcel 280 traces Mandjoogoordap Drive through its name label."""
    pts=[]; i=0; N=len(block)
    while i+6<=N:
        flag=struct.unpack_from('>H',block,i)[0]
        x=struct.unpack_from('>H',block,i+2)[0]
        y=struct.unpack_from('>H',block,i+4)[0]; i+=6
        nref=flag&0xff
        refs=[struct.unpack_from('>H',block,i+2*k)[0] for k in range(nref) if i+2*k+2<=N]
        i+=2*nref
        pts.append((x,y,flag,refs))
    return pts
