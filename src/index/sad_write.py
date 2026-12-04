#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.13"
# dependencies = ["numpy==2.5.3", "protobuf==7.36.2"]
# ///
"""Writer for street-address search files of one zone:
   SADSRnnn.IDX (DFSR: SRMX street search + SRHA city search, per-city
   street search, SRT1 address ranges) and SADDTnnn.IDX (PINR/DPOI points),
   plus a single-zone ZNSADSRC.IDX.

usage:
  python3 sad_write.py build ADDR.csv OUTDIR [--zone 1] [--streets streets.csv]
         [--localities localities.csv] [--bbox W,S,E,N] [--span 30] [--lkid-null 0]
  python3 sad_write.py selftest SADSR.IDX SADDT.IDX   # byte round-trip of disc records
CSV columns used: street_name, street_type, street_suffix, locality_name,
  number_first, number_last, lat, lon  (G-NAF extract from src/opendata/gnaf_extract.py)
  optional: lkid (road link id; else --lkid-null value is written)
See SAD_FORMAT.md.
"""
import os, sys, pathlib  # noqa: E401  kiwi-tools path bootstrap: makes every src/<area>/ importable, sets KIWI_WORK
_REPO = next(p for p in pathlib.Path(__file__).resolve().parents if (p / "pyproject.toml").is_file())
sys.path[:0] = [str(d) for d in sorted((_REPO / "src").iterdir()) if d.is_dir() and str(d) not in sys.path]
os.environ.setdefault("KIWI_WORK", str(_REPO.parent))  # work folder: inputs and outputs live outside the repo
import sys, os, csv, math, struct, unicodedata, argparse, time
from collections import defaultdict
from dctr_sad import (Field, build_dctf, encode_record, encode_linked, p6_encode,
                      parse_dctf, decode_record, iter_records, decode_category, split_category)
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'opendata'))
from detnum import dist_mm, mean_ll  # noqa: E402

F = Field.make
# ---- definition frames, identical to the AU 2.30 disc (checked by selftest)
CAT_DEF = [F('FNST', 'OFST', 'LG'), F('FNCT', 'NORM', 'UL'), F('FNLT', 'NORM', 'UL'),
           F('SELN', 'NORM', 'UB'), F('DCSF', 'REAL', '\0\0', 0, 3), F('KYCH', 'NORM', 'UB'),
           F('NEXT', 'OFST', 'LG'), F('NTSZ', 'NORM', 'UW')]
STREET_DEF = [F('BFRL', 'FDRL', 'UB'), F('NFRL', 'FDRL', 'UB'), F('FGFZ', 'NORM', 'UB'),
              F('STFG', 'NORM', 'UB', 3), F('STID', 'NORM', 'UL'), F('NXKD', 'NORM', 'UH'),
              F('NXFN', 'NORM', 'UH'), F('NXST', 'OFST', 'LG'), F('NXCT', 'NORM', 'UL'),
              F('KYCH', 'VRBL', 'CH', 'UB', 'CMCH'), F('LGNO', 'NORM', 'UB'),
              F('NAME', 'VRBL', 'CH', 'UB', 'CMCH'), F('RPLV', 'NORM', 'UB'), F('RPAT', 'NORM', 'BF', 8),
              F('RPCN', 'NORM', 'UL'), F('RPLN', 'NORM', 'UL'), F('RPST', 'FDRL', 'LG'),
              F('RPSO', 'FDRL', 'LG'), F('RPNK', 'NORM', 'UH'), F('RPNF', 'NORM', 'UH'),
              F('RPNS', 'OFST', 'LG'), F('RPNC', 'NORM', 'UL')]
CITY_DEF = [F('BFRL', 'FDRL', 'UB'), F('NFRL', 'FDRL', 'UB'), F('MXSG', 'ACTN', 'SG'),
            F('MXKY', 'ACTN', 'UL'), F('FGFZ', 'NORM', 'UB'), F('KYCH', 'VRBL', 'CH', 'UB', 'CMCH'),
            F('STFG', 'NORM', 'UB'), F('NXKD', 'NORM', 'UH'), F('NXFN', 'NORM', 'UH'),
            F('NXST', 'OFST', 'LG'), F('LGNO', 'NORM', 'UB'), F('NAME', 'VRBL', 'CH', 'UB', 'CMCH'),
            F('RLXY', 'VRBL', 'BT', 'UH', 'CMP6')]
RANGE_DEF = [F('BFRL', 'FDRL', 'UB'), F('NFRL', 'FDRL', 'UB'), F('POIO', 'OFST', 'LG'),
             F('POIC', 'NORM', 'UW'), F('FGSA', 'NORM', 'UB'), F('STAD', 'VRBL', 'BT', 'UH', 'CMST'),
             F('ARCD', 'VRBL', 'UL', 'UB'), F('STFG', 'NORM', 'UB'),
             F('ZIPN', 'VRBL', 'CH', 'UB', 'CMCH'), F('PRFX', 'VRBL', 'CH', 'UB', 'CMCH')]
