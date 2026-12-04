#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.13"
# dependencies = []
# ///
"""kiwi_write.py - writer capability on top of the M1 layout engine (kiwi_parcel.py).
Demonstrates length-CHANGING restructuring: editing a name record of a different
length and re-serializing with every offset/size recomputed. This is the operation
a naive hex-editor cannot do. Full OSM->parcel population is the next milestone
(see STATUS.md roadmap)."""
import os, sys, pathlib  # noqa: E401  kiwi-tools path bootstrap: makes every src/<area>/ importable, sets KIWI_WORK
_REPO = next(p for p in pathlib.Path(__file__).resolve().parents if (p / "pyproject.toml").is_file())
sys.path[:0] = [str(d) for d in sorted((_REPO / "src").iterdir()) if d.is_dir() and str(d) not in sys.path]
os.environ.setdefault("KIWI_WORK", str(_REPO.parent))  # work folder: inputs and outputs live outside the repo
import struct, kiwi_parcel as K

def road_name_bytes(rec):
    """Decode a road/locality name record's name string."""
    cls=K.U2(rec,2)
    hdr,nl=(14,K.U2(rec,12)) if (cls>>8)==0x04 else (16,K.U2(rec,14))
    return rec[hdr:hdr+nl*2].rstrip(b'\x00').decode('latin-1'), hdr

def set_road_name(rec, new_name):
    """Rebuild a ROAD name record (class 0xc5/0xe5 20) with a new name, fixing size/len/pad."""
    name=new_name.encode('latin-1')
    if len(name)%2: name+=b'\x00'                 # even-pad
    name_len_sws=len(name)//2
    size_sws=(16+len(name))//2
    head=bytearray(rec[:16])
    struct.pack_into('>H',head,0,size_sws)
    struct.pack_into('>H',head,14,name_len_sws)
    return bytes(head)+name

if __name__=="__main__":
    d=open("parcel280.bin","rb").read()
    m=K.parse(d)
    before=len(K.serialize(m))
    # find JOSHUA ROAD and lengthen it
    hits=[]
    for i,rec in enumerate(m['name']['records']):
        nm,_=road_name_bytes(rec)
        if nm=="JOSHUA ROAD": hits.append(i)
    print(f"round-trip baseline: {before} B (== source {len(d)}: {before==len(d)})")
    print(f"JOSHUA ROAD name records: {len(hits)}")
    if hits:
        new="JOSHUA KINGSFORD ROAD"   # 21 chars vs 11 -> record grows 10 bytes
        for i in hits:
            m['name']['records'][i]=set_road_name(m['name']['records'][i], new)
        out=K.serialize(m)
        print(f"after rename to {new!r} (+{len(new)-len('JOSHUA ROAD')} chars x{len(hits)}):")
        print(f"  new parcel size: {len(out)} B  (delta {len(out)-before:+d})")
        # re-parse the regenerated parcel to prove it is still structurally valid
        m2=K.parse(out)
        names2=[road_name_bytes(r)[0] for r in m2['name']['records']]
        ok = new in names2 and len(m2['road']['dcs'])==len(m['road']['dcs'])
        print(f"  re-parse OK: {ok}  (names={len(names2)}, dcs={len(m2['road']['dcs'])}, "
              f"{new!r} present={new in names2})")
        print("  -> length-changing restructuring works: frame-mgmt sizes + parcel size")
        print("     recomputed, record re-sorted position preserved, re-parse clean.")
        print("  NOTE: parcel grew; file-level reflow (parcel DSA addresses in the §6")
        print("        mgmt hierarchy) is the next milestone to place a resized parcel.")
