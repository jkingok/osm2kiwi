#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.13"
# dependencies = ["numpy==2.5.3", "protobuf==7.36.2"]
# ///
"""minor_write.py - clean-room writers for the minor DCTR indexes of one zone:

  ARCSRnnn  surrounding-city mesh search  (DFSM/SRME -> nested DFSR/SRNC)
  FMCDT001  area-code dictionary          (DFM2/SRBT B-tree ARCD -> name)
  ITSSRnnn  intersection search B-tree    (DFSR/SRBT (STID,SIDC) -> ITSDT record)
  ITSDTnnn  intersection data             (PINR/DPOI, PKIT)
  FWYSRnnn  freeway search                (DFSR/SRFW keyboard -> nested DFSR/SRRP tree)
  FWYDTnnn  freeway ramp data             (PINR/DPOI, PKFW)

Format: see MINOR_FORMAT.md.  Every builder takes a plain "model" (lists of tuples) and
lays out the whole file; `selftest` parses the disc files into models, rebuilds them and
compares the WHOLE FILE byte for byte.  `check` re-parses our outputs.  The open-data
builders (minor_osm.py) only produce models, so they share this exact code path.

  python3 minor_write.py selftest IDXDIR          # disc round trip (reads only)
  python3 minor_write.py check OUTDIR [zone]      # re-parse + consistency checks
No disc content is embedded here: only the DCTF definitions, labels and keyboard codes
(format constants) are.
"""
import os, sys, pathlib  # noqa: E401  kiwi-tools path bootstrap: makes every src/<area>/ importable, sets KIWI_WORK
_REPO = next(p for p in pathlib.Path(__file__).resolve().parents if (p / "pyproject.toml").is_file())
sys.path[:0] = [str(d) for d in sorted((_REPO / "src").iterdir()) if d.is_dir() and str(d) not in sys.path]
os.environ.setdefault("KIWI_WORK", str(_REPO.parent))  # work folder: inputs and outputs live outside the repo
import os, sys, struct
from collections import Counter

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import dctr                                            # noqa: E402
from dctr_sad import (Field, build_dctf, encode_record, encode_linked, decode_record,  # noqa: E402
                      iter_records, split_category, parse_dctf, p6_encode, p6_decode)
from sad_write import ml, fnme_entry, rotations, lcp, CAT_DEF   # noqa: E402

INVALID = 0xFFFFFFFF
NODE_MAX = 65534          # largest SRBT node on the disc (FMCDT: 4 + 6553 x 10 B)


def D(spec):
    """'APP.DESC.TY.CNT[.ADDL]' -> Field.  CNT is an int or a count type (UB/UH);
    'DCSF.N' is the option-record split marker over the next N fields."""
    p = spec.split('.')
    if p[0] == 'DCSF':
        return Field.make('DCSF', 'REAL', '\0\0', 0, int(p[1]))
    cnt = int(p[3]) if p[3].isdigit() else p[3]
    addl = p[4] if len(p) > 4 else 0
    return Field.make(p[0], p[1], p[2], cnt, addl)


def DS(s): return [D(x) for x in s.split()]


# ---- definition frames (identical to the AU 2.30 disc; checked by selftest)
ARC_CAT = DS('FNST.OFST.UL.1 FNCT.NORM.UL.1 SELN.NORM.UW.1 DCSF.5 KYME.NORM.UB.1 NXKD.NORM.UH.1 '
             'NXFN.NORM.UH.1 NXST.OFST.LG.1 NXSZ.NORM.LG.1')
ARC_MATCH = DS('SMEN.NORM.UL.1 SMEL.NORM.UB.1 NXKD.NORM.UH.1 NXFN.NORM.UH.1 NXST.OFST.LG.1')
NC_CAT = DS('SELN.NORM.UW.1 DCSF.4 CTGY.NORM.UW.1 CTG2.NORM.UW.1 FNST.OFST.LG.1 FNCT.NORM.UL.1')
NC_MATCH = DS('ARCD.NORM.UL.1 RLXY.NORM.P6.1')
FMC_CAT = DS('SELN.NORM.UL.1 DCSF.4 ARCD.NORM.UL.1 NXKD.NORM.UH.1 NXFN.NORM.UH.1 NXST.OFST.LG.1')
FMC_MATCH = DS('BFRL.FDRL.UB.1 NFRL.FDRL.UB.1 NAME.VRBL.CH.UB.CMCH')
ITS_CAT = DS('SELN.NORM.UL.1 DCSF.5 STID.NORM.UL.1 SIDC.NORM.UL.1 NXKD.NORM.UH.1 NXFN.NORM.UH.1 '
             'NXST.OFST.LG.1')
