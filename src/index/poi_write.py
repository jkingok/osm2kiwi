#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.13"
# dependencies = []
# ///
"""Build POI index files for one zone from a CSV of POIs.

Writes  POIDT<zz>.IDX (PINR POI data), POISR<zz>.IDX (DFSR name/city/category search,
all 3 menu entries + their next-level frames) and ARSSR001.IDX (DFSM mesh "nearby"
search).  ARGSR001.IDX (genre menu) and ZNPOISRC.IDX are reused unchanged.

  poi_write.py --out DIR [--csv pois.csv] [--zone 1] [--bbox W,S,E,N]
               [--localities localities.csv] [--slim] [--drop-generated] [--lkid-zero]

CSV columns used (sibling extractor schema): name, category_key, category_value,
category, lat, lon, phone, addr_housenumber, addr_street, addr_suburb, name_generated,
optional link_id.
"""
import os, sys, pathlib  # noqa: E401  kiwi-tools path bootstrap: makes every src/<area>/ importable, sets KIWI_WORK
_REPO = next(p for p in pathlib.Path(__file__).resolve().parents if (p / "pyproject.toml").is_file())
sys.path[:0] = [str(d) for d in sorted((_REPO / "src").iterdir()) if d.is_dir() and str(d) not in sys.path]
os.environ.setdefault("KIWI_WORK", str(_REPO.parent))  # work folder: inputs and outputs live outside the repo
import argparse, csv, math, os, re, struct, sys, collections
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'opendata'))
from detnum import dist_mm  # noqa: E402
from dctr_poi import (FieldDef, pack_dctf, split_options, encode_fields, p6_encode,
                      p6_decode, pack_addr, pack_mc1)

HERE = os.path.dirname(os.path.abspath(__file__))
NLANG = 9
SPLIT = 1024            # a trie node is split while it holds more records than this
# POIG / default POI serial = 1-based index of POIDTnnn among INDEXDAT's POI-info records
# (disc: 25 + zone = 26 for WA; WA-only INDEXDAT SAD,ITS,FWY,POI: 4).  Set with --pinr.
PINR_DEFAULT = 4
MESH_LAT0, MESH_LON0, MESH_PER_DEG, MESH_LEVEL = -50.0, 106.25, 112.5, 5


def D(spec):
    """'APP.DESC.TYPE.COUNT' / 'APP.VRBL.TYPE+CNT[.ADDL]' / 'DCSF.REAL..n' -> [FieldDef]"""
    out = []
    for t in spec.split():
        p = t.split('.')
        app, desc = p[0], p[1]
        if app == 'DCSF':
            out.append(FieldDef('DCSF', 'REAL', '', 0, None, struct.pack('>I', int(p[3]))))
        elif desc == 'VRBL':
            typ, cnt = p[2].split('+')
            addl = p[3].encode() if len(p) > 3 else b'\0' * 4
            out.append(FieldDef(app, desc, typ, 0, cnt, addl))
        else:
            out.append(FieldDef(app, desc, p[2], int(p[3])))
    return out


DEF_POIDT = D("BFRL.FDRL.WD.1 NFRL.FDRL.WD.1 ARCD.NORM.UL.1 RLXY.VRBL.BT+UH.CMP6 "
              "NAME.VRBL.CH+UB.CMCH STFG.NORM.UB.2 LVXY.NORM.UH.1 MPSC.NORM.UB.1 GLKI.NORM.UB.1 "
              "LKID.VRBL.BT+UH.CMUL GDXY.VRBL.BT+UH.CMP6 CTGY.VRBL.UW+UB LGNO.NORM.UB.1 "
              "YOMI.VRBL.CH+UB.CMCH TELE.VRBL.UH+UH.CMBD ZIPN.VRBL.CH+UB.CMCH ADNM.VRBL.CH+UB.CMCH "
              "TELC.VRBL.CH+UB.CMCH")
DEF_TRIE = D("FNST.OFST.LG.1 FNCT.NORM.UL.1 FNLT.NORM.UL.1 SELN.NORM.UB.1 DCSF.REAL..3 "
             "KYCH.NORM.UB.1 NEXT.OFST.LG.1 NTSZ.NORM.UW.1")
DEF_NAME = D("BFRL.FDRL.UB.1 NFRL.FDRL.UB.1 ARCD.NORM.UL.1 FGFZ.NORM.UB.1 STFG.NORM.UB.3 "
             "CTGY.NORM.UW.1 RLXY.NORM.P6.1 NXKD.NORM.UH.1 NXFN.NORM.UH.1 NXST.OFST.LG.1 "
             "NXCT.NORM.UL.1 LGNO.NORM.UB.1 KYCH.VRBL.CH+UB.CMCH NAME.VRBL.CH+UB.CMCH "
             "RPLV.NORM.UB.1 RPAT.NORM.BF.8 RPCN.NORM.UL.1 RPLN.NORM.UL.1 RPST.FDRL.LG.1 "
             "RPSO.FDRL.LG.1 RPNK.NORM.UH.1 RPNF.NORM.UH.1 RPNS.OFST.LG.1 RPNC.NORM.UL.1")


def DEF_CITY(n):
    return D("BFRL.FDRL.UB.1 NFRL.FDRL.UB.1 MXSG.ACTN.SG.1 MXKY.ACTN.UL.1 FGFZ.NORM.UB.1 "
             "KYCH.VRBL.CH+UB.CMCH STFG.NORM.UB.1 NXKD.NORM.UH.{0} NXFN.NORM.UH.{0} "
             "NXST.OFST.LG.{0} LGNO.NORM.UB.1 NAME.VRBL.CH+UB.CMCH RLXY.VRBL.BT+UH.CMP6".format(n))


