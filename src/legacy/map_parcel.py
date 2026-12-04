import os, sys, pathlib  # noqa: E401  kiwi-tools path bootstrap: makes every src/<area>/ importable, sets KIWI_WORK
_REPO = next(p for p in pathlib.Path(__file__).resolve().parents if (p / "pyproject.toml").is_file())
sys.path[:0] = [str(d) for d in sorted((_REPO / "src").iterdir()) if d.is_dir() and str(d) not in sys.path]
os.environ.setdefault("KIWI_WORK", str(_REPO.parent))  # work folder: inputs and outputs live outside the repo
import struct
data = open('parcel280.bin','rb').read(); N=len(data)
def u2(o): return struct.unpack_from('>H', data, o)[0]
def name_rec(o):
    if o+14 > N: return None
    size_sws, cls = u2(o), u2(o+2)
    if (cls & 0xff) != 0x20: return None            # name classes end in 0x20
    total = size_sws*2
    if total < 14 or o+total > N: return None
    if (cls>>8) == 0x04: hdr, nlen = 14, u2(o+12)   # locality
    else:                hdr, nlen = 16, u2(o+14)   # road
    if total != hdr + nlen*2: return None
    nm = data[o+hdr:o+hdr+nlen*2]
    if not all(b in (0,9) or 32<=b<127 for b in nm): return None
    return (total, cls, nm.rstrip(b'\x00').decode('latin-1'))

runs=[]; o=0
while o < N-14:
    r=name_rec(o)
    if not r: o+=2; continue
    start=o; cnt=0
    while True:
        r=name_rec(o)
        if not r: break
        cnt+=1; o+=r[0]
    runs.append((start,o,cnt))
print(f"parcel {N} bytes; {len(runs)} name run(s) totalling {sum(e-s for s,e,_ in runs)} name bytes")
for s,e,c in runs:
    first=name_rec(s)[2]
    print(f"  run @0x{s:05x}..0x{e:05x}  {c:3d} recs  {e-s:5d} B   first={first!r}")
# where is JOSHUA?
jo = data.find(b'JOSHUA ROAD')
print(f"JOSHUA ROAD at parcel-offset 0x{jo:05x} -> in run:",
      [f'0x{s:05x}' for s,e,c in runs if s<=jo<e])
# gaps (non-name regions)
print("--- regions ---")
prev=0
for s,e,c in runs:
    if s>prev: print(f"  NON-NAME 0x{prev:05x}..0x{s:05x} ({s-prev} B)")
    print(f"  NAMES    0x{s:05x}..0x{e:05x}")
    prev=e
if prev<N: print(f"  TRAIL    0x{prev:05x}..0x{N:05x} ({N-prev} B)")
print("--- last 32B of parcel (padding check) ---", data[-32:].hex(' '))
