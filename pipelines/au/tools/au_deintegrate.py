#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.13"
# dependencies = []
# ///
"""au_deintegrate.py FACTORY_ALLDATA ALLDATA_FULL CONTENT_L0.json.gz L0ROADS.json.gz REGION_LOOKUP.tsv
Write one regular parcel per basic slot for de-integrated L0 parcels (content keys 'BASE#dx,dy'),
appending to ALLDATA_FULL and repointing only that slot's entry. Header = the integrated parcel's
header with, per slot: Lower-Left PID = slot LL, location code + (dy<<8) + dx, divided/integrated
identifier 0xe000 (regular, as on factory single-slot parcels). Factory evidence (2900 ALLDATA, L0):
neighbouring 2x2 parcels' location codes step 0x0002 per 2 slots in lon and 0x0200 per 2 slots in lat."""
import os, sys, pathlib  # noqa: E401  kiwi-tools path bootstrap: makes every src/<area>/ importable, sets KIWI_WORK
_REPO = next(p for p in pathlib.Path(__file__).resolve().parents if (p / "pyproject.toml").is_file())
sys.path[:0] = [str(d) for d in sorted((_REPO / "src").iterdir()) if d.is_dir() and str(d) not in sys.path]
os.environ.setdefault("KIWI_WORK", str(_REPO.parent))  # work folder: inputs and outputs live outside the repo
import sys, os, json, gzip, base64, struct
sys.path.insert(0, os.environ.get('KIWI_TOOLS', os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..', 'kiwi-tools')))
from kiwi_levels import Alldata, U2, pid_ll
import kiwi_build_levels as kb
P2 = lambda v: struct.pack('>H', v); P4 = lambda v: struct.pack('>I', v)

def pid_words(v):
    e = round(abs(v) * 3600 * 8); sec, fr = divmod(e, 8)
    return P2((0x8000 if v < 0 else 0) | (sec >> 5)) + P2(((sec & 31) << 11) | (fr << 8))

def main(factory, path, content, roads_path, lookup):
    A = Alldata(factory)      # slot entries + header template: the full file keeps the factory PMIs in place
    C = {r['key']: r for r in json.load(gzip.open(content, 'rt'))}
    R = json.load(gzip.open(roads_path, 'rt'))
    REG = kb.load_regions(lookup)
    bases = {int(k.split('#')[0]) for k in C}
    f = open(path, 'r+b'); f.seek(0, 2); end = f.tell(); end += -end % 2048; n = 0; rep = []
    for p in A.parcels({0}):
        if p['off'] not in bases or p['divided']: continue
        box = A.slot_box(p); orig = bytearray(A.read(p['off'], 512))
        ll = pid_ll(bytes(orig[2:10]))
        L = next(x for x in A.levels if A.ordinal[x['num']] == 0); dlon, dlat = A.slot_size(L)
        dx, dy = round((box[0] - ll[0]) / dlon), round((box[1] - ll[1]) / dlat)
        key = '%d#%d,%d' % (p['off'], dx, dy); r = C.get(key)
        if r is None: sys.exit('no content for ' + key)
        h = bytearray(orig)
        h[2:10] = pid_words(box[1]) + pid_words(box[0])
        assert all(abs(a - b) < 1e-6 for a, b in zip(pid_ll(bytes(h[2:10])), (box[0], box[1]))), key
        h[10:12] = P2(U2(orig, 10) + (dy << 8) + dx); h[12:14] = P2(0xe000)
        pre = R.get(key)
        rd = base64.b64decode(pre['road']) if pre and pre.get('road') else b''
        nm0 = base64.b64decode(pre['name']) if pre and pre.get('name') else b''
        regs = [(2, x) for x in pre['regions']] if pre else kb.regions_for(REG, 0, box)
        bg = kb.bg_frame(r['bg'], kb.PARCEL_CAP[0] - len(rd) - len(nm0) - 600)
        pb = kb.parcel(bytes(h), rd, bg, nm0, regs)
        f.seek(end); f.write(pb); rep.append((p['entry'], end, len(pb))); end += len(pb); n += 1
        print(key, len(pb), 'road', len(rd), 'bg', len(bg), 'name', len(nm0))
    for e, off, size in rep:
        f.seek(e); f.write(P4(((off // 2048) << 8) | ((off % 2048) // 32)) + P2(size // 32))
    f.seek(end); f.write(b'\0' * (-end % 2048)); f.close()
    print('de-integrated slots written', n, 'of', len(C))

if __name__ == '__main__':
    main(*sys.argv[1:6])
