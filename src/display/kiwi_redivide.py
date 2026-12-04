#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.13"
# dependencies = []
# ///
"""kiwi_redivide.py - re-divide one regular-parcel slot into a finer division type
(spec 6.3 / 6.3.1.1, 7.1.1 (3)) when its content overflows the 128 KiB frame limits.

The divided parcel management info sits "adjacent to the parent parcel management list"
inside the Parcel Management Information, so a larger division needs a relocated PMI:
  1. copy the block's PMI to the end of the file and append the new divided info
     [type: div_type<<8][rg offset ffff][n x [DSA:4][size BS:2]];
  2. point the parent record at it ([D offset SWS from the PMI top : 4][size 0]);
  3. repoint the block management record [DSA:4][size BS:2] at the new PMI.
The old PMI and old sub-parcels stay in the file unreferenced (compaction removes them).

Usage: kiwi_redivide.py ALLDATA_OUT LEVEL PARENT_ENTRY DIV_TYPE content.json.gz
  PARENT_ENTRY = absolute offset of the parent record (kiwi_levels 'parent_entry'/'entry')
  content = osm_levels.py output for the sub-boxes, keys 'divN:r,c'."""
import os, sys, pathlib  # noqa: E401  kiwi-tools path bootstrap: makes every src/<area>/ importable, sets KIWI_WORK
_REPO = next(p for p in pathlib.Path(__file__).resolve().parents if (p / "pyproject.toml").is_file())
sys.path[:0] = [str(d) for d in sorted((_REPO / "src").iterdir()) if d.is_dir() and str(d) not in sys.path]
os.environ.setdefault("KIWI_WORK", str(_REPO.parent))  # work folder: inputs and outputs live outside the repo
import sys, json, gzip, struct
from kiwi_levels import Alldata, U2, U4, dsa
import kiwi_build_levels as kb

def dsa_of(off): return ((off // 2048) << 8) | ((off % 2048) // 32)

def main(path, level, parent_entry, div_type, content, names_path=None, roads_path=None):
    """roads_path: optional osm_l0_roads.py (LEVEL=n) output keyed 'div<type>:r,c' with routable
    road frames (link IDs, node refs); sub-parcels missing from it keep the plain road frame."""
    A = Alldata(path)
    L = next(x for x in A.levels if A.ordinal[x['num']] == level)
    nlat, nlon = L['div'][div_type - 1]
    ps = [p for p in A.parcels({level}) if p.get('parent_entry', p['entry']) == parent_entry]
    if not ps: sys.exit('no parcel at that parent entry')
    p0 = ps[0]
    tmpl = A.read(p0['off'], 512)                    # header template (PID, location code, ...)
    scale = ((1 << len(L['scales'])) - 1) << (16 - len(L['scales']))
    recs = {tuple(int(v) for v in r['key'].split(':')[1].split(',')): r
            for r in json.load(gzip.open(content, 'rt'))}
    names = json.load(gzip.open(names_path, 'rt')) if names_path else {}
    roads = json.load(gzip.open(roads_path, 'rt')) if roads_path else {}
    import base64
    import os
    R = kb.load_regions(os.environ.get('KIWI_REGION_LOOKUP') or os.path.join(os.environ['KIWI_WORK'], 'build', 'routing', 'region_lookup.tsv'))
    from kiwi_levels import parcel_geometry
    pbox = next(g['box'] for g in parcel_geometry(A, [level]) if g['off'] == p0['off'])
    regs = kb.regions_for(R, level, pbox)
    f = open(path, 'r+b'); f.seek(0, 2); end = f.tell(); end += -end % 2048
    sub_records = b''
    for r in range(nlat):
        for c in range(nlon):
            rc = recs.get((r, c))
            rd = kb.road_frame(rc['roads'], scale, rp=kb.RP_CODE[level] << 10) if rc and level <= 4 else b''
            pre = roads.get('div%d:%d,%d' % (div_type, r, c))
            if pre and pre['road']: rd = base64.b64decode(pre['road'])
            nm0 = kb.name_frame(names.get('div%d:%d,%d' % (div_type, r, c), []))
            bg = kb.bg_frame(rc['bg'], kb.PARCEL_CAP[level] - len(rd) - len(nm0) - 600) if rc else b''
            nm = kb.name_frame(names.get('div%d:%d,%d' % (div_type, r, c), []))
            if not rd and not bg:
                sub_records += struct.pack('>IH', 0xffffffff, 0); continue
            h = bytearray(tmpl)
            # divided id: 01 = divided, bit13 no adjacency, type, relative lat/lon position
            h[12:14] = struct.pack('>H', 0x4000 | 0x2000 | (div_type << 8) | (r << 4) | c)
            pb = kb.parcel(bytes(h), rd, bg, nm, [(pre.get('rp', 2), n) for n in pre['regions']] if pre and pre['road'] else regs)
            f.seek(end); f.write(pb)
            sub_records += struct.pack('>IH', dsa_of(end), len(pb) // 32)
            print('  sub (%d,%d): %d B, %d roads' % (r, c, len(pb), len(rc['roads']) if rc else 0))
            end += len(pb)
    end += -end % 32
    # relocated PMI = old PMI + new divided info
    old = bytearray(A.read(p0['pmi'], p0['pmi_size']))
    info_off = len(old) + (-len(old) % 2)
    info = struct.pack('>HH', div_type << 8, 0xffff) + sub_records
    po = parent_entry - p0['pmi']
    struct.pack_into('>IH', old, po, info_off // 2, 0)
    new = bytes(old) + b'\0' * (info_off - len(old)) + info
    new += b'\0' * (-len(new) % 32)
    pmi_new = end
    f.seek(pmi_new); f.write(new); end += len(new)
    f.seek(p0['blk_entry']); f.write(struct.pack('>IH', dsa_of(pmi_new), len(new) // 32))
    f.seek(end); f.write(b'\0' * (-end % 2048)); f.close()
    print('PMI relocated %d -> %d (%d B), divided %dx%d' % (p0['pmi'], pmi_new, len(new), nlat, nlon))

if __name__ == '__main__':
    main(sys.argv[1], int(sys.argv[2]), int(sys.argv[3]), int(sys.argv[4]), sys.argv[5], *sys.argv[6:8])
