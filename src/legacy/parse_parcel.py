import os, sys, pathlib  # noqa: E401  kiwi-tools path bootstrap: makes every src/<area>/ importable, sets KIWI_WORK
_REPO = next(p for p in pathlib.Path(__file__).resolve().parents if (p / "pyproject.toml").is_file())
sys.path[:0] = [str(d) for d in sorted((_REPO / "src").iterdir()) if d.is_dir() and str(d) not in sys.path]
os.environ.setdefault("KIWI_WORK", str(_REPO.parent))  # work folder: inputs and outputs live outside the repo
import struct
d=open('parcel280.bin','rb').read(); N=len(d)
u1=lambda o:d[o]; u2=lambda o:struct.unpack_from('>H',d,o)[0]
hdr_sws=u2(0); hdr_bytes=hdr_sws*2
print(f"Main Map Distribution Header: size={hdr_sws} SWS = {hdr_bytes} B")
# scan the header for frame-mgmt records: 6-byte [0000][offset_sws][size_sws] tiling the parcel
print("candidate frame-mgmt records (0000 offset size), offsets x2:")
NAME_FRAME=0xc338
for o in range(8, hdr_bytes-6, 2):
    if u2(o)==0x0000:
        off,sz=u2(o+2),u2(o+4)
        if 0 < off < N//2 and off*2 < N:
            tag=""
            if abs(off*2-124)<8: tag=" ROAD?"
            if abs(off*2-NAME_FRAME)<80: tag=" NAME?"
            print(f"  @0x{o:02x}: off=0x{off:04x}(x2={off*2}) size=0x{sz:04x}(x2={sz*2}){tag}")
# parse Road Distribution Header at offset 124
r=hdr_bytes
print(f"\nRoad Distribution Header @0x{r:02x} ({r}):")
print(f"  header_size={u2(r)} SWS ({u2(r)*2}B)  total_intersections=0x{u2(r+2):04x}")
ndc=u1(r+4); nadd=u1(r+5); rp=u2(r+6)
print(f"  num_display_classes={ndc}  count_additional={nadd}  route_planning_level={rp>>10}")
print("  display classes with roads:")
for i in range(ndc):
    o=r+8+i*4; off=u2(o); cnt=u2(o+2)&0x0fff
    if off!=0xffff and cnt>0:
        print(f"    DC{i:2d}: offset=0x{off:04x} polylines={cnt}")

print("\n=== MultiLink geometry probe (DC7, the 373 local roads) ===")
road_frame=124
rdh_size=u2(road_frame)*2           # 84
road_list=road_frame+rdh_size       # 208
dc7_off=0x0249
for base_name,base in [("road_list+off",road_list+dc7_off),("road_frame+off",road_frame+dc7_off)]:
    print(f"\n-- base {base_name} = 0x{base:04x} --")
    o=base
    dsf=u2(o); o+=2                  # display scale flag
    mm=struct.unpack_from('>I',d,o)[0]
    msize=(mm>>16)&0xfff; mhdr=mm&0xff; st=(mm>>15)&1
    print(f"  display_scale_flag=0x{dsf:04x}")
    print(f"  MultiLink mgmt=0x{mm:08x} -> size={msize}SWS({msize*2}B) hdrsize={mhdr}SWS({mhdr*2}B) street={st}")
    ni=u2(o+4); nodes=ni&0x7ff
    print(f"  node_info=0x{ni:04x} -> nodes={nodes}")
    print(f"  raw 48B: {d[o:o+48].hex(' ')}")
