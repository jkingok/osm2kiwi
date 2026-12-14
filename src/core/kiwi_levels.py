#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.13"
# dependencies = []
# ///
"""kiwi_levels.py - all-levels parcel walker for ALLDATA.KWI (KIWI spec section 6).

Walks: Mgmt Header Table rec1 -> Parcel Data Mgmt Distribution Header -> Level Mgmt
Records -> Block Set Mgmt Records -> Block Mgmt Table -> Parcel Mgmt Information ->
Main Map Parcel Mgmt List -> parcels, for EVERY level.

The fix vs. the earlier ad-hoc walk: the level of a block set is read from its OWN
Block Set Management Header (bits 15-10, signed 6-bit level number, spec 6.1.2), not
inferred from ranges of the level records' bsoff values. KIWI level numbers on the
Denso disc are 0,2,4,...,12; we expose both the raw number and the ordinal 0..6
(ordinal 0 = finest street level).

All 'D' offsets are SWS (2-byte words) from the top of the parcel data mgmt frame.
DSA = SA(3 bytes)*2048 + (byte3 & 0x3f)*32, absolute in the file.
"""
import os, sys, pathlib  # noqa: E401  kiwi-tools path bootstrap: makes every src/<area>/ importable, sets KIWI_WORK
_REPO = next(p for p in pathlib.Path(__file__).resolve().parents if (p / "pyproject.toml").is_file())
sys.path[:0] = [str(d) for d in sorted((_REPO / "src").iterdir()) if d.is_dir() and str(d) not in sys.path]
os.environ.setdefault("KIWI_WORK", str(_REPO.parent))  # work folder: inputs and outputs live outside the repo
import struct, sys, json

def U2(d, o): return struct.unpack_from('>H', d, o)[0]
def U4(d, o): return struct.unpack_from('>I', d, o)[0]
def dsa(v): return (v >> 8) * 2048 + (v & 0x3f) * 32
def lvlnum(h):
    n = h >> 10
    return n - 64 if n >= 32 else n

def pid_ll(b):
    """Lower-left reference PID (8 bytes) -> (lon, lat)."""
    w = struct.unpack('>4H', b)
    def one(w0, w1):
        neg = w0 & 0x8000
        sec = ((w0 & 0x7fff) << 5) | (w1 >> 11)
        v = (sec + ((w1 >> 8) & 7) / 8) / 3600
        return -v if neg else v
    lat = one(w[0], w[1]); lon = one(w[2], w[3])
    return lon, lat

