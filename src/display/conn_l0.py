#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.13"
# dependencies = ["shapely==2.2.0"]
# ///
import os, sys, pathlib  # noqa: E401  kiwi-tools path bootstrap: makes every src/<area>/ importable, sets KIWI_WORK
_REPO = next(p for p in pathlib.Path(__file__).resolve().parents if (p / "pyproject.toml").is_file())
sys.path[:0] = [str(d) for d in sorted((_REPO / "src").iterdir()) if d.is_dir() and str(d) not in sys.path]
os.environ.setdefault("KIWI_WORK", str(_REPO.parent))  # work folder: inputs and outputs live outside the repo
import sys, json, gzip, base64, collections
from verify_l0_roads import decode
D = json.load(gzip.open(sys.argv[1], 'rt'))
dec = {k: decode(base64.b64decode(v['road']))[1] for k, v in D.items()}
par = {}
def f(x):
    while par.setdefault(x, x) != x: par[x] = par[par[x]]; x = par[x]
    return x
def u(a, b): par[f(a)] = f(b)
cnt = 0
for k, mls in dec.items():
    for s, L in mls.items():
        for m, ml in enumerate(L):
            if not ml['attr'] & 0x80: continue
            for i, n in enumerate(ml['nodes']):
                me = (k, s, m, i); f(me)
                if i: u(me, (k, s, m, i - 1))
                if n['ref'] != (15, 4095, 511) and not n['bnd']: u(me, (k,) + n['ref'])
                if n['bnd']:
                    # partner in some other parcel: find by ref in any parcel that points back
                    for k2 in D:
                        if k2 != k:
                            try: t = dec[k2][n['ref'][0]][n['ref'][1]]['nodes'][n['ref'][2]]
                            except (KeyError, IndexError): continue
                            if t['bnd'] and t['ref'] == (s, m, i): u(me, (k2,) + n['ref']); break
comp = collections.Counter(f(x) for x in list(par))
sizes = sorted(comp.values(), reverse=True)
print('navigable nodes', sum(sizes), 'components', len(sizes), 'largest', sizes[:5], 'share %.3f' % (sizes[0] / sum(sizes)))