POINT_DEF = [F('BFRL', 'FDRL', 'UB'), F('NFRL', 'FDRL', 'UB'), F('FGSA', 'NORM', 'UB'),
             F('STAD', 'VRBL', 'BT', 'UH', 'CMST'), F('RLXY', 'VRBL', 'BT', 'UH', 'CMP6'),
             F('LKID', 'VRBL', 'BT', 'UH', 'CMUL')]
ZONE_DEF = [F('SELN', 'NORM', 'LG'), F('DCSF', 'REAL', '\0\0', 0, 6), F('SZCD', 'NORM', 'UL'),
            F('DCFN', 'NORM', 'UB'), F('NXKD', 'NORM', 'UH'), F('NXFN', 'NORM', 'UH'),
            F('NXST', 'OFST', 'LG'), F('NXFM', 'NORM', 'CH', 16)]

NONE_STAD = b'\xff' * 8
LKID_DROP = -1                # lkid marker: --lkid-split says this record carries no link id
SPLIT_THRESHOLD = 1024        # keyboard tree: split node while > this many matches
ARCD_BASE = 0x1e000000        # disc: 0x1e000000 | alphabetical locality serial
SUFFIX = {'N': 'NORTH', 'S': 'SOUTH', 'E': 'EAST', 'W': 'WEST', 'NE': 'NORTH EAST',
          'NW': 'NORTH WEST', 'SE': 'SOUTH EAST', 'SW': 'SOUTH WEST', 'CN': 'CENTRAL',
          'EX': 'EXTENSION', 'LR': 'LOWER', 'UP': 'UPPER', 'ML': 'MALL', 'OP': 'OVERPASS'}


def asc(s):
    s = unicodedata.normalize('NFKD', s or '').encode('ascii', 'ignore').decode()
    return ' '.join(s.upper().replace('\t', ' ').split())


# ---------------- frame builders ----------------
def ml(label):
    """representation-item character info list, 9 language slots (as disc)."""
    s = label.encode('latin1')
    s += b'\0' * (len(s) & 1)
    n = len(s) // 2
    return struct.pack('>H', 1 + 9 + 1 + n) + struct.pack('>H', 10) * 9 + struct.pack('>H', n) + s