def DEF_GENRE(n):
    return D("JPTB.VRBL.UB+UW.G2CT SFTO.OFST.LG.1 SFBO.OFST.LG.1 SELN.NORM.UL.1 DCSF.REAL..14 "
             "BFRL.FDRL.UB.1 NFRL.FDRL.UB.1 KBTP.NORM.UB.1 MXSG.ACTN.SG.1 MXKY.ACTN.UW.1 "
             "MXK2.ACTN.UW.1 MXAB.ACTN.BF.8 NAME.VRBL.MC+UB STFG.NORM.UB.1 NXKD.NORM.UH.{0} "
             "NXFN.NORM.UH.{0} NXST.OFST.LG.{0} NXSZ.NORM.LG.{0} TPNM.VRBL.MC+UB".format(n))


DEF_MESH_CAT = D("FNST.OFST.UL.1 FNCT.NORM.UL.1 SELN.NORM.UW.1 DCSF.REAL..5 KYME.NORM.UB.1 "
                 "NXKD.NORM.UH.1 NXFN.NORM.UH.1 NXST.OFST.LG.1 NXSZ.NORM.LG.1")
DEF_MESH_MAT = D("SMEN.NORM.UL.1 SMEL.NORM.UB.1 NXKD.NORM.UH.1 NXFN.NORM.UH.1 NXST.OFST.LG.1")
DEF_SRAR_CAT = D("SELN.NORM.UW.1 DCSF.REAL..4 CTGY.NORM.UW.1 CTG2.NORM.UW.1 FNST.OFST.LG.1 "
                 "FNCT.NORM.UL.1")
DEF_SRAR_MAT = D("CTGY.NORM.UW.1 RLXY.NORM.P6.1 POIG.NORM.UW.1 POIO.OFST.LG.1")

# genre tree = menu structure (same codes as ARGSR001 / POISR SRHG of the 2010 disc)
GENRES = [
    (0x1000, 0x1fff, "RESTAUR'T", 'Restaurant', [(0x1f80, 0x1fff, "RESTAUR'T", 'Restaurant')]),
    (0x2000, 0x2fff, 'SHOPS', 'Shopping', [(0x2100, 0x217f, 'SHOPS', 'Shopping')]),
    (0x4000, 0x4fff, 'AUTO', 'Car', [(0x4480, 0x44ff, 'AUTO SERV.', 'Auto service & maintenance'),
                                     (0x4101, 0x4101, 'GARAGE', 'Parking garage/house'),
                                     (0x4102, 0x4102, 'PARK. LOT', 'Parking lot'),
                                     (0x4080, 0x40ff, 'GAS', 'Petrol'),
                                     (0x4280, 0x42ff, 'RENTAL CAR', 'Rental car facility')]),
    (0x5000, 0x5fff, 'HOTEL', 'Hotel', [(0x5080, 0x50ff, 'HOTEL', 'Hotel')]),
    (0x6000, 0x6fff, 'ENTERTAIN', 'Leisure', [(0x6300, 0x637f, 'AMUSEPARK', 'Amusement park'),
                                             (0x6a00, 0x6a7f, 'CASINO', 'Casino'),
                                             (0x6500, 0x657f, 'CINEMA', 'Cinema'),
                                             (0x6180, 0x61ff, 'GOLF', 'Golf course'),
                                             (0x6b80, 0x6bff, 'Marina', 'Marina'),
                                             (0x6d80, 0x6dff, 'SPRT CNTR', 'Sport centre'),
                                             (0x6600, 0x667f, 'SPORT COM', 'Sports complex'),
                                             (0x6e00, 0x6e7f, 'TOURIST', 'Tourist attraction'),
                                             (0x6e80, 0x6eff, 'WINERY', 'Winery')]),
    (0x7000, 0x7fff, 'COMMUNITY', 'Community', [(0x7380, 0x73ff, 'COM CENTER', 'Community centre'),
                                               (0x7480, 0x74ff, 'COURT', 'Court house'),
                                               (0x7400, 0x747f, 'EXHBCNTR', 'Exhibition centre'),
                                               (0x7200, 0x727f, 'HOSPITAL', 'Hospital'),
                                               (0x7180, 0x71ff, 'LIBRARY', 'Library'),
                                               (0x7300, 0x737f, 'PARK', 'Parks/Recreation'),
                                               (0x7100, 0x717f, 'POLICE', 'Police station')]),
    (0x8000, 0x8fff, 'TRAVEL', 'Travel', [(0x8100, 0x817f, 'AIRPORT', 'Airport'),
                                         (0x8600, 0x867f, 'FERRY', 'Ferry port'),
                                         (0x8700, 0x877f, 'REST AREA', 'Fwy service'),
                                         (0x8080, 0x80ff, 'TRAIN STN', 'Railway station'),
                                         (0x8780, 0x87ff, 'INFO.', 'Tourist information')]),
    (0x9000, 0xafff, 'OTHER', 'Others', [(0xa180, 0xa1ff, 'BANK', 'Bank'),
                                        (0xa780, 0xa7ff, 'BSNSFCLTY', 'Business facility'),
                                        (0xaf80, 0xafff, 'CITYCENTR', 'City centre'),
                                        (0x9380, 0x93ff, 'MUSEUM', 'Museum'),
                                        (0x9300, 0x937f, 'PERFOARTS', 'Theatre'),
                                        (0xa700, 0xa77f, 'HIGHEDUC', 'University'),
                                        (0xa400, 0xa47f, 'School', 'School')]),
]
LEAVES = [lf for g in GENRES for lf in g[4]]


def leaf_of(code):
    for lf in LEAVES:
        if lf[0] <= code <= lf[1]:
            return lf[0]
    return 0xa780


