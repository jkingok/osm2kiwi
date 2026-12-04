import os, sys, pathlib  # noqa: E401  kiwi-tools path bootstrap: makes every src/<area>/ importable, sets KIWI_WORK
_REPO = next(p for p in pathlib.Path(__file__).resolve().parents if (p / "pyproject.toml").is_file())
sys.path[:0] = [str(d) for d in sorted((_REPO / "src").iterdir()) if d.is_dir() and str(d) not in sys.path]
os.environ.setdefault("KIWI_WORK", str(_REPO.parent))  # work folder: inputs and outputs live outside the repo
import json, gzip, glob, base64, collections
bg = {int(k): v for k, v in json.load(open('l0_bg_sizes.json')).items()}
boxes = {b['key']: b['box'] for b in json.load(open('../au_boxes_L0.json'))}
rows = {}
for f in sorted(glob.glob('l0r_*.json.gz')):
    for k, v in json.load(gzip.open(f, 'rt')).items():
        rows[int(k)] = (len(base64.b64decode(v['road'])) if v['road'] else 0, len(base64.b64decode(v.get('name', ''))) if v.get('name') else 0, len(v['regions']))
tot = []
for k, b in bg.items():
    rd, nm, nr = rows.get(k, (0, 0, 1))
    s = 36 + 4 * nr + 36 + rd + b + nm; s += -s % 32
    tot.append((s, rd, b, nm, k))
tot.sort(reverse=True); n = len(tot); S = [t[0] for t in tot][::-1]
print('L0 parcels %d total %.1f MB road %.1f bg %.1f name %.1f MB' % (n, sum(S)/1e6, sum(t[1] for t in tot)/1e6, sum(t[2] for t in tot)/1e6, sum(t[3] for t in tot)/1e6))
print('max %d p99 %d p999 %d  >110000 %d  >122976(factory max) %d  >131072 %d' % (S[-1], S[int(n*.99)], S[int(n*.999)], sum(x > 110000 for x in S), sum(x > 122976 for x in S), sum(x > 131072 for x in S)))
for t in tot[:12]: print(t[:4], [round(x, 3) for x in boxes[t[4]]])
json.dump([[t[4], t[0], t[1], t[2], t[3]] for t in tot], open('sz_l0.json', 'w'))
