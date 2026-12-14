#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.13"
# dependencies = ["shapely==2.2.0"]
# ///
"""l0_check.py SHARD_DIR... [--json OUT.json] - level-0 parcels of street shards (lv0.json.gz + l0r.json.gz) measured
against the factory per-parcel maxima (detail_limits.py "factory"): parcel size, background / name / road frame
sizes, and road objects (MultiLinks, nodes, shape points). Prints the parcels over a limit, with whether the parcel is
integrated (several basic slots: it can be split into regular parcels, see l0_split_dense.py)."""
import os, sys, pathlib  # noqa: E401  kiwi-tools path bootstrap: makes every src/<area>/ importable, sets KIWI_WORK
_REPO = next(p for p in pathlib.Path(__file__).resolve().parents if (p / "pyproject.toml").is_file())
sys.path[:0] = [str(d) for d in sorted((_REPO / "src").iterdir()) if d.is_dir() and str(d) not in sys.path]
os.environ.setdefault("KIWI_WORK", str(_REPO.parent))  # work folder: inputs and outputs live outside the repo
import json, gzip, base64, struct
import kiwi_build_levels as K
from detail_limits import FACTORY_FMAX, FACTORY_OMAX, FMAX_FIELDS, OMAX_FIELDS

# Always the factory maxima, whatever limits the pre-burn gate uses: this list decides which merged tiles the street
# step splits (l0_deint_boxes.py), so it shapes the disc, and published discs must rebuild the same.
FMAX0 = dict(zip(FMAX_FIELDS, FACTORY_FMAX[0]))
OMAX0 = dict(zip(OMAX_FIELDS, FACTORY_OMAX[0]))
U2 = lambda b, o: struct.unpack_from('>H', b, o)[0]; U4 = lambda b, o: struct.unpack_from('>I', b, o)[0]

def road_objects(f):
    mls = nodes = pts = 0
    for i in range(16):
        off, cnt = U2(f, 8 + 4 * i), U2(f, 10 + 4 * i) & 0xFFF
        if off == 0xFFFF: continue
        q = off * 2 + 2
        for _ in range(cnt):
            mg = U4(f, q); size = ((mg >> 16) & 0xFFF) * 2; hsz = (mg & 0xFF) * 2
            nn = U2(f, q + 4) & 0x7FF; shw = U2(f, q + 6); mls += 1; nodes += nn
            s_, e_ = q + hsz, q + hsz + shw * 2
            while s_ < e_: n_ = U2(f, s_) & 0x3FF; pts += 1 + n_; s_ += 6 + 2 * n_
            if not size: break
            q += size
    return mls, nodes, pts

def measure(shard):
    lv = {str(r['key']): r for r in json.load(gzip.open(os.path.join(shard, 'lv0.json.gz'), 'rt'))}
    rd = json.load(gzip.open(os.path.join(shard, 'l0r.json.gz'), 'rt'))
    out = []
    for k in sorted(set(lv) | set(rd)):
        r = lv.get(k, {}); x = rd.get(k, {})
        road = base64.b64decode(x.get('road', '')) if x.get('road') else b''
        name = base64.b64decode(x.get('name', '')) if x.get('name') else b''
        try: bg = len(K.bg_frame(r.get('bg', []))) if r.get('bg') else 0
        except OverflowError: bg = 1 << 20
        m = dict(key=k, shard=os.path.basename(os.path.normpath(shard)), integrated=r.get('integrated', 0), road=len(road), bg=bg,
                 name=len(name), parcel=100 + len(road) + bg + len(name))
        m['mls'], m['nodes'], m['pts'] = road_objects(road) if road else (0, 0, 0)
        m['over'] = [n for n, v in list(FMAX0.items()) + list(OMAX0.items()) if m[n] > v]
        out.append(m)
    return out

if __name__ == '__main__':
    args = sys.argv[1:]; js = None
    if '--json' in args: i = args.index('--json'); js = args[i + 1]; del args[i:i + 2]
    bad = [m for s in args for m in measure(s) if m['over']]
    for m in bad: print(m['shard'], m['key'], 'integrated' if m['integrated'] else 'regular', m['over'],
                        {n: m[n] for n in ('parcel', 'road', 'bg', 'name', 'mls', 'nodes', 'pts')})
    print('L0 parcels over a factory limit:', len(bad))
    if js: json.dump(bad, open(js, 'w'), indent=0)
