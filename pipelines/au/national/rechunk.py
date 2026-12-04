import os, sys, pathlib  # noqa: E401  kiwi-tools path bootstrap: makes every src/<area>/ importable, sets KIWI_WORK
_REPO = next(p for p in pathlib.Path(__file__).resolve().parents if (p / "pyproject.toml").is_file())
sys.path[:0] = [str(d) for d in sorted((_REPO / "src").iterdir()) if d.is_dir() and str(d) not in sys.path]
os.environ.setdefault("KIWI_WORK", str(_REPO.parent))  # work folder: inputs and outputs live outside the repo
# split each band's lv0/names/l0r into chunks of <=1500 parcels -> pack2/c###_{lv0,names,l0r}.json.gz
import json, gzip, os
os.makedirs('pack2', exist_ok=True); n = 0
for w in [112,116,120,124,128,132,136,140,144,148,150,152]:
    lv = json.load(gzip.open('pack/lv0_%d.json.gz' % w, 'rt'))
    nm = json.load(gzip.open('pack/names_L0_%d.json.gz' % w, 'rt'))
    rd = json.load(gzip.open('pack/l0r_%d.json.gz' % w, 'rt'))
    for i in range(0, len(lv), 1500):
        part = lv[i:i + 1500]; ks = {str(r['key']) for r in part}
        json.dump(part, gzip.open('pack2/c%03d_lv0.json.gz' % n, 'wt'), separators=(',', ':'))
        json.dump({k: v for k, v in nm.items() if k in ks}, gzip.open('pack2/c%03d_names.json.gz' % n, 'wt'), separators=(',', ':'))
        json.dump({k: v for k, v in rd.items() if k in ks}, gzip.open('pack2/c%03d_l0r.json.gz' % n, 'wt'), separators=(',', ':'))
        n += 1
    del lv, nm, rd; print(w, n, flush=True)