ITS_DT = DS('BFRL.FDRL.UB.1 NFRL.FDRL.UB.1 STID.VRBL.BT.UH.CMUL SIDC.VRBL.BT.UH.CMUL ARCD.NORM.UL.1 '
            'ZIPN.VRBL.CH.UB.CMCH RLXY.VRBL.BT.UH.CMP6')
FW_CAT = CAT_DEF
FW_MATCH = DS('BFRL.FDRL.UB.1 NFRL.FDRL.UB.1 FGFZ.NORM.UB.1 KYCH.VRBL.CH.UB.CMCH NAME.VRBL.CH.UB.CMCH '
              'NXKD.NORM.UH.1 NXFN.NORM.UH.1 NXST.OFST.LG.1')
RP_CAT = DS('SFTO.OFST.LG.1 SFBO.OFST.LG.1 SEFG.NORM.UB.2 SELN.NORM.UL.1 DCSF.10 BFRL.FDRL.UB.1 '
            'NFRL.FDRL.UB.1 KYCH.NORM.UB.1 LGNO.NORM.UB.1 NAME.VRBL.CH.UB.CMCH RLXY.VRBL.BT.UH.CMP6 '
            'NXKD.NORM.UH.1 NXFN.NORM.UH.1 NXST.OFST.LG.1 NXSZ.NORM.LG.1')
FWY_DT = DS('BFRL.FDRL.WD.1 NFRL.FDRL.WD.1 RLXY.VRBL.BT.UH.CMP6 STFG.NORM.UB.1 GLKI.NORM.UB.1 '
            'ARCD.NORM.UL.1 LKID.VRBL.BT.UH.CMUL GDXY.VRBL.BT.UH.CMP6 LGNO.NORM.UB.1 '
            'NAME.VRBL.CH.UB.CMCH')
RP_SEFG_ROOT = (0xd7, 0x03)     # BFRL NFRL KYCH NAME NXKD NXFN NXST NXSZ
RP_SEFG_LIST = (0xf3, 0x03)     # BFRL NFRL NAME RLXY NXKD NXFN NXST NXSZ
ARC_CTGY = 0xaf80               # category code of every SRNC option on the disc
ARC_SPLIT = 256                 # inferred: largest direct group 231, smallest split 526 (all zones)
MESH_LEVEL = 5                  # search meshes of 4^5 basic meshes (32 x 32 x 32")
KEY_ENTRANCE, KEY_EXIT = 0x80, 0x81


