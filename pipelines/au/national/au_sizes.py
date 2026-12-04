#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.13"
# dependencies = []
# ///
"""au_sizes.py CONTENT.json.gz [--names N.json.gz] [--l0roads R.json.gz] [--regions region_lookup.tsv]
Exact KIWI parcel byte sizes (header + road/bg/name frames, 32-byte padded) with the same encoders
kiwi_build_levels uses, without any factory bytes (header fields 1-12 are a fixed 36 bytes)."""
import os, sys, pathlib  # noqa: E401  kiwi-tools path bootstrap: makes every src/<area>/ importable, sets KIWI_WORK
_REPO = next(p for p in pathlib.Path(__file__).resolve().parents if (p / "pyproject.toml").is_file())
sys.path[:0] = [str(d) for d in sorted((_REPO / "src").iterdir()) if d.is_dir() and str(d) not in sys.path]
os.environ.setdefault("KIWI_WORK", str(_REPO.parent))  # work folder: inputs and outputs live outside the repo
import sys, json, gzip, argparse, base64, collections
import kiwi_build_levels as K
ap = argparse.ArgumentParser(); ap.add_argument('content'); ap.add_argument('--names', action='append', default=[])
ap.add_argument('--l0roads'); ap.add_argument('--regions'); ap.add_argument('--boxes'); ap.add_argument('--out')
a = ap.parse_args()
names = {}
for n in a.names: names.update(json.load(gzip.open(n, 'rt')))
l0 = json.load(gzip.open(a.l0roads, 'rt')) if a.l0roads else {}
R = K.load_regions(a.regions) if a.regions else []
box = {}
if a.boxes:
    op = gzip.open if a.boxes.endswith('.gz') else open
    box = {b['key']: b['box'] for b in json.load(op(a.boxes, 'rt'))}
C = json.load(gzip.open(a.content, 'rt'))
rows = []; ov = collections.Counter()
for r in C:
    lv = r['level']; k = str(r['key'])
    regs = K.regions_for(R, lv, box[r['key']]) if (R and r['key'] in box) else [(2, 0)]
    if lv == 0 and l0:
        pre = l0.get(k); rd = base64.b64decode(pre['road']) if pre else b''
        if pre: regs = [(2, n) for n in pre['regions']]
    else:
        rd = K.road_frame(r['roads'], 0xc000, rp=K.RP_CODE[lv] << 10) if lv <= 4 else b''
    try: bg = K.bg_frame(r['bg'])
    except OverflowError: bg = b'\0' * 131072; ov['bg overflow'] += 1
    try: nm = K.name_frame(names.get(k, []))
    except OverflowError: nm = b'\0' * 131072; ov['name overflow'] += 1
    fm = 36 + 4 * len(regs); size = fm + 36 + len(rd) + len(bg) + len(nm); size += -size % 32
    rows.append((lv, r['key'], size, len(rd), len(bg), len(nm), box.get(r['key'])))
by = collections.defaultdict(list)
for row in rows: by[row[0]].append(row)
for lv in sorted(by):
    s = sorted(x[2] for x in by[lv]); n = len(s)
    print('L%d parcels %d total %.1f MB max %d p99 %d  >111KB %d  >128KB %d  max frame road %d bg %d name %d' % (
        lv, n, sum(s) / 1e6, s[-1], s[int(n * .99)], sum(x > 113664 for x in s), sum(x > 131072 for x in s),
        max(x[3] for x in by[lv]), max(x[4] for x in by[lv]), max(x[5] for x in by[lv])))
if ov: print(dict(ov))
if a.out: json.dump(rows, open(a.out, 'w'))