# ------------------------------------------------------------------ input
def load_catmap(path=os.path.join(HERE, 'poi_category_map.csv')):
    exact, keyw, coarse = {}, {}, {}
    for r in csv.DictReader(open(path)):
        c = int(r['ctgy_hex'], 16)
        if r['osm_key'] and r['osm_value'] == '*':
            keyw[r['osm_key']] = c
        elif r['osm_key']:
            exact[(r['osm_key'], r['osm_value'])] = c
        else:
            coarse[r['coarse_category']] = c
    return exact, keyw, coarse


def map_cat(cm, key, val, coarse, tags=''):
    exact, keyw, co = cm
    if key == 'amenity' and val == 'parking' and re.search('multi|underground', tags):
        return 0x4101
    return exact.get((key, val)) or keyw.get(key) or co.get(coarse) or co.get('*', 0xa780)


def clean(s, n=100):
    s = s.upper().encode('latin1', 'replace').decode('latin1')
    s = re.sub(r'\s+', ' ', s.replace('\\', '/')).strip()
    return s[:n]


def phone_digits(s):
    d = re.sub(r'\D', '', s.split(';')[0])
    if d.startswith('61') and len(d) >= 10:
        d = '0' + d[2:]
    return d[:15]


FULL_STATE = 'WESTERN AUSTRALIA'   # None: locality names already end in ", STATE NAME" (build_idx.py)


class City:
    def __init__(self, name, lat, lon, arcd):
        self.name, self.lat, self.lon, self.arcd = name, lat, lon, arcd
        self.full = name if FULL_STATE is None else '%s, %s' % (name, FULL_STATE)


def load_cities(path, ids=None):
    out = sorted((clean(r['locality_name']), float(r['lat']), float(r['lon']))
                 for r in csv.DictReader(open(path)))
    if ids:
        # ARCD from sad_write's sad_ids.tsv (ARCD<TAB>0x1e......<TAB>NAME), shared by SAD, ITS,
        # FMCDT, ARCSR and FWY; only localities that exist there can be POI cities
        arcd = {}
        for line in open(ids):
            k, v, n = line.rstrip('\n').split('\t')
            if k == 'ARCD':
                arcd[n] = int(v, 16)
        return [City(n, la, lo, arcd[n]) for n, la, lo in out if n in arcd]
    # stand-alone: 0x1e01xxxx, the low word is our own locality index (see POI_FORMAT.md)
    return [City(n, la, lo, 0x1e010000 + i + 1) for i, (n, la, lo) in enumerate(out)]


def nearest_city(cities, grid, lat, lon):
    gx, gy = int(lon * 4), int(lat * 4)
    best, bd = None, 1 << 62
    for r in range(0, 8):
        for dx in range(-r, r + 1):
            for dy in range(-r, r + 1):
                if max(abs(dx), abs(dy)) != r:
                    continue
                for c in grid.get((gx + dx, gy + dy), ()):
                    d = dist_mm((c.lat, c.lon), (lat, lon))      # integer mm, no libm
                    if d < bd:
                        best, bd = c, d
        if best and r >= 1:
            break
    return best or min(cities, key=lambda c: dist_mm((c.lat, c.lon), (lat, lon)))


# --lkid-split postcode-parity: these POIs carry no LKID; fuel (amenity=fuel) and all
# other POIs keep theirs
LKID_OMIT_TAGS = {('shop', 'supermarket')}


def load_pois(args):
    cm = load_catmap()
    cities = load_cities(args.localities, getattr(args, 'ids', None))
    byname = {c.name: c for c in cities}
    grid = collections.defaultdict(list)
    for c in cities:
        grid[(int(c.lon * 4), int(c.lat * 4))].append(c)
    bbox = [float(x) for x in args.bbox.split(',')] if args.bbox else None
    pois = []
    for r in csv.DictReader(open(args.csv, encoding='utf-8', errors='replace')):
        lat, lon = float(r['lat']), float(r['lon'])
        if bbox and not (bbox[0] <= lon <= bbox[2] and bbox[1] <= lat <= bbox[3]):
            continue
        if args.drop_generated and r.get('name_generated') == '1':
            continue
        name = clean(r['name'], 80)
        if not name:
            continue
        sub = clean(r.get('addr_suburb', ''))
        if sub and r.get('state_name'):          # national: locality keys are "NAME, STATE NAME"
            sub = '%s, %s' % (sub, r['state_name'])
        city = byname.get(sub) or nearest_city(cities, grid, lat, lon)
        addr = clean(' '.join(x for x in (r.get('addr_housenumber', ''), r.get('addr_street', '')) if x), 60)
        p = dict(name=name, lat=lat, lon=lon, city=city,
                 ctgy=map_cat(cm, r['category_key'], r['category_value'], r['category']),
                 tel=phone_digits(r.get('phone', '')), addr=addr,
                 lkid=int(r['link_id']) if r.get('link_id') else None)
        if getattr(args, 'lkid_split', None) == 'postcode-parity' and \
                (r['category_key'], r['category_value']) in LKID_OMIT_TAGS:
            p['lkid'], p['lkid_omit'] = None, True       # no LKID at all (STFG bit clear)
        pois.append(p)
    return pois


# ------------------------------------------------------------------ records
def poidt_record(p, lkid_zero=False):
    rec = dict(BFRL=0, NFRL=0, ARCD=p['city'].arcd, RLXY=p6_encode(p['lat'], p['lon']),
               NAME=p['name'], LVXY=0, GLKI=0, CTGY=[p['ctgy']])
    if p.get('lkid') is not None:
        rec['LKID'] = struct.pack('>I', p['lkid'])
    elif lkid_zero and not p.get('lkid_omit'):
        rec['LKID'] = b'\0\0\0\0'
    if p['tel']:
        rec['TELE'] = [int(c) for c in p['tel']]
    if p['addr']:
        rec['ADNM'] = p['addr']
    return rec


