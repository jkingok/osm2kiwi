#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.13"
# dependencies = []
# ///
"""REGION.KWI (route planning data) decoder — KIWI v1.22 ch.9 (Region Data Mgmt Frame)
and ch.10 (Route Planning Data Frame). Read-only; works on the disc's REGION.KWI.

Units: DSA = SA(3B)*2048 + (byte3&0x3f)*32. Region table/frame sizes (BS) are in 32-B
logical sectors. Offsets inside a route planning frame (type D) and SWS sizes are in
2-byte words. Lat/lon fields are 24-bit sign-magnitude in 1/8 arc-second.
"""
import os, sys, pathlib  # noqa: E401  kiwi-tools path bootstrap: makes every src/<area>/ importable, sets KIWI_WORK
_REPO = next(p for p in pathlib.Path(__file__).resolve().parents if (p / "pyproject.toml").is_file())
sys.path[:0] = [str(d) for d in sorted((_REPO / "src").iterdir()) if d.is_dir() and str(d) not in sys.path]
os.environ.setdefault("KIWI_WORK", str(_REPO.parent))  # work folder: inputs and outputs live outside the repo
import struct, sys

def u2(b, o): return struct.unpack_from('>H', b, o)[0]
def u4(b, o): return struct.unpack_from('>I', b, o)[0]
def dsa(v): return None if v == 0xffffffff else (v >> 8) * 2048 + (v & 0x3f) * 32
def ll24(b, o=0):
    v = int.from_bytes(b[o:o+3], 'big')
    if v == 0xffffff: return None
    return (-1 if v & 0x800000 else 1) * (v & 0x7fffff) / 28800.0

RP_FRAMES = ['node', 'link', 'linkcost', 'upnode', 'uplink', 'passage', 'statcost',
             'nodecoord', 'roadref']

class Region:
    """Region Data Management Frame (ch.9) at offset 0 of REGION.KWI."""
    def __init__(self, path):
        self.path = path
        self.f = open(path, 'rb')
        h = self.f.read(2048)
        self.hdr_size = u2(h, 0) * 2
        self.rec_type = u2(h, 2) & 0xff
        self.n_regions = u4(h, 4)
        self.tbl_off = dsa(u4(h, 8))
        self.tbl_size = u2(h, 12) * 32
        self.ctc = (dsa(u4(h, 26)), u2(h, 30), u2(h, 44))
        nlev, lsz = h[46], u2(h, 48) * 2
        self.levels = []
        for i in range(nlev):
            o = 50 + lsz * i
            lc = u2(h, o)
            lvl = (lc >> 10) & 0x3f
            if lvl & 0x20: lvl -= 64
            self.levels.append(dict(level=lvl, n_basic=(lc >> 4) & 0xf, n_ext=lc & 0xf,
                n_regions=u2(h, o+2), rec_size=u2(h, o+4)*2, node_size=u2(h, o+6)*2,
                link_size=u2(h, o+8)*2, linkcost_size=u2(h, o+10)*2,
                restr_size=u2(h, o+12)*2, blcost_size=u2(h, o+14)*2))
        # region management table
        self.f.seek(self.tbl_off)
        t = self.f.read(sum(l['n_regions'] * l['rec_size'] for l in self.levels))
        self.regions = []   # flat, table order
        o = 0
        for li, L in enumerate(self.levels):
            for rn in range(L['n_regions']):
                r = t[o:o+L['rec_size']]; o += L['rec_size']
                d, sz = struct.unpack_from('>IH', r, 18)
                self.regions.append(dict(level=L['level'], li=li, num=rn,
                    top=ll24(r, 0), bot=ll24(r, 3), left=ll24(r, 6), right=ll24(r, 9),
                    up=u2(r, 12), low0=u2(r, 14), nlow=u2(r, 16),
                    off=dsa(d), size=sz * 32, tbl_index=len(self.regions)))

    def by_level(self, li):
        return [r for r in self.regions if r['li'] == li]

    def frame(self, r):
        if r['off'] is None: return None
        self.f.seek(r['off']); return RPFrame(self.f.read(r['size']), self.levels[r['li']])

