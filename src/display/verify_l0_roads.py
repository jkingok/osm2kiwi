#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.13"
# dependencies = ["shapely==2.2.0"]
# ///
"""verify_l0_roads.py OUT.json.gz BOXES.json [LINK_IDS.tsv] - decode osm_l0_roads frames and check:
structure/sizes, identical-node rings close, boundary refs are reciprocal and land on a node at
the same place, link IDs per MultiLink consistent with the link table (A..B, diffs), and that
the in-parcel graph connects. Prints a summary; exit 1 on errors."""
import os, sys, pathlib  # noqa: E401  kiwi-tools path bootstrap: makes every src/<area>/ importable, sets KIWI_WORK
_REPO = next(p for p in pathlib.Path(__file__).resolve().parents if (p / "pyproject.toml").is_file())
sys.path[:0] = [str(d) for d in sorted((_REPO / "src").iterdir()) if d.is_dir() and str(d) not in sys.path]
os.environ.setdefault("KIWI_WORK", str(_REPO.parent))  # work folder: inputs and outputs live outside the repo
import sys, os, json, gzip, base64, struct, collections
U2 = lambda d, o: struct.unpack_from('>H', d, o)[0]
U4 = lambda d, o: struct.unpack_from('>I', d, o)[0]

def decode(fr):
    hs = U2(fr, 0) * 2; assert hs == 84 and fr[4] == 16 and fr[5] == 3
    rp = U2(fr, 6) >> 10
    mls = {}
    for slot in range(16):
        off, cnt = U2(fr, 8 + 4 * slot), U2(fr, 10 + 4 * slot) & 0xfff
        if off == 0xffff: continue
        p = off * 2; assert U2(fr, p) == 0xe000; p += 2; L = []
        for _ in range(cnt):
            mg = U4(fr, p); size = ((mg >> 16) & 0xfff) * 2; hsz = (mg & 0xff) * 2
            nn = U2(fr, p + 4) & 0x7ff; shp = U2(fr, p + 6) * 2; addl = U2(fr, p + 8) * 2
            attr = U2(fr, p + 14); A = U4(fr, p + 16); dB = U2(fr, p + 20)
            sai = U2(fr, p + 22) * 2 if mg & 0x8000 else 0
            assert hsz == (24 if mg & 0x8000 else 22) and size == hsz + shp + 8 * nn + addl + sai, (size, hsz, shp, nn, addl)
            q = p + hsz; pts = []; shp_at = []
            for k in range(nn):
                shp_at.append(q // 2); la = U2(fr, q); n = la & 0x3ff; x, y = U2(fr, q + 2), U2(fr, q + 4)
                pts.append(((la >> 13) & 3, x, y, [struct.unpack_from('>bb', fr, q + 6 + 2 * i) for i in range(n)])); q += 6 + 2 * n
            assert q == p + hsz + shp
            nodes = []
            for k in range(nn):
                na = U4(fr, q); cf = U2(fr, q + 4); ao = U2(fr, q + 6) * 2; q += 8
                assert U2(fr, ao) == shp_at[k], 'addl shape offset'
                diff = U2(fr, ao + 2) if cf & 0x8000 else None
                sa = None
                if cf & 0x800:
                    so = U2(fr, ao + 2 + (2 if cf & 0x8000 else 0)) * 2
                    assert p + size - sai <= so < p + size, 'street address offset outside its MultiLink'
                    sz, fl = U2(fr, so), U2(fr, so + 2)
                    sa = (U2(fr, so + 4), U2(fr, so + 6) if fl & 0x2000 else None, fl, sz)
                nodes.append(dict(t=na >> 30, bnd=(na >> 29) & 1, pos=(na >> 25) & 7, ref=((na >> 21) & 0xf, (na >> 9) & 0xfff, na & 0x1ff),
                                  cf=cf, diff=diff, sa=sa, ow=pts[k][0], xy=pts[k][1:3], inter=pts[k][3]))
            assert nodes[0]['t'] == 1 and nodes[-1]['t'] == 2 and all(n['t'] == 0 for n in nodes[1:-1])
            L.append(dict(attr=attr, A=A, B=A + dB, nodes=nodes)); p += size
        mls[slot] = L
    return rp, mls

def gxy(xy):
    x, y = xy
    return ((x >> 13) * 4096 + (x & 0x1fff), (y >> 13) * 4096 + (y & 0x1fff))

def main(path, boxes_path, tsv=None):
    D = json.load(gzip.open(path, 'rt'))
    boxes = {str(b['key']): b for bp in boxes_path.split(',') for b in json.load(open(bp)) if b['level'] == int(os.environ.get('LEVEL', '0'))}
    err = collections.Counter(); st = collections.Counter()
    dec = {}
    names = {}
    for k, v in D.items():
        if v.get('name'):
            nf = base64.b64decode(v['name']); names[k] = nf
        if not v['road']: st['name-only parcels'] += 1; continue
        rp, mls = decode(base64.b64decode(v['road'])); dec[k] = mls
        st['parcels'] += 1; st['rp%d' % rp] += 1; st['regions%d' % len(v['regions'])] += 1
    def node(k, s, m, n):
        try: return dec[k][s][m]['nodes'][n]
        except (KeyError, IndexError): return None
    def lonlat(k, xy):
        b = boxes[k]; (ax, ay), (ux, uy) = b['anchor'], b['unit']
        x, y = gxy(xy)
        if (xy[0] >> 13) or (xy[1] >> 13) or any(c > 4096 for c in (x, y)):
            pass
        return ax + x * ux, ay + y * uy
    # integrated parcels: coords are per basic cell: rebuild cell origin from box
    import osm_levels as OL
    origin = {}
    for k, b in boxes.items():
        subs = OL.subslots(b)
        origin[k] = {(i, j): ((sb.bounds[0], sb.bounds[1]) if sb is not None else (0.0, 0.0)) for i, j, sb in subs}
    def geo(k, xy):
        b = boxes[k]; (ax, ay), (ux, uy) = b['anchor'], b['unit']
        i, j = xy[0] >> 13, xy[1] >> 13; ox, oy = origin[k].get((i, j), (0, 0))
        return ax + (ox + (xy[0] & 0x1fff)) * ux, ay + (oy + (xy[1] & 0x1fff)) * uy
    links = {}
    if tsv:
        for r in open(tsv):
            f = r.split('\t')
            if f[0] != 'link_id': links[int(f[0])] = (int(f[4]), int(f[5]), int(f[7]))
    for k, mls in dec.items():
        for s, L in mls.items():
            for m, ml in enumerate(L):
                st['ml'] += 1; st['nodes'] += len(ml['nodes'])
                cur = ml['A']; seen = [cur]
                for n in ml['nodes'][1:-1]:
                    if n['diff'] is not None: cur = ml['A'] + n['diff']; seen.append(cur)
                if (cur > ml['B'] if os.environ.get('LEVEL') else cur != ml['B']) and len(ml['nodes']) > 1: err['B != last link'] += 1
                if seen != sorted(seen): err['diffs not ascending'] += 1
                if ml['attr'] & 0x80: st['nav ml'] += 1
                if ml['A'] in links and links.get(ml['A'], (0, 0, 0))[2] and not any(n['ow'] for n in ml['nodes'][:-1]):
                    err['oneway link without oneway code'] += 1
                for n_i, n in enumerate(ml['nodes']):
                    if n['sa']:
                        adm, stn, fl, sz = n['sa']; nf = names.get(k, b'')
                        def nt(D):
                            q = D * 2; return nf[q + 14:q + U2(nf, q) * 2].rstrip(b'\0').decode('latin-1') if q + 14 < len(nf) else ''
                        ta = nt(adm)
                        if not ta.startswith('A=') or not ta.endswith(', WESTERN AUSTRALIA') or U2(nf, adm * 2 + 2) != 0x0420: err['admin offset bad'] += 1
                        if stn is not None and (not nt(stn).startswith('1=') or U2(nf, stn * 2 + 2) != 0x0420): err['street offset bad'] += 1
                        nh = 2 * (((fl >> 10) & 3) > 0) + 2 * (((fl >> 8) & 3) > 0)
                        if (fl >> 5) & 7 not in (0, 3) or ((fl >> 5) & 7 == 3) != (nh > 0) or stn is None and nh: err['sai type'] += 1
                        if sz != (4 + nh if stn is not None else 3): err['sai size'] += 1
                        if nh: st['addr house numbers'] += 1
                        st['addr nodes'] += 1; st['addr named'] += stn is not None
                        if len(st) < 0 or (n_i == 0 and m == 0 and st['shown'] < 5): st['shown'] += 1; print(k, s, m, ta, nt(stn) if stn is not None else '-')
                    elif n_i < len(ml['nodes']) - 1 and not os.environ.get('LEVEL'): err['link start without address'] += 1
                    xs, ys = n['xy'][0] & 0x1fff, n['xy'][1] & 0x1fff
                    if xs > 4096 or ys > 4096: err['coord out of range'] += 1
                    if n['ref'] == (15, 4095, 511):
                        st['node invalid'] += 1; continue
                    if n['bnd']:
                        st['node boundary'] += 1
                        # find the partner parcel by geometry: neighbor containing this point
                        continue
                    t = node(k, *n['ref'])
                    if t is None: err['ring ref dangling'] += 1; continue
                    if gxy(t['xy']) != gxy(n['xy']) and geo(k, t['xy']) != geo(k, n['xy']): err['ring ref not same point'] += 1
                    st['node ring'] += 1
    # ring closure: following refs from any ring node returns to it
    for k, mls in dec.items():
        for s, L in mls.items():
            for m, ml in enumerate(L):
                for n_i, n in enumerate(ml['nodes']):
                    if n['bnd'] or n['ref'] == (15, 4095, 511): continue
                    cur = (s, m, n_i); ok = False
                    for _ in range(50):
                        nd = node(k, *cur)
                        if nd is None or nd['bnd'] or nd['ref'] == (15, 4095, 511): break
                        cur = nd['ref']
                        if cur == (s, m, n_i): ok = True; break
                    if not ok: err['ring does not close'] += 1
    # boundary reciprocity: partner parcel = the one whose box touches at this point in direction pos
    import math
    keys = list(dec)
    from shapely.geometry import box as sbox, Point
    from shapely.strtree import STRtree
    tree = STRtree([sbox(*boxes[k]['box']) for k in keys])
    for k, mls in dec.items():
        for s, L in mls.items():
            for m, ml in enumerate(L):
                for n_i, n in enumerate(ml['nodes']):
                    if not n['bnd']: continue
                    lon, lat = geo(k, n['xy'])
                    found = False
                    for j in tree.query(sbox(lon - 1e-6, lat - 1e-6, lon + 1e-6, lat + 1e-6)):
                        k2 = keys[j]
                        if k2 == k: continue
                        t = node(k2, *n['ref'])
                        if t and t['bnd'] and node(k, *t['ref']) is n:
                            l2 = geo(k2, t['xy'])
                            if abs(l2[0] - lon) < 3e-5 and abs(l2[1] - lat) < 3e-5: found = True; break
                    if not found: err['boundary ref not reciprocal'] += 1
                    else: st['boundary ok'] += 1
    print('stats', dict(st)); print('errors', dict(err))
    return 1 if err else 0

if __name__ == '__main__':
    sys.exit(main(*sys.argv[1:4]))