class Alldata:
    def __init__(self, path):
        """path: a file name, or an open binary file object (seek/read), such as ALLDATA inside a disc image."""
        self.path = path
        self.f = path if hasattr(path, 'read') else open(path, 'rb')
        hdr = self.read(0, 4096)
        self.base = dsa(U4(hdr, 2048))          # Mgmt Header Table rec1 -> parcel mgmt
        d = self.read(self.base, 30)
        self.hdr_size = U2(d, 0) * 2
        self.lvl_size = U2(d, 20) * 2
        self.bs_size = U2(d, 22) * 2
        self.blk_size = U2(d, 24) * 2
        self.n_levels = U2(d, 26)
        self.n_bs = U2(d, 28)
        self.frame = self.read(self.base, self.hdr_size + 65536)
        self.levels = [self._level(i) for i in range(self.n_levels)]
        cv = self.coverage(); self.origin = (cv['left'], cv['bottom'])
        self.ordinal = {L['num']: k for k, L in
                        enumerate(sorted(self.levels, key=lambda L: L['num']))}

    def read(self, off, n):
        self.f.seek(off); return self.f.read(n)

    def _level(self, i):
        d = self.frame; o = 30 + i * self.lvl_size; h = U2(d, o)
        scales = [U4(d, o + 4 + 4 * k) for k in range(5)]
        return dict(index=i, rec_off=self.base + o, num=lvlnum(h),
                    integ=(h >> 4) & 15, divide=h & 15, frames=U2(d, o + 2),
                    scales=[s for s in scales if s != 0xffffffff],
                    bs=(d[o + 24] + 1, d[o + 25] + 1), blk=(d[o + 26] + 1, d[o + 27] + 1),
                    par=(d[o + 28] + 1, d[o + 29] + 1),
                    div=[(d[o + 30 + 2 * k] + 1, d[o + 31 + 2 * k] + 1) for k in range(3)],
                    bsoff=U2(d, o + 36), node_sws=U2(d, o + 38))

    def block_sets(self):
        d = self.frame; o0 = 30 + self.n_levels * self.lvl_size
        for j in range(self.n_bs):
            o = o0 + j * self.bs_size; h = U2(d, o)
            yield dict(seq=j, rec_off=self.base + o, num=lvlnum(h), bsn=h & 0xff,
                       tbl=U4(d, o + 2), tbl_size=U4(d, o + 6))

    def parcels(self, want=None):
        """Yield every main-map parcel. want = set of ordinals (0..6) or None."""
        for bs in self.block_sets():
            lvl = self.ordinal[bs['num']]
            if want is not None and lvl not in want: continue
            if bs['tbl'] == 0xffffffff or bs['tbl_size'] == 0: continue
            L = next(x for x in self.levels if x['num'] == bs['num'])
            tbl = self.base + bs['tbl'] * 2
            nblk = bs['tbl_size'] * 2 // self.blk_size
            raw = self.read(tbl, nblk * self.blk_size)
            for b in range(nblk):
                ro = b * self.blk_size
                pa, psz = U4(raw, ro), U2(raw, ro + 4)
                if pa == 0xffffffff or psz == 0: continue
                pmi_off = dsa(pa); blk_entry = tbl + ro
                pmi = self.read(pmi_off, psz * 32)
                ptype = U2(pmi, 0)
                rec = 6 if (ptype & 0xff) in (0,) else (8 if (ptype & 0xff) in (1, 2) else 18)
                plat, plon = L['par']
                for r in range(plat):
                    for c in range(plon):
                        po = 4 + (r * plon + c) * rec
                        a, s = U4(pmi, po), U2(pmi, po + 4)
                        if a == 0xffffffff: continue
                        if s == 0:   # divided parcel -> sub-list at D offset from pmi
                            for sub in self._divided(pmi, a, rec, L):
                                se = sub.pop('sub_entry')
                                # entry = the divided sub-record itself (what a rebuild repoints);
                                # parent_entry = the parent record holding the D offset
                                yield dict(level=lvl, num=bs['num'], bs=bs['bsn'], block=b,
                                           row=r, col=c, pmi=pmi_off, pmi_size=psz * 32,
                                           blk_entry=blk_entry, entry=pmi_off + se,
                                           parent_entry=pmi_off + po, divided=True, **sub)
                            continue
                        yield dict(level=lvl, num=bs['num'], bs=bs['bsn'], block=b, row=r,
                                   col=c, pmi=pmi_off, pmi_size=psz * 32, blk_entry=blk_entry,
                                   entry=pmi_off + po, divided=False,
                                   off=dsa(a), size=s * 32)

    def _divided(self, pmi, d_off, rec, L):
        """Divided-parcel mgmt info (spec 6.3 / 6.3.1.1): same layout as the parent
        [type:2][rg_off:2][records], dims = level's 'divided parcels type t' (t=bits 9-8)."""
        o = d_off * 2; t = (U2(pmi, o) >> 8) & 3
        dlat, dlon = L['div'][t - 1]
        for r in range(dlat):
            for c in range(dlon):
                po = o + 4 + (r * dlon + c) * rec
                a, s = U4(pmi, po), U2(pmi, po + 4)
                if a == 0xffffffff or s == 0: continue
                yield dict(div_type=t, sub=(r, c), sub_dims=(dlat, dlon),
                           off=dsa(a), size=s * 32, sub_entry=po)

    def coverage(self):
        """Coverage edges (3-byte B:N, sign bit 23, units 1/8 arc-second) -> degrees."""
        def c(o):
            v = int.from_bytes(self.frame[o:o + 3], 'big')
            x = (v & 0x7fffff) / 8 / 3600
            return -x if v & 0x800000 else x
        return dict(top=c(8), bottom=c(11), left=c(14), right=c(17))

    def slot_size(self, L):
        """Regular-parcel (slot) size in degrees (dlon, dlat). Coverage spans 128 deg lon x
        256/3 deg lat on the Denso disc; derived from level 6 = 1 slot over the coverage."""
        top = max(self.levels, key=lambda x: x['num'])
        span_lon, span_lat = top['_span'] if '_span' in top else (128.0, 256 / 3)
        nlat = L['bs'][0] * L['blk'][0] * L['par'][0]
        nlon = L['bs'][1] * L['blk'][1] * L['par'][1]
        return span_lon / nlon, span_lat / nlat

    def slot_box(self, p):
        """Geographic box (lon0, lat0, lon1, lat1) of the slot / divided sub-slot p,
        from its grid position (spec 6 / 6.2.1 / 6.3.1: rows low->high lat, cols low->high lon)."""
        L = next(x for x in self.levels if x['num'] == p['num'])
        dlon, dlat = self.slot_size(L)
        bsr, bsc = divmod(p['bs'], L['bs'][1])
        bkr, bkc = divmod(p['block'], L['blk'][1])
        row = (bsr * L['blk'][0] + bkr) * L['par'][0] + p['row']
        col = (bsc * L['blk'][1] + bkc) * L['par'][1] + p['col']
        lon0 = self.origin[0] + col * dlon; lat0 = self.origin[1] + row * dlat
        if p.get('divided'):
            sr, sc = p['sub']; nr, nc = p['sub_dims']
            dlon /= nc; dlat /= nr; lon0 += sc * dlon; lat0 += sr * dlat
        return (lon0, lat0, lon0 + dlon, lat0 + dlat)

    origin = (90.0, -50.0)   # reference point = (left, bottom) of coverage; set in __init__

    def ll(self, p):
        return pid_ll(self.read(p['off'] + 2, 8))

