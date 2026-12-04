#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.13"
# dependencies = ["numpy==2.5.3"]
# ///
"""l0_admin_state.py - give every L0 hidden admin record its real state (Disc 5 / R26_V04).

osm_l0_roads(_au).py wrote the code-14 admin records of every L0 name frame as
"A=SUBURB, WESTERN AUSTRALIA" (ADMIN_FMT was hard-coded from the WA-only build), so on Disc 4
the map banner showed e.g. "DARLINGHURST, WESTERN AUSTRALIA" in Sydney. The factory writes
"A=SUBURB[, CITY], STATE NAME" (e.g. "A=PADDINGTON, SYDNEY, NEW SOUTH WALES",
"A=ACTON, CANBERRA, AUSTRALIAN CAPITAL TERRITORY").

This rewrites the prebuilt frames in an osm_l0_roads output (l0r json.gz, {key: {road, name, ..}})
without touching anything routable:
  * name frame: admin texts become "A=SUBURB, STATE NAME"; the frame is re-laid out
    (slot offsets in its 66-B header recomputed; records keep their order).
  * road frame: only the admin / street D offsets inside Street Address Information records
    (the tail of each MultiLink that has mgmt bit15 set) are remapped to the moved records.
    Link IDs, nodes, shapes, attributes and sizes are byte-identical.
State per admin record: the nearest G-NAF locality of the same name (any state) within 60 km
of the parcel centre; else the state grid (idx au_split.py, 0.02 deg) at the parcel centre.

  python3 l0_admin_state.py IN_l0r.json.gz OUT_l0r.json.gz --geo KEY_BOXES.pkl \
      --opendata idx_build/au/opendata --grid idx_build/au/zones/state_grid.npz
KEY_BOXES.pkl = {factory L0 parcel offset: (lon0, lat0, lon1, lat1)} (see --make-geo)."""
import os, sys, pathlib  # noqa: E401  kiwi-tools path bootstrap: makes every src/<area>/ importable, sets KIWI_WORK
_REPO = next(p for p in pathlib.Path(__file__).resolve().parents if (p / "pyproject.toml").is_file())
sys.path[:0] = [str(d) for d in sorted((_REPO / "src").iterdir()) if d.is_dir() and str(d) not in sys.path]
os.environ.setdefault("KIWI_WORK", str(_REPO.parent))  # work folder: inputs and outputs live outside the repo
import argparse, base64, csv, gzip, json, math, os, pickle, struct, sys

U2 = lambda d, o: struct.unpack_from('>H', d, o)[0]
U4 = lambda d, o: struct.unpack_from('>I', d, o)[0]
P2 = lambda v: struct.pack('>H', v)
STATES = ['WA', 'NT', 'SA', 'QLD', 'NSW', 'ACT', 'VIC', 'TAS']            # au_split grid codes 1..8
STATE_NAME = {'WA': 'WESTERN AUSTRALIA', 'NT': 'NORTHERN TERRITORY', 'SA': 'SOUTH AUSTRALIA',
              'QLD': 'QUEENSLAND', 'NSW': 'NEW SOUTH WALES', 'ACT': 'AUSTRALIAN CAPITAL TERRITORY',
              'VIC': 'VICTORIA', 'TAS': 'TASMANIA', 'OT': 'JERVIS BAY TERRITORY'}
OLD_SUFFIX = ', WESTERN AUSTRALIA'
NAME_HDR = 66


class StateOf:
    def __init__(self, opendata, grid):
        import numpy as np
        self.g = np.load(grid)['grid']
        self.loc = {}
        for st in os.listdir(opendata):
            p = os.path.join(opendata, st, 'localities.csv')
            if not os.path.exists(p): continue
            for r in csv.DictReader(open(p, encoding='latin-1')):
                try: la, lo = float(r['lat']), float(r['lon'])
                except ValueError: continue
                self.loc.setdefault(r['locality_name'].upper(), []).append((r.get('state') or st, la, lo))
        self.stats = {'name': 0, 'grid': 0, 'none': 0}

    def grid(self, lon, lat):
        r, c = int((lat + 45.0) / 0.02), int((lon - 110.0) / 0.02)
        if 0 <= r < self.g.shape[0] and 0 <= c < self.g.shape[1] and self.g[r, c]:
            return STATES[self.g[r, c] - 1]
        return None

    def __call__(self, suburb, lon, lat):
        best = None
        for st, la, lo in self.loc.get(suburb.upper(), []):
            dk = math.hypot((lo - lon) * 111.32 * math.cos(math.radians(lat)), (la - lat) * 110.57)
            if dk <= 60 and (best is None or dk < best[0]): best = (dk, st)
        if best: self.stats['name'] += 1; return best[1]
        st = self.grid(lon, lat)
        if st: self.stats['grid'] += 1; return st
        self.stats['none'] += 1; return None