def chain(defs, recs, wd=False):
    """Encode records, filling BFRL/NFRL (= size in words of previous / this record)."""
    out, offs, prev = bytearray(), [], 0
    for rec in recs:
        rec['BFRL'], rec['NFRL'] = prev, 0
        b = encode_fields(defs, rec)
        n = len(b) // 2
        if wd:
            b = struct.pack('>HH', prev, n) + b[4:]
        else:
            assert n < 256, (n, rec.get('KYCH'))
            b = bytes([prev, n]) + b[2:]
        offs.append(len(out) // 2)
        out += b
        prev = n
    if recs:  # the last record of a frame has NFRL = 0 (as on the disc)
        last = offs[-1] * 2
        if wd:
            out[last + 2:last + 4] = b'\0\0'
        else:
            out[last + 1] = 0
    return bytes(out), offs


def rotations(name):
    w = name.split(' ')
    for k in range(len(w)):
        if k and not (w[k][:1].isalnum() or w[k][:1] in "'@"):
            continue
        yield k, ' '.join(w[k:] + w[:k])


def name_entries(pois, slim=False):
    """-> sorted list of (KYCH, poi index, rotation k)."""
    out = []
    for i, p in enumerate(pois):
        for k, key in rotations(p['name']):
            if slim and k:
                break
            out.append((key, i, k))
    out.sort(key=lambda e: (e[0].encode('latin1'), e[1]))
    return out


HOUSE_NO = re.compile(r'([0-9][0-9A-Z/-]*)\s+(.*)$')


def member_order(p):
    """Group member sort key: street (without house number), then suburb, then number."""
    a = p['addr'] or ''
    m = HOUSE_NO.match(a)
    street, num = (m.group(2), m.group(1)) if m else (a, '')
    return (street.encode('latin1'), p['city'].full.encode('latin1'), len(num), num.encode('latin1'))


def name_records(entries, pois, poi_woff):
    """Sorted entries -> SRMX matching records [(rec, is_list_row)].  Records with the
    same key, name and category (and rotation-0 flag) form a same-name group (header
    RPAT 0x8c, members 0x08 sorted by street then suburb, trailer 0x48), as on disc."""
    out = []
    i = 0
    while i < len(entries):
        j = i
        while j < len(entries) and entries[j][0] == entries[i][0]:
            j += 1
        buckets = collections.defaultdict(list)
        for e in entries[i:j]:
            p = pois[e[1]]
            buckets[(p['name'].encode('latin1'), p['ctgy'], e[2] != 0)].append(e)
        for bk in sorted(buckets):
            grp = sorted(buckets[bk], key=lambda e: (member_order(pois[e[1]]), e[1], e[2]))
            out += group_records(grp, pois, poi_woff)
        i = j
    return out


def group_records(grp, pois, poi_woff):
    key, pi0, k0 = grp[0]
    p0 = pois[pi0]
    fg = 0x80 if k0 == 0 else 0

    def poirec(e, member):
        p = pois[e[1]]
        r = dict(ARCD=p['city'].arcd, FGFZ=fg, RLXY=p6_encode(p['lat'], p['lon']),
                 NXKD=3, NXFN=0, NXST=poi_woff[e[1]], NXCT=1, KYCH=key)
        if member:
            tail = ', '.join(x for x in (p['addr'], p['city'].full) if x)
            r['NAME'] = (p['name'] + '\\' + tail)[:250]
            r['RPLV'], r['RPAT'] = 1, 0x08
        else:
            r['CTGY'] = p['ctgy']
            if e[2]:
                r['NAME'] = p['name']
        return r
    if len(grp) == 1:
        return [(poirec(grp[0], False), True)]
    hdr = dict(ARCD=p0['city'].arcd, FGFZ=fg, CTGY=p0['ctgy'], KYCH=key,
               RPLV=1, RPAT=0x8c, RPCN=len(grp), RPST=0)
    trl = dict(ARCD=0xffffffff, FGFZ=0, KYCH=key, RPLV=1, RPAT=0x48, RPCN=len(grp), RPSO=0)
    if k0:   # the name only where the key is a rotation (header and trailer alike, as on disc)
        hdr['NAME'] = trl['NAME'] = p0['name']
    return [(hdr, True)] + [(poirec(e, True), False) for e in grp] + [(trl, False)]


def encode_list(defs, recrows):
    """Encode records, fix group RPST/RPSO distances -> (bytes, offs, max_words)."""
    data, offs = chain(defs, [r for r, _ in recrows])
    stack, need = [], False
    for idx, (r, _) in enumerate(recrows):
        if r.get('RPAT') == 0x8c:
            stack.append(idx)
        elif r.get('RPAT') == 0x48:
            h = stack.pop()
            recrows[h][0]['RPST'] = r['RPSO'] = offs[idx] - offs[h]
            need = True
    if need:   # distances are LG fixed-size, so offsets do not move
        data, offs = chain(defs, [r for r, _ in recrows])
    mx = max([b - a for a, b in zip(offs, offs[1:] + [len(data) // 2])] or [0])
    return data, offs, mx


def build_trie(keys, offs, rows, base_w):
    """BFS-laid character trie over sorted keys (catdata).  offs = word offset of each
    record in the matching frame; rows = list-row flags (FNLT).  NEXT offsets are words
    from the catdata top (base_w = where this trie's root sits).
    Returns (bytes, size_w, root_seln)."""
    par, opt = split_options(DEF_TRIE)
    n = len(keys)
    nodes, children, qi = [(0, n, 0)], [], 0
    while qi < len(nodes):
        lo, hi, d = nodes[qi]
        ch = []
        if hi - lo > SPLIT and keys[lo] != keys[hi - 1]:
            i = lo
            while i < hi and len(keys[i]) <= d:   # keys ending here stay only in the parent
                i += 1                             # range (FNCT > sum of children), as on disc
            while i < hi:
                c = keys[i][d]
                j = i
                while j < hi and keys[j][d] == c:
                    j += 1
                ch.append((c, len(nodes)))
                nodes.append((i, j, d + 1))
                i = j
        children.append(ch)
        qi += 1
    pos, p = [], base_w
    for ch in children:
        pos.append(p)
        p += 7 + 4 * len(ch)
    out = bytearray()
    for k, (lo, hi, d) in enumerate(nodes):
        pr = dict(FNST=offs[lo] if lo < n else 0, FNCT=hi - lo, FNLT=sum(rows[lo:hi]),
                  SELN=len(children[k]))
        out += encode_fields(par, pr).ljust(14, b'\0')
        for c, ci in children[k]:
            out += encode_fields(opt, dict(KYCH=ord(c), NEXT=pos[ci],
                                           NTSZ=7 + 4 * len(children[ci]))).ljust(8, b'\0')
    return bytes(out), len(out) // 2, len(children[0])


class Scoped:
    """Several tries (one per scope) sharing one catdata and one matching frame."""

    def __init__(self):
        self.cat, self.mat, self.roots = bytearray(), bytearray(), {}
        self.count, self.maxw, self.first = 0, 0, None

    def add(self, scope, recrows, defs):
        data, offs, mx = encode_list(defs, recrows) if recrows else (b'', [], 0)
        base = len(self.mat) // 2
        offs = [o + base for o in offs]
        self.mat += data
        self.count += len(recrows)
        self.maxw = max(self.maxw, mx)
        root = len(self.cat) // 2
        t, size, seln = build_trie([r['KYCH'] for r, _ in recrows], offs, [x for _, x in recrows], root)
        if self.first is None:
            self.first = (7 + 4 * seln, seln)
        self.cat += t
        self.roots[scope] = (root, size)
        return root, size


def city_records(cities, nx_fn):
    """City list (SRHA) records incl. comma-part rotations; nx_fn(city)->(NXKD,NXFN,NXST)."""
    ents = []
    for c in cities:
        parts = c.full.split(', ')
        for k in range(len(parts)):
            key = ', '.join(parts[k:] + parts[:k])
            ents.append((key.encode('latin1'), c.arcd, k, c, key))
    ents.sort(key=lambda e: e[:3])
    out = []
    for _, _, k, c, key in ents:
        kd, fn, st = nx_fn(c)
        r = dict(MXSG='ARCD', MXKY=c.arcd, FGFZ=0x80 if k == 0 else 0, KYCH=key,
                 NXKD=kd, NXFN=fn, NXST=st, RLXY=p6_encode(c.lat, c.lon))
        if k:
            r['NAME'] = c.full
        out.append((r, True))
    return out


# ------------------------------------------------------------------ genre (SRHG) trees
def mc(abbr, en):
    return pack_mc1([abbr] + [en] * (NLANG - 1))   # slot 0 = abbreviation, others English


def _gnode(par, opt, entries, base):
    """Category node: parent (JPTB empty, SFTO, SFBO, SELN) + chained options."""
    sizes = [len(encode_fields(opt, dict(e, BFRL=0, NFRL=0))) // 2 for e in entries]
    body, offs, p = bytearray(), [], base + 7
    for i, e in enumerate(entries):
        e = dict(e, BFRL=sizes[i - 1] if i else 0, NFRL=sizes[i] if i < len(entries) - 1 else 0)
        offs.append(p)
        b = encode_fields(opt, e)
        body += b
        p += len(b) // 2
    head = encode_fields(par, dict(JPTB=[], SFTO=base + 7, SFBO=offs[-1] if offs else base + 7,
                                   SELN=len(entries))).ljust(14, b'\0')
    return head + bytes(body), max(sizes or [0])


def build_genre(base, present, leaf_nx, multi):
    """Two-level genre tree.  present = leaf codes to include (None = all);
    leaf_nx(code) -> (NXKD, NXFN, NXST, NXSZ).  Returns (bytes, size_w, seln, max_opt_w, root_w)."""
    par, opt = split_options(DEF_GENRE(2 if multi else 1))
    L = (lambda v: [v, v]) if multi else (lambda v: v)
    gl = [(g, [lf for lf in g[4] if present is None or lf[0] in present]) for g in GENRES]
    gl = [(g, l) for g, l in gl if l]
    leaf_opts = []
    for g, l in gl:
        ents = []
        for lf in l:
            kd, fn, st, sz = leaf_nx(lf[0])
            ents.append(dict(KBTP=0, MXSG='CTGY', MXKY=lf[0], MXK2=lf[1],
                             MXAB=0x20 if lf[0] == lf[1] else 0, NAME=mc(lf[2], lf[3]),
                             NXKD=kd, NXFN=fn, NXST=st, NXSZ=sz))
        leaf_opts.append(ents)
    csz = [len(_gnode(par, opt, e, 0)[0]) // 2 for e in leaf_opts]
    roots = [dict(KBTP=0, MXSG='CTGY', MXKY=g[0], MXK2=g[1], MXAB=0, NAME=mc(g[2], g[3]),
                  NXKD=L(1), NXFN=L(0), NXST=L(0), NXSZ=L(csz[i])) for i, (g, l) in enumerate(gl)]
    rsz = len(_gnode(par, opt, roots, base)[0]) // 2
    p = base + rsz
    for i, e in enumerate(roots):
        e['NXST'] = L(p)
        p += csz[i]
    out, mo = _gnode(par, opt, roots, base)
    out = bytearray(out)
    for ents in leaf_opts:
        cb, m2 = _gnode(par, opt, ents, base + len(out) // 2)
        out += cb
        mo = max(mo, m2)
    return bytes(out), len(out) // 2, len(roots), mo, rsz


# ------------------------------------------------------------------ frames
SRCH_FIELDS = ['decl', 'exsize', 'exoff', 'catdef_size', 'catdef_addr', 'catdata_size',
               'catdata_addr', 'kbd', 'parent_size', 'option_size', 'first_size',
               'first_nopt', 'first_off', 'first_kbd', 'matdef_size', 'matdef_addr',
               'mat_size', 'mat_addr', 'mat_recsize', 'mat_count', 'poi_serial',
               'next_size', 'next_addr']


def label_mc(s):
    """Word-sized representation-item list: size, 9 offsets, len(words), text\\0."""
    b = s.encode('latin1')
    b += b'\0' * (len(b) & 1)          # 'CITY' -> 2 words, 'POINT OF INTEREST' -> 9 words
    return (struct.pack('>H', 1 + NLANG + 1 + len(b) // 2) + struct.pack('>H', 1 + NLANG) * NLANG +
            struct.pack('>H', len(b) // 2) + b)


class Blob:
    def __init__(self, data):
        self.data, self.off = bytes(data), None


class Frame:
    """Search-frame management frame (DFSR/DFSM): 16-byte header + detailed records.
    rec = dict(decl, label, f={header fields}, parts={catdef/catdata/matdef/mat: Blob, next: Frame})"""
    ORDER = ['catdef', 'catdata', 'matdef', 'mat', 'next']

    def __init__(self, sig, recs, fname):
        self.sig, self.recs, self.fname, self.off = sig, recs, fname, None

    def recbytes(self, r):
        v = dict(r['f'])
        lab = label_mc(r['label'])
        desc, p = bytearray(), 92 + len(lab)
        for name in self.ORDER:
            obj = r['parts'].get(name)
            if obj is None:
                v.setdefault(name + '_addr', 0xffffffff)
                v.setdefault(name + '_size', 0)
                continue
            v[name + '_addr'] = p // 2
            if name != 'next':
                v[name + '_size'] = len(obj.data) // 2
            d = pack_addr(obj.off or 0, self.fname)
            desc += d
            p += len(d)
        v.update(decl=r['decl'], exsize=0, exoff=0xffffffff)
        out = bytearray()
        for n in SRCH_FIELDS:
            x = v.get(n, 0)
            out += x.encode('latin1').ljust(4, b'\0') if isinstance(x, str) else struct.pack('>I', x)
        return bytes(out) + lab + bytes(desc)

    def build(self):
        bs = [self.recbytes(r) for r in self.recs]
        x = max(len(b) for b in bs)
        x += x & 1
        return struct.pack('>4sIII', self.sig.encode(), len(bs), x // 2, 8) + b''.join(b.ljust(x, b'\0') for b in bs)

    def size_w(self):
        return len(self.build()) // 2


def layout(items):
    p = 0
    for it in items:
        it.off = p
        n = len(it.data) if isinstance(it, Blob) else len(it.build())
        p += n + (n & 1)
    out = bytearray()
    for it in items:
        b = it.data if isinstance(it, Blob) else it.build()
        out += b + b'\0' * (len(b) & 1)
    return bytes(out)


def frame_items(frames):
    items = []
    for fr in frames:
        for r in fr.recs:
            if 'next' in r['parts']:
                r['f']['next_size'] = r['parts']['next'].size_w()
    for fr in frames:
        items.append(fr)
        for r in fr.recs:
            items += [r['parts'][k] for k in ('catdef', 'matdef', 'catdata', 'mat') if k in r['parts']]
    return items


# ------------------------------------------------------------------ builders
def build_poidt(pois, zone, lkid_zero=False):
    order = sorted(range(len(pois)), key=lambda i: (pois[i]['city'].arcd, pois[i]['name']))
    data, offs = chain(DEF_POIDT, [poidt_record(pois[i], lkid_zero) for i in order], wd=True)
    woff = [0] * len(pois)
    for k, i in enumerate(order):
        woff[i] = offs[k]
    return pack_pinr(data, offs, zone), woff


def pack_pinr(data, offs, zone):
    fname = 'IDX\\POIDT%03d.IDX' % zone
    dctf = pack_dctf(DEF_POIDT)
    maxw = max([b - a for a, b in zip(offs, offs[1:] + [len(data) // 2])] or [0])
    al = len(pack_addr(0, fname))
    x = 36 + 2 * al
    def_off = 16 + x
    rec = struct.pack('>4sIIIIIIII', b'DPOI', 0, 0xffffffff, len(dctf) // 2, 36 // 2,
                      len(data) // 2, (36 + al) // 2, maxw, len(offs))
    rec += pack_addr(def_off, fname) + pack_addr(def_off + len(dctf), fname)
    return struct.pack('>4sIII', b'PINR', 1, x // 2, 8) + rec + dctf + data


def build_poisr(pois, woff, zone, slim=False, pinr=PINR_DEFAULT):
    fname = 'IDX\\POISR%03d.IDX' % zone
    serial = pinr
    cities = sorted({p['city'].arcd: p['city'] for p in pois}.values(), key=lambda c: c.arcd)
    by_city, by_cat, by_cc = (collections.defaultdict(list) for _ in range(3))
    for i, p in enumerate(pois):
        lf = leaf_of(p['ctgy'])
        by_city[p['city'].arcd].append(i)
        by_cat[lf].append(i)
        by_cc[(p['city'].arcd, lf)].append(i)

    def recs_for(idx):
        idx = list(idx)
        sub = [pois[i] for i in idx]
        return name_records(name_entries(sub, slim), sub, [woff[i] for i in idx])

    top = Scoped()
    top.add('all', recs_for(range(len(pois))), DEF_NAME)
    C = Scoped()                                  # (city, category) -> name
    for key in sorted(by_cc):
        C.add(key, recs_for(by_cc[key]), DEF_NAME)
    A1 = Scoped()                                 # city -> name
    for c in cities:
        A1.add(c.arcd, recs_for(by_city[c.arcd]), DEF_NAME)
    A2, A2roots, A2mo, A2first = bytearray(), {}, 0, None   # city -> category tree -> C
    for c in cities:
        present = {leaf_of(pois[i]['ctgy']) for i in by_city[c.arcd]}
        base = len(A2) // 2
        gb, sz, seln, mo, rs = build_genre(base, present, lambda lf, c=c: (4, 1) + C.roots[(c.arcd, lf)], False)
        A2 += gb
        A2roots[c.arcd] = (base, sz)
        A2mo = max(A2mo, mo)
        A2first = A2first or (rs, seln)
    B1 = Scoped()                                 # category -> name
    for lf in LEAVES:
        B1.add(lf[0], recs_for(by_cat.get(lf[0], [])), DEF_NAME)
    B2 = Scoped()                                 # category -> city list -> C
    for lf in LEAVES:
        cl = [c for c in cities if (c.arcd, lf[0]) in by_cc]
        B2.add(lf[0], city_records(cl, lambda c, lf=lf: (4, 1, C.roots[(c.arcd, lf[0])][0])), DEF_CITY(1))
    H = Scoped()                                  # city list -> A
    H.add('all', city_records(cities, lambda c: ([4, 4], [1, 2], [A1.roots[c.arcd][0], A2roots[c.arcd][0]])),
          DEF_CITY(2))
    G, Gsz, Gseln, Gmo, Grs = build_genre(          # category tree -> B
        0, None, lambda lf: ([4, 4], [1, 2], [B1.roots[lf][0], B2.roots[lf][0]],
                             [B1.roots[lf][1], B2.roots[lf][1]]), True)

    def srch(sc, matdefs, label='POINT OF INTEREST', decl='SRMX', poi=True, nxt=None):
        parts = dict(catdef=Blob(pack_dctf(DEF_TRIE)), catdata=Blob(sc.cat),
                     matdef=Blob(pack_dctf(matdefs)), mat=Blob(sc.mat))
        if nxt is not None:
            parts['next'] = nxt
        f = dict(kbd='KBA2', parent_size=7, option_size=4, first_size=sc.first[0], first_nopt=sc.first[1],
                 first_off=0, first_kbd='KBA2', mat_recsize=sc.maxw, mat_count=sc.count,
                 poi_serial=serial if poi else 0)
        return dict(decl=decl, label=label, f=f, parts=parts)

    def srhg(cat, rs, seln, mo, multi, nxt):
        f = dict(kbd='KBGN', parent_size=7, option_size=mo, first_size=rs, first_nopt=seln,
                 first_off=0, first_kbd='KBGN')
        return dict(decl='SRHG', label='CATEGORY', f=f,
                    parts=dict(catdef=Blob(pack_dctf(DEF_GENRE(2 if multi else 1))), catdata=Blob(cat), next=nxt))

    FC = Frame('DFSR', [srch(C, DEF_NAME)], fname)
    FA = Frame('DFSR', [srch(A1, DEF_NAME), srhg(A2, A2first[0], A2first[1], A2mo, False, FC)], fname)
    FB = Frame('DFSR', [srch(B1, DEF_NAME), srch(B2, DEF_CITY(1), 'CITY', 'SRHA', False, FC)], fname)
    FT = Frame('DFSR', [srch(top, DEF_NAME), srch(H, DEF_CITY(2), 'CITY', 'SRHA', False, FA),
                        srhg(G, Grs, Gseln, Gmo, True, FB)], fname)
    out = layout(frame_items([FT, FA, FB, FC]))
    return out, dict(top=top.count, city=A1.count, cat=B1.count, citycat=C.count, cities=len(cities))


def set_origin(lat0, lon0):
    """mesh origin = PID minimum of the INDEXDAT ARSSR (DFSM/FMES) volume."""
    global MESH_LAT0, MESH_LON0
    MESH_LAT0, MESH_LON0 = lat0, lon0


def mesh_number(lat, lon, level=MESH_LEVEL):
    y = int((lat - MESH_LAT0) * MESH_PER_DEG)
    x = int((lon - MESH_LON0) * MESH_PER_DEG)
    n = 0
    for i in range(16):
        n |= ((y >> i) & 1) << (2 * i) | ((x >> i) & 1) << (2 * i + 1)
    return n & ~((1 << (2 * level)) - 1)


def build_arssr(pois, woff, zone, pinr=PINR_DEFAULT):
    """pinr: the POIDT's INDEXDAT POI-info position, or one position per POI (national
    ARSSR001 over several zones' POIDT files)."""
    fname = 'IDX\\ARSSR001.IDX'
    pg = pinr if isinstance(pinr, list) else [pinr] * len(pois)
    cpar, copt = split_options(DEF_SRAR_CAT)
    mpar, mopt = split_options(DEF_MESH_CAT)
    by_mesh = collections.defaultdict(list)
    for i, p in enumerate(pois):
        by_mesh[mesh_number(*p6_decode(p6_encode(p['lat'], p['lon'])))].append(i)  # as stored
    smens = sorted(by_mesh)
    scat, smat, mrecs, first = bytearray(), bytearray(), [], None
    for smen in smens:
        groups = []
        for i in sorted(by_mesh[smen], key=lambda i: (pois[i]['ctgy'], pg[i], woff[i])):
            if groups and groups[-1][0] == pois[i]['ctgy']:
                groups[-1][1].append(i)
            else:
                groups.append((pois[i]['ctgy'], [i]))
        node_off = len(scat) // 2
        scat += encode_fields(cpar, dict(SELN=len(groups)))
        for code, ids in groups:
            scat += encode_fields(copt, dict(CTGY=code, CTG2=code, FNST=len(smat) // 2, FNCT=len(ids)))
            for i in ids:
                smat += encode_fields(DEF_SRAR_MAT, dict(CTGY=code, RLXY=p6_encode(pois[i]['lat'], pois[i]['lon']),
                                                         POIG=pg[i], POIO=woff[i]))
        first = first or (len(scat) // 2, len(groups))
        mrecs.append(encode_fields(DEF_MESH_MAT, dict(SMEN=smen, SMEL=MESH_LEVEL, NXKD=4, NXFN=1, NXST=node_off)))
    tree = collections.OrderedDict()
    for k, s in enumerate(smens):
        tree.setdefault(s >> 24, collections.OrderedDict()).setdefault((s >> 16) & 0xff, []).append(k)
    root_w = 5 + 5 * len(tree)
    child, ropts, p = bytearray(), [], root_w
    for k3, sub in tree.items():
        ks = [k for l in sub.values() for k in l]
        node = encode_fields(mpar, dict(FNST=ks[0] * 5, FNCT=len(ks), SELN=len(sub)))
        for k2, l in sub.items():
            node += encode_fields(mopt, dict(KYME=k2, NXKD=2, NXFN=1, NXST=l[0] * 5, NXSZ=len(l) * 5))
        ropts.append(dict(KYME=k3, NXKD=1, NXFN=1, NXST=p, NXSZ=len(node) // 2))
        p += len(node) // 2
        child += node
    cat = encode_fields(mpar, dict(FNST=0, FNCT=len(smens), SELN=len(ropts)))
    cat += b''.join(encode_fields(mopt, o) for o in ropts) + bytes(child)
    fsrar = Frame('DFSR', [dict(decl='SRAR', label='', f=dict(parent_size=1, option_size=6, first_size=first[0],
                                                               first_nopt=first[1], mat_recsize=7,
                                                               mat_count=len(smat) // 14),
                                parts=dict(catdef=Blob(pack_dctf(DEF_SRAR_CAT)), catdata=Blob(scat),
                                           matdef=Blob(pack_dctf(DEF_SRAR_MAT)), mat=Blob(smat)))], fname)
    ftop = Frame('DFSM', [dict(decl='SRME', label='MESH SEARCH',
                               f=dict(parent_size=5, option_size=5, first_size=root_w, first_nopt=len(ropts),
                                      mat_recsize=5, mat_count=len(smens)),
                               parts=dict(catdef=Blob(pack_dctf(DEF_MESH_CAT)), catdata=Blob(cat),
                                          matdef=Blob(pack_dctf(DEF_MESH_MAT)), mat=Blob(b''.join(mrecs)),
                                          next=fsrar))], fname)
    return layout(frame_items([ftop, fsrar])), len(smens)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--csv', default=os.path.join(os.environ['KIWI_WORK'], 'idx_build/opendata/pois.csv'))
    ap.add_argument('--localities', default=os.path.join(os.environ['KIWI_WORK'], 'idx_build/opendata/localities.csv'))
    ap.add_argument('--out', required=True)
    ap.add_argument('--zone', type=int, default=1)
    ap.add_argument('--bbox', help='W,S,E,N')
    ap.add_argument('--slim', action='store_true', help='index only the full name (no word rotations)')
    ap.add_argument('--drop-generated', action='store_true', help='skip POIs whose name was generated')
    ap.add_argument('--lkid-zero', action='store_true', help='emit LKID=0 instead of omitting it')
    ap.add_argument('--ids', help="sad_ids.tsv: take city ARCDs from sad_write's assignment")
    ap.add_argument('--pinr', type=int, default=PINR_DEFAULT,
                    help='1-based INDEXDAT POI-info index of POIDTnnn (POIG / default POI)')
    ap.add_argument('--origin', default='%r,%r' % (MESH_LAT0, MESH_LON0),
                    help='ARSSR mesh origin lat,lon = PID min of the INDEXDAT ARSSR volume')
    a = ap.parse_args()
    set_origin(*(float(x) for x in a.origin.split(',')))
    pois = load_pois(a)
    os.makedirs(os.path.join(a.out, 'IDX'), exist_ok=True)
    dt, woff = build_poidt(pois, a.zone, a.lkid_zero)
    sr, st = build_poisr(pois, woff, a.zone, a.slim, a.pinr)
    ar, nm = build_arssr(pois, woff, a.zone, a.pinr)
    for n, b in (('POIDT%03d.IDX' % a.zone, dt), ('POISR%03d.IDX' % a.zone, sr), ('ARSSR001.IDX', ar)):
        with open(os.path.join(a.out, 'IDX', n), 'wb') as f:
            f.write(b)
    print('pois %d cities %d | POIDT %.2f MB | POISR %.2f MB (name recs %d, city %d, cat %d, city+cat %d)'
          ' | ARSSR %.2f MB (%d meshes)' % (len(pois), st['cities'], len(dt) / 1e6, len(sr) / 1e6, st['top'],
                                            st['city'], st['cat'], st['citycat'], len(ar) / 1e6, nm))


if __name__ == '__main__':
    main()