if __name__ == '__main__':
    A = Alldata(sys.argv[1] if len(sys.argv) > 1 else 'ALLDATA.KWI')
    from collections import Counter, defaultdict
    print('parcel mgmt @0x%x, %d levels, %d block sets' % (A.base, A.n_levels, A.n_bs))
    for L in sorted(A.levels, key=lambda L: L['num']):
        print('ordinal %d (lvl#%d) scales %s bs %s blk %s par %s' % (
            A.ordinal[L['num']], L['num'], L['scales'], L['bs'], L['blk'], L['par']))
    per = defaultdict(list)
    for p in A.parcels(): per[p['level']].append(p)
    for k in sorted(per):
        ps = per[k]; uniq = {p['off'] for p in ps}
        print('level %d: %d parcel slots, %d unique parcels, %d bytes' % (
            k, len(ps), len(uniq), sum({p['off']: p['size'] for p in ps}.values())))


def parcel_geometry(A, levels, bbox=None):
    """Unique parcels (by file offset) with their geographic frame.
    anchor = (lon, lat) of grid coord (0,0): LL of the lowest-left regular slot for
    regular/integrated parcels, the PARENT slot's LL for divided ones (spec 7.1.1 (14)).
    unit = degrees per grid unit (slot size / 4096) - integrated parcels exceed 4096.
    box = the geographic area the parcel covers (clip extent)."""
    from collections import defaultdict
    g = defaultdict(list)
    for p in A.parcels(set(levels)):
        b = A.slot_box(p)
        if bbox and not (b[0] < bbox[2] and b[2] > bbox[0] and b[1] < bbox[3] and b[3] > bbox[1]):
            continue
        g[p['off']].append((p, b))
    out = []
    for off, v in g.items():
        p = v[0][0]
        L = next(x for x in A.levels if x['num'] == p['num'])
        dlon, dlat = A.slot_size(L)
        if p['divided']:
            q = dict(p); q['divided'] = False
            pb = A.slot_box(q)              # parent regular slot
            anchor = (pb[0], pb[1]); box = v[0][1]
        else:
            # an integrated parcel may also have slots outside bbox: recover full extent
            # from the header's integrated size (spec 7.1.1 (3))
            di = U2(A.read(off + 12, 2), 0)
            box0 = min(b[0] for _, b in v), min(b[1] for _, b in v)
            anchor = pid_ll(A.read(off + 2, 8))
            nlat, nlon = (((di >> 4) & 15) + 1, (di & 15) + 1) if (di >> 14) == 2 else (1, 1)
            box = (anchor[0], anchor[1], anchor[0] + nlon * dlon, anchor[1] + nlat * dlat)
        out.append(dict(level=p['level'], off=off, size=p['size'], divided=p['divided'],
                        anchor=anchor, unit=(dlon / 4096, dlat / 4096), box=box,
                        slots=[(q['entry']) for q, _ in v]))
    return out
