"""pack11/cNNN_lv0.json.gz = only the pack3 lv0 records whose L0 frames l0_admin_state.py changed,
so re-appending them leaves every other parcel (sea fill, WA) exactly as on Disc 4."""
import os, sys, pathlib  # noqa: E401  kiwi-tools path bootstrap: makes every src/<area>/ importable, sets KIWI_WORK
_REPO = next(p for p in pathlib.Path(__file__).resolve().parents if (p / "pyproject.toml").is_file())
sys.path[:0] = [str(d) for d in sorted((_REPO / "src").iterdir()) if d.is_dir() and str(d) not in sys.path]
os.environ.setdefault("KIWI_WORK", str(_REPO.parent))  # work folder: inputs and outputs live outside the repo
import json, gzip, glob, os
tot = 0
for f in sorted(glob.glob('pack11/c*_l0r.json.gz')):
    c = os.path.basename(f)[:4]
    a = json.load(gzip.open('pack3/%s_l0r.json.gz' % c, 'rt')); b = json.load(gzip.open(f, 'rt'))
    ch = {k for k in b if a[k] != b[k]}
    if not ch: os.remove(f); continue
    lv = [r for r in json.load(gzip.open('pack3/%s_lv0.json.gz' % c, 'rt')) if str(r['key']) in ch]
    with gzip.open('pack11/%s_lv0.json.gz' % c, 'wt') as o: json.dump(lv, o)
    tot += len(lv); print(c, len(ch), len(lv))
print('total parcels', tot)