def parse_name_frame(nf):
    """-> [(code, [record bytes])] for the 16 slots (code 15 .. 0), plus {old D: (slot, i)}"""
    slots = []; where = {}
    for i in range(16):
        off, cnt = U2(nf, 2 + 4 * i), U2(nf, 4 + 4 * i)
        recs = []
        if off != 0xffff and cnt:
            p = off * 2
            for j in range(cnt):
                s = U2(nf, p) * 2; where[p // 2] = (i, j); recs.append(nf[p:p + s]); p += s
        slots.append(recs)
    return slots, where


def admin_text(rec):
    tl = U2(rec, 12) * 2
    return rec[14:14 + tl].rstrip(b'\0').decode('latin-1')


def with_text(rec, txt):
    t = txt.encode('latin-1', 'replace')[:120]; t += b'\0' * (len(t) % 2)
    body = rec[2:12] + P2(len(t) // 2) + t
    return P2((len(body) + 2) // 2) + body


def build_name_frame(slots):
    out = bytearray(P2(NAME_HDR // 2)); body = bytearray(); newD = {}
    for i, recs in enumerate(slots):
        if not recs: out += P2(0xffff) + P2(0); continue
        out += P2((NAME_HDR + len(body)) // 2) + P2(len(recs))
        for j, r in enumerate(recs):
            newD[(i, j)] = (NAME_HDR + len(body)) // 2; body += r
    fr = bytes(out + body); fr += b'\0' * (-len(fr) % 32)
    assert len(fr) < 131072, len(fr)
    return fr, newD


def remap_road(rd, remap):
    """Rewrite admin/street D values in every Street Address Information record."""
    rd = bytearray(rd); n = 0
    if len(rd) < 84 or rd[4] != 16: return bytes(rd), 0
    for i in range(16):
        off, cnt = U2(rd, 8 + 4 * i), U2(rd, 10 + 4 * i) & 0xfff
        if off == 0xffff or not cnt: continue
        p = off * 2 + 2                                   # skip the class's scale flag word
        for _ in range(cnt):
            mg = U4(rd, p); size = ((mg >> 16) & 0xfff) * 2
            if mg & 0x8000:
                sl = U2(rd, p + 22) * 2; q = p + size - sl; e = p + size
                while q < e:
                    rs = U2(rd, q) * 2
                    if rs == 0: break
                    for f in ((4, 6) if rs >= 8 else (4,)):
                        v = U2(rd, q + f)
                        if v in remap: struct.pack_into('>H', rd, q + f, remap[v]); n += 1
                        else: raise ValueError('SAI D %d not a name record' % v)
                    q += rs
            p += size
    return bytes(rd), n


def fix_entry(e, lon, lat, state_of):
    if not e.get('name'): return e, 0
    nf = base64.b64decode(e['name'])
    slots, where = parse_name_frame(nf)
    changed = 0
    adm = slots[1]                                       # slot 1 = display class code 14
    for j, r in enumerate(adm):
        t = admin_text(r)
        if not (t.startswith('A=') and t.endswith(OLD_SUFFIX)): continue
        sub = t[2:-len(OLD_SUFFIX)]
        st = state_of(sub, lon, lat)
        if st is None or st == 'WA': continue
        adm[j] = with_text(r, 'A=%s, %s' % (sub, STATE_NAME[st])); changed += 1
    if not changed: return e, 0
    nf2, newD = build_name_frame(slots)
    remap = {d: newD[ij] for d, ij in where.items()}
    out = dict(e); out['name'] = base64.b64encode(nf2).decode()
    if e.get('road'):
        rd2, _ = remap_road(base64.b64decode(e['road']), remap)
        out['road'] = base64.b64encode(rd2).decode()
    return out, changed


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('inp'); ap.add_argument('out')
    ap.add_argument('--geo', required=True); ap.add_argument('--opendata', required=True)
    ap.add_argument('--grid', required=True)
    a = ap.parse_args()
    geo = pickle.load(open(a.geo, 'rb'))
    S = StateOf(a.opendata, a.grid)
    d = json.load(gzip.open(a.inp, 'rt')); out = {}; recs = 0; parcels = 0
    for k, e in d.items():
        b = geo[int(k.split('#')[0])]
        e2, n = fix_entry(e, (b[0] + b[2]) / 2, (b[1] + b[3]) / 2, S)
        out[k] = e2; recs += n; parcels += bool(n)
    with gzip.open(a.out, 'wt', compresslevel=6) as f: json.dump(out, f)
    print('%s: %d parcels, %d admin records restated (by name %d, by grid %d, unresolved %d)'
          % (os.path.basename(a.inp), parcels, recs, S.stats['name'], S.stats['grid'], S.stats['none']))


if __name__ == '__main__':
    main()
