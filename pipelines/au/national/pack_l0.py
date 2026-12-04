import os, sys, pathlib  # noqa: E401  kiwi-tools path bootstrap: makes every src/<area>/ importable, sets KIWI_WORK
_REPO = next(p for p in pathlib.Path(__file__).resolve().parents if (p / "pyproject.toml").is_file())
sys.path[:0] = [str(d) for d in sorted((_REPO / "src").iterdir()) if d.is_dir() and str(d) not in sys.path]
os.environ.setdefault("KIWI_WORK", str(_REPO.parent))  # work folder: inputs and outputs live outside the repo
# group per-region L0 content + names into the 12 lon bands used for L0 roads
import json, gzip, glob, os
bands = [112,116,120,124,128,132,136,140,144,148,150,152,155]
def band(b):
    cx = (b[0] + b[2]) / 2
    for i in range(12):
        if bands[i] <= cx < bands[i+1]: return bands[i]
    return 152 if cx >= 152 else 112
names = json.load(gzip.open('names_L0.json.gz', 'rt'))
boxes = {b['key']: b['box'] for b in json.load(open('../au_boxes_L0.json'))}
os.makedirs('pack', exist_ok=True)
files = sorted(glob.glob('../l0reg/r*/lv0.json.gz'))
for w in bands[:-1]:
    rs = []
    for f in files:
        rb = json.load(open(os.path.dirname(f) + '/boxes.json'))
        if not any(band(b['box']) == w for b in rb): continue
        rs += [r for r in json.load(gzip.open(f, 'rt')) if band(boxes[r['key']]) == w]
    json.dump(rs, gzip.open('pack/lv0_%d.json.gz' % w, 'wt'), separators=(',', ':'))
    ks = {str(r['key']) for r in rs}; del rs
    json.dump({k: v for k, v in names.items() if k in ks}, gzip.open('pack/names_L0_%d.json.gz' % w, 'wt'), separators=(',', ':'))
    print(w, len(ks), flush=True)