class RPFrame:
    """Route Planning Data Frame (ch.10)."""
    def __init__(self, b, L):
        self.b, self.L = b, L
        self.hdr_size = u2(b, 0) * 2
        self.region = u2(b, 2)
        self.pmc = b[4:8]
        o = 8
        self.basic = []
        for s in range(max(1, 1)):   # observed: 1 basic sequence even when level says more
            d = {}
            for k, n in enumerate(RP_FRAMES):
                off, sz = struct.unpack_from('>IH', b, o); o += 6
                d[n] = (None if off == 0xffffffff else off * 2, sz * 2)
            self.basic.append(d)
        self.ext = []
        for e in range(L['n_ext']):
            off, sz = struct.unpack_from('>IH', b, o); o += 6
            self.ext.append((None if off in (0xffffffff,) or sz == 0 else off * 2, sz * 2))
        self.expansion = b[o:self.hdr_size]
        self.bbox = None
        if len(self.expansion) >= 12:
            e = self.expansion
            self.bbox = (ll24(e, 0), ll24(e, 3), ll24(e, 6), ll24(e, 9))

    def sub(self, name, seq=0):
        off, sz = self.basic[seq][name]
        return None if off is None or sz == 0 else self.b[off:off+sz]

    def nodes(self):
        """Node distribution header + node records (10.6)."""
        nb = self.sub('node')
        if nb is None: return None
        hs = u2(nb, 0) * 2; nn = u2(nb, 2); nl = u2(nb, 4); nr = u2(nb, 6)
        ranks = []
        for i in range(nr):
            o = 8 + 10 * i
            ranks.append(dict(nodes=u2(nb, o), boundary=u2(nb, o+2), links=u2(nb, o+4),
                              classes=u2(nb, o+6), lvl_att=u2(nb, o+8)))
        rs = self.L['node_size']; recs = []
        for i in range(nn):
            o = hs + rs * i
            a = u4(nb, o); c = u2(nb, o+4)
            recs.append(dict(deleted=a >> 31, up_tbl=(a >> 30) & 1, up_lvl=(a >> 27) & 7,
                aggregated=(a >> 26) & 1, boundary=(a >> 25) & 1, nlinks=((a >> 21) & 0xf) + 1,
                parcel_bnd=(a >> 20) & 1, signal=(a >> 19) & 1, rotary=(a >> 18) & 1,
                link_off=(a & 0x3ffff), n_reg=c >> 8, n_blcost=c & 0xff))
        return dict(hdr_size=hs, n_nodes=nn, n_links=nl, ranks=ranks, recs=recs)

    def coords(self):
        """Node coordinate data frame (10.12) -> list of (lat, lon) in node order."""
        cb = self.sub('nodecoord')
        if cb is None: return None
        gw_lat = (int.from_bytes(cb[2:5], 'big') & 0x7fffff) / 28800.0
        gw_lon = (int.from_bytes(cb[5:8], 'big') & 0x7fffff) / 28800.0
        nlat, nlon = cb[8], cb[9]
        gt_off, gt_sz = u2(cb, 10) * 2, u2(cb, 12) * 2
        ct_off, ct_sz = u2(cb, 14) * 2, u2(cb, 16) * 2
        grids = [(ll24(cb, gt_off + 6*i), ll24(cb, gt_off + 6*i + 3)) for i in range(gt_sz // 6)]
        out = []
        for i in range(ct_sz // 4):
            v = u4(cb, ct_off + 4*i)
            g, x, y = v >> 24, (v >> 12) & 0xfff, v & 0xfff
            glat, glon = grids[g]
            out.append((glat + y / 4096.0 * gw_lat, glon + x / 4096.0 * gw_lon))
        return dict(grid_w=(gw_lat, gw_lon), n_grid=(nlat, nlon), grids=grids, pts=out)

    def links(self, nodes=None):
        """Link records per node (10.7.1.1). Offsets are relative to the link data frame
        (units observed: words). Returns list[node] of list[link]."""
        lb = self.sub('link'); nodes = nodes or self.nodes()
        if lb is None or nodes is None: return None
        out = []
        base = self.L['link_size']
        for n in nodes['recs']:
            o = n['link_off'] * 2; ls = []
            rsz = base + (2 if n['boundary'] else 0)
            for k in range(n['nlinks']):
                p = o + rsz * k
                adj = u2(lb, p); lc = u2(lb, p+2); at = u2(lb, p+4)
                ls.append(dict(deleted=adj >> 15, infra=(adj >> 14) & 1, adj=adj & 0x1fff,
                    cost=lc & 0x7fff, suburb=at >> 15, semi_hwy=(at >> 14) & 1,
                    reverse=(at >> 13) & 1, follow=(at >> 9) & 0xf, angle=at & 0x1ff,
                    region=u2(lb, p+6) if n['boundary'] else None))
            out.append(ls)
        return out

if __name__ == '__main__':
    R = Region(sys.argv[1] if len(sys.argv) > 1 else 'REGION.KWI')
    print('hdr', R.hdr_size, 'type', R.rec_type, 'regions', R.n_regions, 'table@', R.tbl_off, R.tbl_size)
    for L in R.levels: print(' level', L)

# ---- cost / correspondence frames (10.8-10.10) ------------------------------
def _len(v):   # 10.10.2 (14): [mult:3][len:12] -> metres, unit 4^n m
    return (v & 0xfff) * (4 ** ((v >> 12) & 7))
def _time(v):  # (17): unit 4^m * 0.1 s; FFF infinite, FFE unknown
    t = v & 0xfff
    return None if t >= 0xffe else t * (4 ** ((v >> 12) & 7)) / 10.0

def linkcosts(F):
    cb = F.sub('linkcost')
    if cb is None: return None
    hs = u2(cb, 0) * 2; n1, n2 = u2(cb, 2), u2(cb, 4)
    rs = F.L['linkcost_size']; out = []
    for i in range(n1 + n2):
        o = hs + rs * i
        A = u4(cb, o); dB = u2(cb, o+4); f = u2(cb, o+6); at = u2(cb, o+8)
        out.append(dict(link_id=A, link_id_end=A + dB, up_lvl=f >> 13, ease=(f >> 11) & 3,
            toll=(f >> 10) & 1, bypass=(f >> 9) & 1, lights=f & 0x1ff,
            fwd=at >> 15, rev=(at >> 14) & 1, centre=(at >> 13) & 1, cross=(at >> 12) & 1,
            same_cost=(at >> 11) & 1, stat=(at >> 10) & 1, lanes=(at >> 7) & 7,
            link_class=(at >> 4) & 7, road_class=at & 0xf, length_m=_len(u2(cb, o+10)),
            node=u2(cb, o+12), time_s=_time(u2(cb, o+14)) if i < n1 else None,
            ext=cb[o+16:o+rs] if rs > 16 else b''))
    return dict(hdr_size=hs, n_with_time=n1, n_without=n2, recs=out)

def upnodes(F):
    b = F.sub('upnode')
    if b is None: return None
    n = u2(b, 0); out = []
    for i in range(n):
        o = 4 + 6 * i; a = u2(b, o)
        out.append(dict(n_adj=(a >> 12) + 1, seq_end=(a >> 11) & 1, has_uplink=(a >> 10) & 1,
                        up_node=u2(b, o+2), uplink_off=u2(b, o+4)))
    return out