# ---------------------------------------------------------------- frame assembly
def srsz2(sig, label, fname, frames, kb1=0, kb2=0, parent=0, option=0, first=0, nfirst=0,
          firstoff=0, recsz=0, reccnt=0, dflt=0, next_null=INVALID):
    """Detailed search information record (11.A.2.2.1.2): 92-byte fixed part, ML label,
    FNME entries for catdef/catdata/matchdef/matchdata/next (absent: size 0, addr -1)."""
    lab = ml(label)
    entries, addr = b'', {}
    for k in ('catdef', 'catdata', 'matchdef', 'matchdata', 'next'):
        if k in frames:
            addr[k] = (92 + len(lab) + len(entries)) // 2
            entries += fnme_entry(frames[k][0], fname)

    def sa(k):
        return (frames[k][1] // 2, addr[k]) if k in frames else (0, INVALID)

    def kb(v): return v.encode() if isinstance(v, str) else struct.pack('>I', v)
    body = sig.encode() + struct.pack('>II', 0, INVALID)
    body += struct.pack('>IIII', *sa('catdef'), *sa('catdata')) + kb(kb1)
    body += struct.pack('>IIIII', parent, option, first, nfirst, firstoff) + kb(kb2)
    body += struct.pack('>IIII', *sa('matchdef'), *sa('matchdata'))
    body += struct.pack('>III', recsz, reccnt, dflt)
    body += struct.pack('>II', *sa('next')) if 'next' in frames else struct.pack('>II', 0, next_null)
    return body + lab + entries


def search_file(fsig, dsig, label, fname, base, parts, nxt=None, **kw):
    """One DFSR/DFSM/DFM2 frame file (or nested frame at byte offset `base`):
    header + detail + frames in disc order catdef, matchdef, catdata, matchdata, next.
    nxt(pos) -> (bytes, management size) builds the nested frame placed at pos."""
    names = [k for k in ('catdef', 'matchdef', 'catdata', 'matchdata') if k in parts]
    dlen = 92 + len(ml(label)) + 22 * (len(names) + (1 if nxt else 0))
    pos = base + 16 + dlen
    frames, blob = {}, b''
    for k in names:
        frames[k] = (pos, len(parts[k])); blob += parts[k]; pos += len(parts[k])
    if nxt:
        nb, msize = nxt(pos)
        frames['next'] = (pos, msize); blob += nb
    det = srsz2(dsig, label, fname, frames, **kw)
    assert len(det) == dlen
    return fsig.encode() + struct.pack('>III', 1, dlen // 2, 8) + det + blob, 16 + dlen


def pinr_file(fname, defn, data, recmax, count):
    """PINR/DPOI POI-information file (as SADDT): header, DPOI record, DCTF, data."""
    pdef = build_dctf(defn)
    def_off = 16 + 36 + 44
    dpoi = b'DPOI' + struct.pack('>II', 0, INVALID)
    dpoi += struct.pack('>II', len(pdef) // 2, 36 // 2) + struct.pack('>II', len(data) // 2, 58 // 2)
    dpoi += struct.pack('>II', recmax, count)
    dpoi += fnme_entry(def_off, fname) + fnme_entry(def_off + len(pdef), fname)
    return b'PINR' + struct.pack('>III', 1, len(dpoi) // 2, 8) + dpoi + pdef + data


def linked(fields, recs):
    blobs = encode_linked(fields, recs)
    offs, p = [], 0
    for b in blobs:
        offs.append(p // 2); p += len(b)
    return b''.join(blobs), offs, max((len(b) for b in blobs), default=2) // 2


FMC_BASE = 0x1e000000


def fmcdt_codes(names):
    """{FMCDT name: ARCD} -- the firmware dereferences an ARCD as a pointer:
    ARCD = 0x1e000000 + SWS offset of the locality's name record in the FMCDT match data
    (factory: leaf NXST == ARCD & 0xffffff for all 19,258 entries).  Records are laid out in
    byte order of the full name, so codes also increase alphabetically."""
    order = sorted(set(names))
    _, offs, _ = linked(FMC_MATCH, [{'NAME': n} for n in order])
    assert not offs or offs[-1] < 1 << 24
    return {n: FMC_BASE + o for n, o in zip(order, offs)}


def fmcdt_entries(b):
    """-> [(ARCD, NXST)] of every FMCDT leaf (for the pointer checks)."""
    co, _ = dctr.FrameFile(b).frame(24)
    return [(k[0], st) for k, kd, fn, st in parse_btree(b, co, FMC_CAT)]


def fmcdt_check(b, arcds=()):
    """-> (n entries, entries with ARCD & 0xffffff != NXST, ARCDs in `arcds` that are not
    0x1e000000 + a record start of the FMCDT match data)"""
    ent = fmcdt_entries(b)
    bad = sum(1 for a, st in ent if a >> 24 != FMC_BASE >> 24 or (a & 0xffffff) != st)
    starts = {FMC_BASE + st for _, st in ent}
    return len(ent), bad, sum(1 for a in set(arcds) if a not in starts)


def btree(cat, entries, leaf_kd, leaf_fn=0, node_kd=1, node_fn=0, node_max=NODE_MAX):
    """SRBT B-tree category data (ITSSR, FMCDT).  entries: sorted [(keytuple, NXST)].
    Node = SELN.UL + SELN options {key fields, NXKD|NXFN, NXST}, padded to even.
    Leaves are filled to capacity; an upper node's key is the LAST key of its child;
    nodes are laid out root first, then level by level.  -> (bytes, max node SWS, root SELN)"""
    pf, of = split_category(cat)
    keys = [f.app for f in of[:-3]]
    osz = len(encode_record(of, dict(zip(keys, [0] * len(keys)), NXKD=0, NXFN=0, NXST=0)))
    cap = (node_max - 4) // osz
    if 2 <= len(entries) <= cap:
        # factory: always >= 2 levels with root fanout >= 2 (FMCDT/ITS); a set that fits one
        # leaf is split into two
        h = (len(entries) + 1) // 2
        levels = [[entries[:h], entries[h:]]]
    else:
        levels = [[entries[i:i + cap] for i in range(0, len(entries), cap)] or [[]]]
    while len(levels[-1]) > 1:
        up = [[(n[-1][0], None) for n in levels[-1][i:i + cap]]
              for i in range(0, len(levels[-1]), cap)]
        levels.append(up)
    levels.reverse()                                   # root first
    sizes = [[4 + osz * len(n) for n in lv] for lv in levels]
    offs, p = [], 0
    for lv in sizes:
        offs.append([])
        for s in lv:
            offs[-1].append(p); p += s
    out = bytearray()
    for li, lv in enumerate(levels):
        leaf = li == len(levels) - 1
        ci = 0
        for n in lv:
            out += struct.pack('>I', len(n))
            for k, tgt in n:
                if leaf:
                    rec = dict(zip(keys, k), NXKD=leaf_kd, NXFN=leaf_fn, NXST=tgt)
                else:
                    rec = dict(zip(keys, k), NXKD=node_kd, NXFN=node_fn, NXST=offs[li + 1][ci] // 2)
                    ci += 1
                out += encode_record(of, rec)
    return bytes(out), max(max(s) for s in sizes) // 2, len(levels[0][0])


def parse_btree(b, co, cat):
    """-> list of (keytuple, NXKD, NXFN, NXST) of all leaf entries, walking from the root."""
    pf, of = split_category(cat)
    keys = [f.app for f in of[:-3]]
    out = []

    def node(off):
        n = struct.unpack_from('>I', b, off)[0]; p = off + 4
        for _ in range(n):
            r, u = decode_record(of, b, p); p += u + (u & 1)
            k = tuple(r[x] for x in keys)
            if r['NXKD'] == 1:
                sub = node(co + r['NXST'] * 2)
                assert sub == k, 'upper key != last key of child'
            else:
                out.append((k, r['NXKD'], r['NXFN'], r['NXST']))
        return k
    node(co)
    return out


# ---------------------------------------------------------------- mesh numbers
def mesh_number(lat, lon, origin, level=MESH_LEVEL):
    """Search mesh number (11.9.1): basic mesh = 32 arc-sec, counted from the mesh-search
    volume's PID minimum `origin` (lat, lon); bits interleaved N-order, bit 0 = latitude.
    Rounded down to an integration-level mesh (4^level basic meshes)."""
    u = lambda d: int(round(d * 28800.0))             # P6 units (1/8 arc-sec); basic mesh = 256
    y = (u(lat) - u(origin[0])) // 256; x = (u(lon) - u(origin[1])) // 256
    n = 0
    for i in range(16):
        n |= ((y >> i) & 1) << (2 * i) | ((x >> i) & 1) << (2 * i + 1)
    return n & ~((1 << (2 * level)) - 1)


def mesh_cell(n):
    y = x = 0
    for i in range(16):
        y |= ((n >> (2 * i)) & 1) << i; x |= ((n >> (2 * i + 1)) & 1) << i
    return y, x


# ---------------------------------------------------------------- ARCSR
def build_arcsr(meshes, zone=1):
    """meshes: sorted [(SMEN, [(ARCD, rlxy6), ...])] -> ARCSRnnn.IDX bytes."""
    fname = 'IDX\\ARCSR%03d.IDX' % zone
    nm = b''.join(struct.pack('>I', a) + bytes(r) for _, L in meshes for a, r in L)
    nc, tab_off, p = b'', [], 0
    for _, L in meshes:
        tab_off.append(len(nc) // 2)
        nc += encode_record(NC_CAT[:1], {'SELN': 1}) + encode_record(
            NC_CAT[2:], {'CTGY': ARC_CTGY, 'CTG2': ARC_CTGY, 'FNST': p * 5, 'FNCT': len(L)})
        p += len(L)
    mrecs = b''.join(encode_record(ARC_MATCH, {'SMEN': s, 'SMEL': MESH_LEVEL, 'NXKD': 4, 'NXFN': 1,
                                               'NXST': tab_off[i]}) for i, (s, _) in enumerate(meshes))
    # category: byte trie on SMEN, most significant byte first.  A group of more than
    # ARC_SPLIT meshes gets its own table keyed on the next byte (NXKD 1), otherwise the
    # option points straight at its match records (NXKD 2).  Tables are laid out BFS.
    pf, of = split_category(ARC_CAT)
    tables = []                                        # (lo, hi, shift) over meshes

    def plan(lo, hi, shift):
        idx = len(tables); tables.append([lo, hi, shift, []])
        i = lo
        while i < hi:
            k = (meshes[i][0] >> shift) & 0xff
            j = i
            while j < hi and (meshes[j][0] >> shift) & 0xff == k:
                j += 1
            tables[idx][3].append([k, i, j, None])
            i = j
        return idx
    plan(0, len(meshes), 24)
    t = 0
    while t < len(tables):
        lo, hi, shift, opts = tables[t]
        for o in opts:
            if o[2] - o[1] > ARC_SPLIT and shift > 8:
                o[3] = plan(o[1], o[2], shift - 8)
        t += 1
    size = [10 + 10 * len(x[3]) for x in tables]
    toff = [sum(size[:i]) for i in range(len(tables))]
    cat = b''
    for lo, hi, shift, opts in tables:
        cat += encode_record(pf, {'FNST': lo * 5, 'FNCT': hi - lo, 'SELN': len(opts)})
        for k, i, j, sub in opts:
            if sub is None:
                cat += encode_record(of, {'KYME': k, 'NXKD': 2, 'NXFN': 1, 'NXST': i * 5, 'NXSZ': (j - i) * 5})
            else:
                cat += encode_record(of, {'KYME': k, 'NXKD': 1, 'NXFN': 1, 'NXST': toff[sub] // 2,
                                          'NXSZ': size[sub] // 2})
    root = cat[:size[0]]
    groups = tables[0][3]

    def nested(pos):
        return search_file('DFSR', 'SRNC', '', fname, pos,
                           {'catdef': build_dctf(NC_CAT), 'matchdef': build_dctf(NC_MATCH),
                            'catdata': nc, 'matchdata': nm},
                           parent=1, option=6, first=6, nfirst=1, recsz=5,
                           reccnt=sum(len(L) for _, L in meshes))
    out, _ = search_file('DFSM', 'SRME', 'MESH SEARCH', fname, 0,
                         {'catdef': build_dctf(ARC_CAT), 'matchdef': build_dctf(ARC_MATCH),
                          'catdata': cat, 'matchdata': mrecs}, nxt=nested,
                         parent=5, option=5, first=len(root) // 2, nfirst=len(groups), recsz=5,
                         reccnt=len(meshes))
    return out


def parse_arcsr(b):
    ff = dctr.FrameFile(b); d = ff.d
    mo, _ = ff.frame(68)
    m = [decode_record(ARC_MATCH, b, mo + 10 * i)[0] for i in range(d.word(76))]
    nf = dctr.FrameFile(b, base=ff.frame(88)[0])
    nco, _ = nf.frame(24); nmo, _ = nf.frame(68)
    out = []
    for x in m:
        assert (x['SMEL'], x['NXKD'], x['NXFN']) == (MESH_LEVEL, 4, 1)
        t = nco + x['NXST'] * 2
        assert struct.unpack_from('>H', b, t)[0] == 1
        c, _ = decode_record(NC_CAT[2:], b, t + 2)
        L = []
        for i in range(c['FNCT']):
            o = nmo + c['FNST'] * 2 + 10 * i
            L.append((struct.unpack_from('>I', b, o)[0], bytes(b[o + 4:o + 10])))
        out.append((x['SMEN'], L))
    return out


# ---------------------------------------------------------------- FMCDT
def build_fmcdt(names, fname='IDX\\FMCDT001.IDX'):
    """names: [(ARCD, name str)] sorted by ARCD -> FMCDT001.IDX bytes.  Every ARCD must be
    0x1e000000 + the SWS offset of its own name record (fmcdt_codes)."""
    data, offs, mx = linked(FMC_MATCH, [{'NAME': n} for _, n in names])
    bad = [(hex(a), n) for (a, n), o in zip(names, offs) if a != FMC_BASE + o]
    assert not bad, 'ARCD is not 0x1e000000 + its FMCDT record offset: %s' % bad[:5]
    cat, nmax, nroot = btree(FMC_CAT, [((a,), o) for (a, _), o in zip(names, offs)], leaf_kd=2)
    out, _ = search_file('DFM2', 'SRBT', 'AREA CODE DICTIONARY', fname, 0,
                         {'catdef': build_dctf(FMC_CAT), 'matchdef': build_dctf(FMC_MATCH),
                          'catdata': cat, 'matchdata': data},
                         kb1='ARCD', parent=2, option=5, first=nmax, nfirst=nroot,
                         recsz=mx, reccnt=len(names), next_null=0)   # disc: next addr 0, not -1
    return out


def parse_fmcdt(b):
    ff = dctr.FrameFile(b)
    co, _ = ff.frame(24); mo, _ = ff.frame(68)
    out = []
    for k, kd, fn, st in parse_btree(b, co, FMC_CAT):
        assert (kd, fn) == (2, 0)
        r, _ = decode_record(FMC_MATCH, b, mo + st * 2)
        out.append((k[0], r['NAME']))
    return out


# ---------------------------------------------------------------- ITSSR / ITSDT
def build_its(recs, zone=1, pinr_index=2):
    """recs: [(STID, SIDC, ARCD, rlxy6)] sorted by (STID, SIDC) with STID < SIDC.
    pinr_index: 1-based index of ITSDTnnn among INDEXDAT's POI-info records (word @80 of the
    SRBT detail; disc: 9 + zone; WA-only INDEXDAT from `dctr.py wa`: 2).
    -> (ITSSRnnn bytes, ITSDTnnn bytes)."""
    dt, offs, mx = linked(ITS_DT, [{'STID': s.to_bytes(4, 'big'), 'SIDC': c.to_bytes(4, 'big'),
                                    'ARCD': a, 'ZIPN': '', 'RLXY': bytes(r)} for s, c, a, r in recs])
    first = {}
    for (s, c, _, _), o in zip(recs, offs):
        first.setdefault((s, c), o)
    cat, nmax, nroot = btree(ITS_CAT, sorted(first.items()), leaf_kd=3)
    sr, _ = search_file('DFSR', 'SRBT', 'INTERSECTION', 'IDX\\ITSSR%03d.IDX' % zone, 0,
                        {'catdef': build_dctf(ITS_CAT), 'catdata': cat},
                        parent=2, option=7, first=nmax, nfirst=nroot, dflt=pinr_index)
    return sr, pinr_file('IDX\\ITSDT%03d.IDX' % zone, ITS_DT, dt, mx, len(recs))


def pinr_records(b, defn=None):
    ff = dctr.FrameFile(b)
    do, dsz = ff.frame(24)
    defn = defn or parse_dctf(b, ff.frame(16)[0])[0]
    out = {}
    if ff.d.word(32):
        for o, r in iter_records(defn, b, do, do + dsz):
            out[(o - do) // 2] = r
    return out


def parse_its(sr, dt):
    recs = pinr_records(dt, ITS_DT)
    ff = dctr.FrameFile(sr)
    leaves = parse_btree(sr, ff.frame(24)[0], ITS_CAT)
    out = [(int.from_bytes(r['STID'], 'big'), int.from_bytes(r['SIDC'], 'big'), r['ARCD'], bytes(r['RLXY']))
           for r in recs.values()]
    for k, kd, fn, st in leaves:
        r = recs[st]
        assert (kd, fn) == (3, 0) and (int.from_bytes(r['STID'], 'big'), int.from_bytes(r['SIDC'], 'big')) == k
    return out, leaves


# ---------------------------------------------------------------- FWYSR / FWYDT
def fwy_rotations(name):
    """the name, then one key per later word, where words are separated by ' ' or '-':
    key = name[i:] + ' ' + name[:i-1]  ('EAST-WEST ARTERIAL ROAD' -> 'WEST ARTERIAL ROAD EAST',
    'ARTERIAL ROAD EAST-WEST', 'ROAD EAST-WEST ARTERIAL')."""
    keys = [name]
    for i in range(1, len(name)):
        if name[i - 1] in ' -' and name[i] not in ' -':
            k = name[i:] + ' ' + name[:i - 1]
            if k not in keys:
                keys.append(k)
    return keys


def fwy_match_recs(names):
    """names: freeway primary names (any order) -> sorted match recs (KYCH, NAME, FGFZ, idx).
    One record per rotation; FGFZ = 0x80 for the primary | common-prefix length with the
    previous key of the same freeway in sorted order (0 for its first key)."""
    recs = []
    for i, n in enumerate(names):
        ks = sorted(fwy_rotations(n))
        for j, k in enumerate(ks):
            fz = lcp(k, ks[j - 1]) if j else 0
            recs.append((k, n, (0x80 if k == n else 0) | min(fz, 0x7f), i))
    recs.sort(key=lambda r: (r[0], r[3]))
    return recs


def _rp_fields(sefg):
    pf, of = split_category(RP_CAT)
    bits = [(sefg[j // 8] >> (j % 8)) & 1 for j in range(16)]
    return pf, [f for f, bt in zip(of, bits) if bt]


def build_fwy(fwys, zone=1, pinr_index=3):
    """fwys: [(primary name, [(KYCH, NAME, [items])...])] in primary-name order, where KYCH is
    KEY_ENTRANCE/KEY_EXIT and item = (name, rlxy6, dt) with dt = dict(ARCD, LKID(4 B), NAME,
    RLXY) -> (FWYSRnnn bytes, FWYDTnnn bytes).  Items keep the given order.
    pinr_index: 1-based index of FWYDTnnn among INDEXDAT's POI-info records (disc zone 1: 19;
    WA-only INDEXDAT from `dctr.py wa`: 3)."""
    fname = 'IDX\\FWYSR%03d.IDX' % zone
    pf, rootf = _rp_fields(RP_SEFG_ROOT)
    _, listf = _rp_fields(RP_SEFG_LIST)
    # FWYDT: all items, depth first
    dts = [it[2] for _, groups in fwys for _, _, items in groups for it in items]
    dtb, dto, dtmax = linked(FWY_DT, [{'RLXY': d['RLXY'], 'ARCD': d['ARCD'], 'LKID': d['LKID'],
                                       'NAME': d['NAME']} for d in dts])
    dtsz = [dto[i + 1] - dto[i] for i in range(len(dto) - 1)] + [len(dtb) // 2 - dto[-1]] if dto else []

    def table(sefg, fields, recs):
        blobs = encode_linked(fields, recs)
        lasto = 7 + sum(len(x) for x in blobs[:-1]) // 2
        head = encode_record(pf, {'SFTO': 7, 'SFBO': lasto, 'SEFG': list(sefg), 'SELN': len(recs)})
        return head + b''.join(blobs)

    cat, roots, k, optmax = b'', [], 0, 0
    for name, groups in fwys:
        # sizes of the list tables first (they follow the root)
        lists = []
        for kych, gname, items in groups:
            recs = []
            for it in items:
                recs.append({'NAME': it[0], 'RLXY': bytes(it[1]), 'NXKD': 3, 'NXFN': 0,
                             'NXST': dto[k], 'NXSZ': dtsz[k]}); k += 1
            lists.append(table(RP_SEFG_LIST, listf, recs))
            optmax = max([optmax] + [len(x) // 2 for x in encode_linked(listf, recs)])
        root_recs = [{'KYCH': kych, 'NAME': gname, 'NXKD': 1, 'NXFN': 0, 'NXST': 0, 'NXSZ': len(t) // 2}
                     for (kych, gname, _), t in zip(groups, lists)]
        rlen = len(table(RP_SEFG_ROOT, rootf, root_recs))
        p = len(cat) // 2 + rlen // 2
        for r, t in zip(root_recs, lists):
            r['NXST'] = p; p += len(t) // 2
        root = table(RP_SEFG_ROOT, rootf, root_recs)
        optmax = max([optmax] + [len(x) // 2 for x in encode_linked(rootf, root_recs)])
        roots.append((len(cat) // 2, len(root) // 2, len(root_recs)))
        cat += root + b''.join(lists)
    # main keyboard search over names + rotations
    mrecs = fwy_match_recs([n for n, _ in fwys])
    md, moff, mmax = linked(FW_MATCH, [{'FGFZ': fz, 'KYCH': kk, 'NAME': nn, 'NXKD': 4, 'NXFN': 1,
                                        'NXST': roots[i][0]} for kk, nn, fz, i in mrecs])
    from sad_write import build_tree
    kc, _, rsz, rn = build_tree([r[0] for r in mrecs], [r[3] for r in mrecs], moff, catdef=FW_CAT)

    def nested(pos):
        return search_file('DFSR', 'SRRP', 'FREE WAY/RAMP', fname, pos,
                           {'catdef': build_dctf(RP_CAT), 'catdata': cat},
                           kb1='NORM', kb2='KBPL', parent=7, option=optmax,
                           first=roots[0][1] if roots else 0, nfirst=roots[0][2] if roots else 0,
                           dflt=pinr_index)
    sr, _ = search_file('DFSR', 'SRFW', 'FREE WAY', fname, 0,
                        {'catdef': build_dctf(FW_CAT), 'matchdef': build_dctf(FW_MATCH),
                         'catdata': kc, 'matchdata': md}, nxt=nested,
                        kb1='KBA2', kb2='KBA2', parent=7, option=4, first=rsz, nfirst=rn,
                        recsz=mmax, reccnt=len(mrecs), dflt=pinr_index)
    dt = pinr_file('IDX\\FWYDT%03d.IDX' % zone, FWY_DT, dtb, dtmax, len(dts))
    return sr, dt


def parse_fwy(sr, dt):
    """-> (fwys model as build_fwy takes it, main match recs)"""
    dts = pinr_records(dt, FWY_DT)
    ff = dctr.FrameFile(sr)
    mo, msz = ff.frame(68)
    mrecs = [r for _, r in iter_records(FW_MATCH, sr, mo, mo + msz)]
    nf = dctr.FrameFile(sr, base=ff.frame(88)[0])
    nco, _ = nf.frame(24)

    def table(off):
        par, u = decode_record(split_category(RP_CAT)[0], sr, nco + off * 2)
        _, flds = _rp_fields(par['SEFG'])
        ch, p = [], nco + (off + par['SFTO']) * 2
        while True:
            c, u = decode_record(flds, sr, p); ch.append(c)
            if not c['NFRL']:
                break
            p += c['NFRL'] * 2
        assert len(ch) == par['SELN']
        return ch
    fwys = []
    for r in mrecs:
        if not r['FGFZ'] & 0x80:
            continue
        groups = []
        for g in table(r['NXST']):
            assert g['NXKD'] == 1
            items = []
            for c in table(g['NXST']):
                assert c['NXKD'] == 3
                d = dts[c['NXST']]
                assert set(d) == {'BFRL', 'NFRL', 'RLXY', 'STFG', 'ARCD', 'LKID', 'NAME'}, d.keys()
                items.append((c['NAME'], c['RLXY'], {k: d[k] for k in ('RLXY', 'ARCD', 'LKID', 'NAME')}))
            groups.append((g['KYCH'], g['NAME'], items))
        fwys.append((r.get('NAME') or r['KYCH'], groups))
    return fwys, mrecs


# ---------------------------------------------------------------- selftest / check
def _cmp(what, mine, disc):
    if mine == disc:
        print('  %-9s rebuild == disc  (%d B)  IDENTICAL' % (what, len(disc)))
        return True
    n = min(len(mine), len(disc))
    i = next((j for j in range(n) if mine[j] != disc[j]), n)
    print('  %-9s DIFFERS: mine %d B, disc %d B, first diff at 0x%x' % (what, len(mine), len(disc), i))
    return False


def selftest(idx, zones=(1,)):
    ok = True
    rd = lambda n: open(os.path.join(idx, n), 'rb').read()
    pinr = {}                                          # (kind, zone) -> 1-based POI-info index
    for i, r in enumerate(dctr.IndexDat.parse(rd(os.path.join('..', 'INDEXDAT.KWI'))).pois):
        pinr[(r.filename[4:9], int(r.filename[9:12]))] = i + 1
    b = rd('FMCDT001.IDX'); names = parse_fmcdt(b)
    print('FMCDT001: %d names' % len(names))
    ok &= _cmp('FMCDT001', build_fmcdt(names), b)
    for z in zones:
        p = 'ARCSR%03d.IDX' % z
        if os.path.exists(os.path.join(idx, p)):
            b = rd(p); m = parse_arcsr(b)
            print('%s: %d meshes, %d localities' % (p, len(m), sum(len(L) for _, L in m)))
            ok &= _cmp(p[:8], build_arcsr(m, z), b)
            o = dctr.IndexDat.parse(rd(os.path.join('..', 'INDEXDAT.KWI'))).volumes[5]
            if o is not None:                          # FMNC volume = mesh-number origin
                org = dctr.pid_decode(o.min)
                inside = sum(mesh_number(*p6_decode(r), org) == s for s, L in m for _, r in L)
                srt = sum([x for x in L] == sorted(L, key=lambda x: mesh_number(*p6_decode(x[1]), org, 2))
                          for _, L in m)
                print('  mesh_number(origin %.4f,%.4f): %d/%d points in own mesh, %d/%d meshes in '
                      'level-2 Morton order' % (org + (inside, sum(len(L) for _, L in m), srt, len(m))))
                ok &= inside == sum(len(L) for _, L in m)
        p, q = 'ITSSR%03d.IDX' % z, 'ITSDT%03d.IDX' % z
        if os.path.exists(os.path.join(idx, p)):
            sr, dt = rd(p), rd(q); recs, leaves = parse_its(sr, dt)
            print('%s: %d records, %d keys' % (q, len(recs), len(leaves)))
            s2, d2 = build_its(recs, z, pinr[('ITSDT', z)])
            ok &= _cmp(p[:8], s2, sr); ok &= _cmp(q[:8], d2, dt)
        p, q = 'FWYSR%03d.IDX' % z, 'FWYDT%03d.IDX' % z
        if os.path.exists(os.path.join(idx, p)):
            sr, dt = rd(p), rd(q); fwys, mrecs = parse_fwy(sr, dt)
            mine = fwy_match_recs([n for n, _ in fwys])
            print('%s: %d freeways, %d ramps; match-rec rule (rotations+FGFZ) == disc: %s' % (
                p, len(fwys), sum(len(i) for _, g in fwys for _, _, i in g),
                [(r[0], r[1], r[2]) for r in mine] == [(r['KYCH'], r.get('NAME', r['KYCH']), r['FGFZ']) for r in mrecs]))
            s2, d2 = build_fwy(fwys, z, pinr[('FWYDT', z)])
            ok &= _cmp(p[:8], s2, sr); ok &= _cmp(q[:8], d2, dt)
    print('SELFTEST', 'PASS' if ok else 'FAIL')
    return ok


if __name__ == '__main__':
    if sys.argv[1] == 'selftest':
        zs = [int(x) for x in sys.argv[3].split(',')] if len(sys.argv) > 3 else [1]
        sys.exit(0 if selftest(sys.argv[2], zs) else 1)
    elif sys.argv[1] == 'check':
        import minor_osm
        sys.exit(0 if minor_osm.check(sys.argv[2], int(sys.argv[3]) if len(sys.argv) > 3 else 1) else 1)
    else:
        print(__doc__)