def fnme_entry(off_bytes, fname):
    nm = fname.encode().ljust(16, b'\0')
    return struct.pack('>IH', off_bytes // 2, len(nm) // 2) + nm


def srsz(sig, kbd, label, fname, frames, parent=0, option=0, first=(0, 0, 0xffffffff),
         rec_size=0, rec_count=0, default_poi=0):
    """Detailed search information record (sec 11.A.2.2.1.2).  frames: dict
    name -> (byte offset in file, size bytes) for catdef/catdata/matchdef/
    matchdata/next (missing = absent: size 0, addr 0xffffffff)."""
    lab = ml(label)
    entries = b''
    addr = {}
    base = 92 + len(lab)
    for k in ('catdef', 'catdata', 'matchdef', 'matchdata', 'next'):
        if k in frames:
            addr[k] = (base + len(entries)) // 2
            entries += fnme_entry(frames[k][0], fname)

    def sa(k):
        return (frames[k][1] // 2, addr[k]) if k in frames else (0, 0xffffffff)
    kb = kbd.encode() if kbd else bytes(4)
    body = sig.encode() + struct.pack('>II', 0, 0xffffffff)
    body += struct.pack('>II', *sa('catdef')) + struct.pack('>II', *sa('catdata')) + kb
    body += struct.pack('>IIIII', parent, option, first[0], first[1], first[2]) + kb
    body += struct.pack('>II', *sa('matchdef')) + struct.pack('>II', *sa('matchdata'))
    body += struct.pack('>III', rec_size, rec_count, default_poi) + struct.pack('>II', *sa('next'))
    assert len(body) == 92
    return body + lab + entries


def dfsr(sig, recs):
    sz = max(len(r) for r in recs)
    recs = [r.ljust(sz, b'\0') for r in recs]
    return sig.encode() + struct.pack('>III', len(recs), sz // 2, 8) + b''.join(recs)


def srsz_len(label, nframes):
    return 92 + len(ml(label)) + 22 * nframes


def build_tree(keys, stids, moff, lo=0, hi=None, thr=SPLIT_THRESHOLD, base=0, catdef=CAT_DEF):
    """Keyboard category tree over keys[lo:hi] (sorted).  moff[i] = SWS offset
    of match record i in its matching data frame.  Tables are laid out BFS
    from byte offset `base` of the category data frame.
    -> (bytes, root SWS offset, root size SWS, root option count)"""
    if hi is None:
        hi = len(keys)
    par_f, opt_f = split_category(catdef)
    nodes = []
    queue = [(lo, hi, 0)]
    qi = 0
    while qi < len(queue):
        a, b, d = queue[qi]
        qi += 1
        ch = []
        if b - a > thr and any(len(keys[i]) > d for i in range(a, b)):
            i = a
            while i < b and len(keys[i]) <= d:
                i += 1
            while i < b:
                c = keys[i][d]
                j = i
                while j < b and keys[j][d] == c:
                    j += 1
                ch.append((c, len(queue)))
                queue.append((i, j, d + 1))
                i = j
        nodes.append((a, b, d, ch))
    sizes = [14 + 8 * len(n[3]) for n in nodes]
    offs, p = [], base
    for s in sizes:
        offs.append(p)
        p += s
    out = bytearray()
    for (a, b, d, ch), sz in zip(nodes, sizes):
        par = {'FNST': moff[a] if a < len(moff) else 0, 'FNCT': b - a,
               'FNLT': len(set(stids[a:b])), 'SELN': len(ch)}
        rec = encode_record(par_f, par)
        for c, idx in ch:
            rec += encode_record(opt_f, {'KYCH': ord(c), 'NEXT': offs[idx] // 2,
                                         'NTSZ': sizes[idx] // 2})
        assert len(rec) == sz, (len(rec), sz)
        out += rec
    return bytes(out), base // 2, sizes[0] // 2, len(nodes[0][3])


def link(fields, recs):
    """encode FDRL-linked records; the last one has NFRL 0 (end of list).
    -> (bytes, SWS offset of each record, max record SWS)"""
    blobs = encode_linked(fields, recs)
    offs, p = [], 0
    for b in blobs:
        offs.append(p // 2)
        p += len(b)
    mx = max((len(b) for b in blobs), default=2) // 2
    return b''.join(blobs), offs, mx


def lcp(a, b):
    n = 0
    for x, y in zip(a, b):
        if x != y:
            break
        n += 1
    return n


def rotations(name):
    """search keys of a street name: the name, then one key per later word start, where
    words are separated by ' ' or '-': key = name[i:] + ' ' + name[:i-1]
    (disc: 'MILL NO 1 ROAD' -> '1 ROAD MILL NO', 'EAST-WEST ROAD' -> 'WEST ROAD EAST').
    Same rule as minor_write.fwy_rotations; matches 47,244 of 47,262 disc SAD names."""
    keys = [name]
    for i in range(1, len(name)):
        if name[i - 1] in ' -' and name[i] not in ' -':
            k = name[i:] + ' ' + name[:i - 1]
            if k not in keys:
                keys.append(k)
    return keys


def rotation_keys(name):
    """[(KYCH, FGFZ)] of one street name: the keys in sorted order, FGFZ = 0x80 for the
    primary (KYCH == name) | common-prefix length with the previous key of the same name
    in sorted order (0 for the first)."""
    ks = sorted(rotations(name))
    return [(k, (0x80 if k == name else 0) | min(lcp(k, ks[j - 1]) if j else 0, 0x7f))
            for j, k in enumerate(ks)]


def dist_m(a, b):
    """integer mm between (lat, lon) points (detnum metric; no libm)."""
    return dist_mm(a, b)


def street_full(r):
    sfx = r.get('street_suffix', '') or ''
    return asc(' '.join(x for x in (r['street_name'], r['street_type'], SUFFIX.get(sfx, sfx)) if x))


# ---------------- data model ----------------
def load(args):
    bbox = [float(x) for x in args.bbox.split(',')] if args.bbox else None

    def inside(lat, lon):
        return not bbox or (bbox[0] <= lon <= bbox[2] and bbox[1] <= lat <= bbox[3])
    nums = defaultdict(lambda: defaultdict(list))   # (street, loc) -> number -> [(lat,lon,last)]
    t = time.time()
    with open(args.csv, newline='') as f:
        for r in csv.DictReader(f):
            try:
                lat, lon = float(r['lat']), float(r['lon'])
                n1 = int(r['number_first'])
            except ValueError:
                continue
            if not inside(lat, lon):
                continue
            st, loc = street_full(r), asc(r['locality_name'])
            if not st or not loc:
                continue
            try:
                n2 = int(r['number_last']) if r.get('number_last') else n1
            except ValueError:
                n2 = n1
            lk = r.get('lkid') or r.get('link_id') or None   # optional: road link id (link_snap.py)
            sd = (r.get('side') or None) if getattr(args, 'side', False) else None
            lk = int(lk, 0) if lk else None
            if drop_lkid(args, r):
                lk = LKID_DROP
            nums[(st, loc)][n1].append((lat, lon, max(n1, n2), lk, sd))
    print('addresses read %.0fs: %d street/locality pairs' % (time.time() - t, len(nums)))
    nonum = {}
    if args.streets and os.path.exists(args.streets):
        with open(args.streets, newline='') as f:
            for r in csv.DictReader(f):
                try:
                    lat, lon = float(r['lat']), float(r['lon'])
                except ValueError:
                    continue
                if not inside(lat, lon):
                    continue
                st, loc = street_full(r), asc(r['locality_name'])
                if st and loc and (st, loc) not in nums:
                    lk = r.get('lkid') or r.get('link_id') or None
                    nonum[(st, loc)] = (lat, lon, LKID_DROP if drop_lkid(args, r) else
                                        int(lk, 0) if lk else None)
    locc = {}
    if args.localities and os.path.exists(args.localities):
        with open(args.localities, newline='') as f:
            for r in csv.DictReader(f):
                try:
                    locc[asc(r['locality_name'])] = (float(r['lat']), float(r['lon']))
                except ValueError:
                    pass
    return nums, nonum, locc


def drop_lkid(args, r):
    """--lkid-split postcode-parity: records whose postcode is odd carry no link id."""
    if getattr(args, 'lkid_split', None) != 'postcode-parity':
        return False
    pc = (r.get('postcode') or '').strip()
    return pc.isdigit() and int(pc) % 2 == 1


def lkid_bytes(lk, null, absent):
    """SADDT LKID value: real id, null (no link found) or the --lkid-split 'absent' value.
    SADDT has no STFG, so LKID cannot be left out per record: absent = the null value
    (4 zero bytes) or, with --sad-lkid-absent empty, a zero-length VRBL."""
    if lk == LKID_DROP:
        return absent
    return lk.to_bytes(4, 'big') if lk is not None else null


def segment(items, span):
    """items: sorted [(n, last, lat, lon, lkid)] of one parity -> points
    [(first, last, lat, lon, lkid)]: a point covers following numbers while they
    lie within `span` metres of its (first number's) coordinate."""
    pts, cur = [], None
    for n, last, lat, lon, lk in items:
        if cur and dist_m((cur[2], cur[3]), (lat, lon)) <= span * 1000 and n - cur[1] <= 20:
            cur[1] = max(cur[1], last)
        else:
            if cur:
                pts.append(tuple(cur))
            cur = [n, last, lat, lon, lk]
    if cur:
        pts.append(tuple(cur))
    return pts


def side_flag(n, side):
    """FGSA bit of house number n: side A = left of the link's digitizing direction
    (link_snap side 'L'), B = right.  1 odd/A, 2 even/A, 4 odd/B, 8 even/B.  Without a
    side: odd -> A, even -> B (as Smart St on the disc, where odd numbers lie on L)."""
    odd = n % 2 == 1
    if side == 'L':
        return 0x01 if odd else 0x02
    if side == 'R':
        return 0x04 if odd else 0x08
    return 0x01 if odd else 0x08


class PointRecs:
    """SADDT points kept as compact tuples (FGSA, STAD, RLXY, LKID, dropped); iterating
    yields the record dicts the encoder takes (memory: no dict per point)."""
    def __init__(self, pts):
        self.pts = pts

    def __len__(self):
        return len(self.pts)

    def __iter__(self):
        for p in self.pts:
            yield {'FGSA': p[0], 'STAD': p[1], 'RLXY': p[2], 'LKID': p[3]}


def build_points(nums, nonum, streets, loc_arcd, span, lkid, absent=None):
    """-> points (SADDT recs), ranges (SRT1 recs, POIO = point index),
    rng_index {(street, loc): (first range idx, n)}, loc_pts"""
    groups = defaultdict(set)
    for s, l in list(nums) + list(nonum):
        groups[s].add(l)
    points, ranges, rng_index, loc_pts = [], [], {}, defaultdict(list)
    for s in streets:
        for l in sorted(groups[s], key=lambda x: loc_arcd[x]):
            first_r = len(ranges)
            if (s, l) in nums:
                items = []
                for n, lst in nums.pop((s, l)).items():     # consumed: frees memory as we go
                    lat, lon = mean_ll(lst)          # exact integer 1e-7 deg mean
                    lks = [x[3] for x in lst if x[3] is not None]
                    sds = [x[4] for x in lst if x[4]]
                    sd = max(sorted(set(sds)), key=sds.count) if sds else None
                    items.append((n, max(x[2] for x in lst), lat, lon, lks[0] if lks else None,
                                  side_flag(n, sd)))
                    loc_pts[l].append((lat, lon))
                items.sort()
                rgs = []
                for flag in (0x01, 0x02, 0x04, 0x08):     # one range per side/parity run
                    sel = [it[:5] for it in items if it[5] == flag]
                    if sel:
                        rgs.append((flag, segment(sel, span)))
                big = max(range(len(rgs)), key=lambda i: len(rgs[i][1]))
                for ri, (flag, pts) in enumerate(rgs):
                    rep = len(pts) // 2 if ri == big else -1     # FGSA 0x80: representative point
                    poio, fl_or = len(points), 0
                    for pi, (a, b, lat, lon, lk) in enumerate(pts):
                        fg = flag | (0x80 if pi == rep else 0)
                        fl_or |= fg
                        points.append((fg, struct.pack('>II', a, b), p6_encode(lat, lon),
                                       lkid_bytes(lk, lkid, absent), lk == LKID_DROP))
                    ranges.append({'POIO': poio, 'POIC': len(pts), 'FGSA': fl_or,
                                   'STAD': struct.pack('>II', pts[0][0], max(p[1] for p in pts)),
                                   'ARCD': [loc_arcd[l]]})
            else:
                lat, lon, lk = nonum[(s, l)]
                loc_pts[l].append((lat, lon))
                ranges.append({'POIO': len(points), 'POIC': 1, 'FGSA': 0x80, 'STAD': NONE_STAD,
                               'ARCD': [loc_arcd[l]]})
                points.append((0x80, NONE_STAD, p6_encode(lat, lon), lkid_bytes(lk, lkid, absent),
                               lk == LKID_DROP))
            rng_index[(s, l)] = (first_r, len(ranges) - first_r)
    return points, ranges, rng_index, loc_pts, groups


def street_recs(pairs, stid, rg_offs):
    """pairs: [(street, first range idx, n ranges)] -> sorted SRMX match recs"""
    recs = []
    for s, r0, rc in pairs:
        for k, fz in rotation_keys(s):
            rec = {'FGFZ': fz, 'STID': stid[s],
                   'NXKD': 5, 'NXFN': 1, 'NXST': rg_offs[r0], 'NXCT': rc, 'KYCH': k}
            if k != s:
                rec['NAME'] = s
            recs.append(rec)
    recs.sort(key=lambda r: (r['KYCH'], r['STID']))
    return recs


class Layout:
    """sequential file layout with placeholders of known length."""

    def __init__(self):
        self.items, self.pos = [], 0

    def add(self, name, blob=None, length=None):
        n = len(blob) if blob is not None else length
        self.items.append([name, self.pos, blob, n])
        self.pos += n
        return (self.items[-1][1], n)

    def fill(self, name, blob):
        for it in self.items:
            if it[0] == name:
                assert len(blob) == it[3], (name, len(blob), it[3])
                it[2] = blob

    def bytes(self):
        return b''.join(it[2] for it in self.items)


def assign_ids(nums, nonum, state=None):
    """The ID spaces shared by SAD, ITS, FMCDT, ARCSR and FWY (see MINOR_FORMAT.md):
    ARCD = ARCD_BASE + serial of the locality name in sorted order, STID = serial of
    the full street name (one ID per name, all localities) in sorted order."""
    locs = sorted({l for _, l in nums} | {l for _, l in nonum})
    from minor_write import fmcdt_codes          # lazy: minor_write imports this module
    full = {l: '%s, %s' % (l, state) if state else l for l in locs}    # the FMCDT name
    codes = fmcdt_codes(full.values())
    loc_arcd = {l: codes[full[l]] for l in locs}
    streets = sorted({s for s, _ in nums} | {s for s, _ in nonum})
    stid = {s: i + 1 for i, s in enumerate(streets)}
    return locs, loc_arcd, streets, stid


def write_ids(path, loc_arcd, stid):
    """kind<TAB>id<TAB>name, read back by minor_write.read_ids()."""
    with open(path, 'w') as f:
        for l, a in sorted(loc_arcd.items(), key=lambda x: x[1]):
            f.write('ARCD\t0x%08x\t%s\n' % (a, l))
        for s, i in sorted(stid.items(), key=lambda x: x[1]):
            f.write('STID\t%d\t%s\n' % (i, s))


def build(args):
    if args.cmd == 'ids':                   # only the ID assignment, no index files
        nums, nonum, _ = load(args)
        os.makedirs(args.out, exist_ok=True)
        _, loc_arcd, _, stid = assign_ids(nums, nonum, args.state)
        write_ids(os.path.join(args.out, 'sad_ids.tsv'), loc_arcd, stid)
        print('wrote %s: %d localities, %d streets' % (os.path.join(args.out, 'sad_ids.tsv'), len(loc_arcd), len(stid)))
        return
    nums, nonum, locc = load(args)
    zone = args.zone
    fsr = 'IDX\\SADSR%03d.IDX' % zone
    lkid = int(args.lkid_null, 0).to_bytes(4, 'big')
    if getattr(args, 'ids', None):
        # national ID spaces (build_idx.py): ARCD/STID from the whole-set assignment
        nat_arcd, nat_stid = args.ids
        locs = sorted({l for _, l in nums} | {l for _, l in nonum})
        streets = sorted({s for s, _ in nums} | {s for s, _ in nonum})
        loc_arcd = {l: nat_arcd[l] for l in locs}
        stid = {s: nat_stid[s] for s in streets}
    else:
        locs, loc_arcd, streets, stid = assign_ids(nums, nonum, args.state)
    os.makedirs(args.out, exist_ok=True)
    write_ids(os.path.join(args.out, 'sad_ids.tsv'), loc_arcd, stid)
    absent = b'' if getattr(args, 'sad_lkid_absent', 'zero') == 'empty' else lkid
    points, ranges, rng_index, loc_pts, groups = build_points(nums, nonum, streets, loc_arcd,
                                                              args.span, lkid, absent)
    if getattr(args, 'lkid_split', None):
        args.lkid_stats = dict(points=len(points), kept=sum(1 for p in points if len(p[3]) == 4
                                                            and p[3] != lkid),
                               dropped=sum(1 for p in points if p[4]))
    del nums
    pt_data, pt_offs, pt_max = link(POINT_DEF, PointRecs(points))
    n_points = len(points)
    del points
    for r in ranges:
        r['POIO'] = pt_offs[r['POIO']]
    del pt_offs
    rg_data, rg_offs, rg_max = link(RANGE_DEF, ranges)
    n_ranges = len(ranges)
    del ranges
    print('streets %d localities %d ranges %d points %d' % (len(streets), len(locs), n_ranges, n_points))
    # main street search
    main_pairs = []
    for s in streets:
        ls = sorted(groups[s], key=lambda x: loc_arcd[x])
        main_pairs.append((s, rng_index[(s, ls[0])][0], sum(rng_index[(s, l)][1] for l in ls)))
    srecs = street_recs(main_pairs, stid, rg_offs)
    sm_data, sm_offs, sm_max = link(STREET_DEF, srecs)
    sc = build_tree([r['KYCH'] for r in srecs], [r['STID'] for r in srecs], sm_offs)
    # per-city street search
    by_loc = defaultdict(list)
    for (s, l), (r0, rc) in rng_index.items():
        by_loc[l].append((s, r0, rc))
    pc_recs, span = [], {}
    for l in locs:
        a = len(pc_recs)
        pc_recs += street_recs(sorted(by_loc[l]), stid, rg_offs)
        span[l] = (a, len(pc_recs))
    # each city's list is a separate FDRL chain (last NFRL 0), as on disc
    pc_data, pc_offs, pc_max = b'', [], 0
    for l in locs:
        a, b = span[l]
        blob, offs, mx = link(STREET_DEF, pc_recs[a:b])
        pc_offs += [o + len(pc_data) // 2 for o in offs]
        pc_data += blob
        pc_max = max(pc_max, mx)
    keys, ids = [r['KYCH'] for r in pc_recs], [r['STID'] for r in pc_recs]
    pc_cat, city_root, pc_first = bytearray(), {}, None
    for l in locs:
        blob, root, size, _ = build_tree(keys, ids, pc_offs, span[l][0], span[l][1], base=len(pc_cat))
        pc_cat += blob
        city_root[l] = root
        pc_first = pc_first or size
    # city search
    crecs = []
    for l in locs:
        pts = loc_pts[l]
        c = locc.get(l) or mean_ll(pts)
        crecs.append({'MXSG': 0x41524344, 'MXKY': loc_arcd[l], 'FGFZ': 0x80,      # MXSG = 'ARCD'
                      'KYCH': '%s, %s' % (l, args.state) if args.state else l, 'NXKD': 4, 'NXFN': 1,
                      'NXST': city_root[l], 'RLXY': p6_encode(*c)})
    crecs.sort(key=lambda r: r['KYCH'])
    cm_data, cm_offs, cm_max = link(CITY_DEF, crecs)
    cc = build_tree([r['KYCH'] for r in crecs], [r['MXKY'] for r in crecs], cm_offs)
    # ---- assemble SADSR
    L = ('STREET ADDRESS', 'CITY', 'STREET ADDRESS / CITY', 'ADDRESS RANGE')
    cat_d, st_d, ci_d, rg_d = (build_dctf(x) for x in (CAT_DEF, STREET_DEF, CITY_DEF, RANGE_DEF))
    lay = Layout()
    lay.add('main', length=16 + 2 * max(srsz_len(L[0], 5), srsz_len(L[1], 5)))
    fr = {}
    for pfx, (d, cat, mat) in (('s', (st_d, sc[0], sm_data)), ('c', (ci_d, cc[0], cm_data))):
        fr[pfx + 'catdef'] = lay.add(pfx + 'catdef', cat_d)
        fr[pfx + 'matchdef'] = lay.add(pfx + 'matchdef', d)
        fr[pfx + 'catdata'] = lay.add(pfx + 'catdata', cat)
        fr[pfx + 'matchdata'] = lay.add(pfx + 'matchdata', mat)
    pc_hdr = lay.add('pchdr', length=16 + srsz_len(L[2], 5))
    fr['pcatdef'] = lay.add('pcatdef', cat_d)
    fr['pmatchdef'] = lay.add('pmatchdef', st_d)
    fr['pcatdata'] = lay.add('pcatdata', bytes(pc_cat))
    fr['pmatchdata'] = lay.add('pmatchdata', pc_data)
    rg_hdr = lay.add('rghdr', length=16 + srsz_len(L[3], 2))
    fr['rmatchdef'] = lay.add('rmatchdef', rg_d)
    fr['rmatchdata'] = lay.add('rmatchdata', rg_data)

    def frames(p, nxt):
        d = {k: fr[p + k] for k in ('catdef', 'catdata', 'matchdef', 'matchdata') if p + k in fr}
        if nxt:
            d['next'] = nxt
        return d
    lay.fill('rghdr', dfsr('DFSR', [srsz('SRT1', 'KBST', L[3], fsr, frames('r', None),
                                         rec_size=rg_max, rec_count=n_ranges,
                                         default_poi=getattr(args, 'pinr', 1))]))
    lay.fill('pchdr', dfsr('DFSR', [srsz('SRMX', 'KBA2', L[2], fsr, frames('p', rg_hdr), parent=7,
                                         option=4, first=(pc_first or 7, 0, 0), rec_size=pc_max,
                                         rec_count=len(pc_recs))]))
    lay.fill('main', dfsr('DFSR', [
        srsz('SRMX', 'KBA2', L[0], fsr, frames('s', rg_hdr), parent=7, option=4,
             first=(sc[2], sc[3], sc[1]), rec_size=sm_max, rec_count=len(srecs)),
        srsz('SRHA', 'KBA2', L[1], fsr, frames('c', pc_hdr), parent=7, option=4,
             first=(cc[2], cc[3], cc[1]), rec_size=cm_max, rec_count=len(crecs))]))
    os.makedirs(args.out, exist_ok=True)
    sr = lay.bytes()
    p_sr = os.path.join(args.out, 'SADSR%03d.IDX' % zone)
    open(p_sr, 'wb').write(sr)
    # ---- SADDT (PINR / DPOI)
    fdt = 'IDX\\SADDT%03d.IDX' % zone
    pdef = build_dctf(POINT_DEF)
    def_off = 16 + 36 + 44
    data_off = def_off + len(pdef)
    dpoi = b'DPOI' + struct.pack('>II', 0, 0xffffffff)
    dpoi += struct.pack('>II', len(pdef) // 2, 36 // 2) + struct.pack('>II', len(pt_data) // 2, 58 // 2)
    dpoi += struct.pack('>II', pt_max, n_points)
    dpoi += fnme_entry(def_off, fdt) + fnme_entry(data_off, fdt)
    dt = b'PINR' + struct.pack('>III', 1, len(dpoi) // 2, 8) + dpoi + pdef + pt_data
    p_dt = os.path.join(args.out, 'SADDT%03d.IDX' % zone)
    open(p_dt, 'wb').write(dt)
    zn = build_znsadsrc([zone])
    open(os.path.join(args.out, 'ZNSADSRC.IDX'), 'wb').write(zn)
    print('wrote %s %d B, %s %d B, ZNSADSRC %d B' % (p_sr, len(sr), p_dt, len(dt), len(zn)))
    print('sizes: street-search %d, city %d, per-city %d, ranges %d, points %d' % (
        len(sm_data) + len(sc[0]), len(cm_data) + len(cc[0]), len(pc_data) + len(pc_cat),
        len(rg_data), len(pt_data)))


def build_znsadsrc(zones):
    par_f, opt_f = split_category(ZONE_DEF)
    cat = encode_record(par_f, {'SELN': len(zones)})
    ol = 0
    for z in zones:
        o = encode_record(opt_f, {'SZCD': z, 'DCFN': 0, 'NXKD': 0, 'NXFN': 0, 'NXST': 0,
                                  'NXFM': 'IDX\\SADSR%03d.IDX' % z})
        ol = len(o)
        cat += o
    d = build_dctf(ZONE_DEF)
    hl = 16 + srsz_len('SEARCH ZONE', 2)
    fr = {'catdef': (hl, len(d)), 'catdata': (hl + len(d), len(cat))}
    h = dfsr('DFSA', [srsz('SRZN', None, 'SEARCH ZONE', 'IDX\\ZNSADSRC.IDX', fr, parent=2,
                           option=ol // 2, first=(len(cat) // 2, len(zones), 0))])
    assert len(h) == hl
    return h + d + cat


# ---------------- self test ----------------
def selftest(sr, dt, limit=20000):
    """Re-encode disc records with the generic codec and compare bytes;
    compare built-in definition frames and headers with the disc."""
    from sad import SADFile, parse_dfsr
    z = SADFile(sr, dt)
    stats = {'bad': 0, 'tot': 0}

    def chk(fields, buf, it, what):
        n = 0
        for off, rec in it:
            if rec.get('NFRL') == 0 or n >= limit:
                break
            raw = bytes(buf[off:off + 2 * rec['NFRL']])
            enc = encode_record(fields, rec)
            stats['tot'] += 1
            if enc != raw:
                stats['bad'] += 1
                if stats['bad'] < 5:
                    print('DIFF', what, hex(off), raw.hex(), enc.hex())
            n += 1
        print('  %-6s records re-encoded: %d' % (what, n))
    chk(z.street.match_f, z.buf, z.street.matches(0), 'SRMX')
    chk(z.city.match_f, z.buf, z.city.matches(0), 'SRHA')
    chk(z.range.match_f, z.buf, z.range.matches(0), 'SRT1')
    chk(z.dt['fields'], z.dtbuf, iter_records(z.dt['fields'], z.dtbuf, z.dt['data_off']), 'SADDT')
    n = 0
    for srch in (z.street, z.city):
        p = srch.r['catdata_off']
        end = p + 2 * srch.r['catdata_size']
        while p < end:
            par, opts, used = decode_category(srch.cat_parent, srch.cat_opt, z.buf, p)
            enc = encode_record(srch.cat_parent, par) + b''.join(encode_record(srch.cat_opt, o) for o in opts)
            stats['tot'] += 1
            n += 1
            stats['bad'] += enc != bytes(z.buf[p:p + used])
            p += used
    print('  category tables re-encoded:', n)
    for mine, r, k in ((STREET_DEF, z.street.r, 'matchdef_off'), (CITY_DEF, z.city.r, 'matchdef_off'),
                       (RANGE_DEF, z.range.r, 'matchdef_off'), (CAT_DEF, z.street.r, 'catdef_off')):
        f, ln = parse_dctf(z.buf, r[k])
        print('  builtin def == disc:', r['sig'], k, build_dctf(mine) == bytes(z.buf[r[k]:r[k] + ln]))
    f, ln = parse_dctf(z.dtbuf, z.dt['def_off'])
    print('  builtin def == disc: SADDT', build_dctf(POINT_DEF) == bytes(z.dtbuf[z.dt['def_off']:z.dt['def_off'] + ln]))
    # headers: rebuild SRSZ records from parsed values and compare
    sig, recs = parse_dfsr(z.buf, 0)
    for r in recs + [z.range.r]:
        fr = {k: (r[k + '_off'], 2 * r[k + '_size']) for k in ('catdef', 'catdata', 'matchdef', 'matchdata', 'next')
              if r[k + '_off'] is not None}
        mine = srsz(r['sig'], r['kbd'], r['label'], r['catdef_file'] or r['matchdef_file'], fr,
                    r['parent_size'], r['option_size'], (r['first_size'], r['first_count'], r['first_off']),
                    r['match_rec_size'], r['match_count'], r['default_poi'])
        disc = bytes(z.buf[r['top']:r['top'] + len(mine)])
        print('  SRSZ header rebuild == disc:', r['sig'], mine == disc)
    zn = os.path.join(os.path.dirname(sr), 'ZNSADSRC.IDX')
    if os.path.exists(zn):
        print('  ZNSADSRC rebuild (9 zones) == disc:', build_znsadsrc(list(range(1, 10))) == open(zn, 'rb').read())
    # search-key rule: rotations() + FGFZ against every disc street name
    keys = defaultdict(list)
    for _, r in z.street.matches(0):
        if 'KYCH' in r and 'STID' in r:
            keys[r.get('NAME') or r['KYCH']].append((r['KYCH'], r['FGFZ']))
    nk = sum(sorted(k for k, _ in v) == sorted(rotations(n)) for n, v in keys.items())
    nf = sum(sorted(v) == sorted(rotation_keys(n)) for n, v in keys.items())
    print('  search-key rule: keys match %d/%d names, keys+FGFZ match %d/%d' % (nk, len(keys), nf, len(keys)))
    print('round-trip: %d/%d differ' % (stats['bad'], stats['tot']))


if __name__ == '__main__':
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    if sys.argv[1] == 'selftest':
        selftest(sys.argv[2], sys.argv[3])
    else:
        ap = argparse.ArgumentParser()
        ap.add_argument('cmd')
        ap.add_argument('csv')
        ap.add_argument('out')
        ap.add_argument('--zone', type=int, default=1)
        ap.add_argument('--streets')
        ap.add_argument('--localities')
        ap.add_argument('--bbox')
        ap.add_argument('--span', type=float, default=30.0)
        ap.add_argument('--lkid-null', default='0')
        ap.add_argument('--state', default='WESTERN AUSTRALIA')
        ap.add_argument('--side', action='store_true',
                        help='use the CSV side column (L/R, link_snap.py) for the FGSA side A/B bits')
        ap.add_argument('--pinr', type=int, default=1,
                        help='1-based INDEXDAT POI-info index of SADDTnnn (SRT1 default POI)')
        build(ap.parse_args())
