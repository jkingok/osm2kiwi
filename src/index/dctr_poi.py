"""Generic DCTR (KIWI ch.11 index data) helpers: definition frames, address
descriptors, self-describing record decode/encode, P6 coordinates, MC strings.

Big-endian throughout.  "D"/"SWS" values are 2-byte words.
Shared by poi.py / poi_write.py; written so address/zone decoders can reuse it.
"""
import os, sys, pathlib  # noqa: E401  kiwi-tools path bootstrap: makes every src/<area>/ importable, sets KIWI_WORK
_REPO = next(p for p in pathlib.Path(__file__).resolve().parents if (p / "pyproject.toml").is_file())
sys.path[:0] = [str(d) for d in sorted((_REPO / "src").iterdir()) if d.is_dir() and str(d) not in sys.path]
os.environ.setdefault("KIWI_WORK", str(_REPO.parent))  # work folder: inputs and outputs live outside the repo
import struct

# ---------------------------------------------------------------- field defs
TYPE_BITS = {'UH': 4, 'HB': 4, 'UQ': 2, 'QB': 2, 'BF': 1, 'NB': 1,
             'CH': 8, 'UB': 8, 'BT': 8, 'BD': 8, 'MC': 8,
             'UW': 16, 'WD': 16, 'UL': 32, 'LG': 32, 'SG': 32, 'FL': 32,
             'BL': 32, 'P6': 48, 'VD': 0}
SIGNED = {'BT', 'WD', 'LG', 'HB', 'QB'}


class FieldDef:
    __slots__ = ('app', 'desc', 'typ', 'count', 'cnttype', 'addl')

    def __init__(self, app, desc, typ, count=1, cnttype=None, addl=b'\0\0\0\0'):
        self.app, self.desc, self.typ = app, desc, typ
        self.count, self.cnttype, self.addl = count, cnttype, addl

    @property
    def vrbl(self):
        return self.desc == 'VRBL'

    def pack(self):
        cnt = self.cnttype.encode() if self.vrbl else struct.pack('>H', self.count)
        return (self.app.encode() + self.desc.encode() +
                (self.typ.encode() if self.typ else b'\0\0') + cnt + self.addl)

    def __repr__(self):
        a = '' if self.addl == b'\0\0\0\0' else '[%s]' % (
            self.addl.decode('latin1') if self.addl.isalpha() else self.addl.hex())
        c = '+' + self.cnttype if self.vrbl else str(self.count)
        return '%s.%s.%s%s%s' % (self.app, self.desc, self.typ, c, a)


def read_dctf(buf, off):
    """Parse a 'DCTF' definition frame at byte offset off -> (kind, [FieldDef])."""
    assert buf[off:off + 4] == b'DCTF', buf[off:off + 4]
    kind = buf[off + 4:off + 8].decode('latin1')
    n = struct.unpack_from('>I', buf, off + 12)[0]
    out = []
    for i in range(n):
        r = buf[off + 16 + 16 * i: off + 32 + 16 * i]
        app, desc = r[0:4].decode('latin1'), r[4:8].decode('latin1')
        typ = r[8:10].decode('latin1').strip('\0 ')
        if desc == 'VRBL':
            out.append(FieldDef(app, desc, typ, 0, r[10:12].decode('latin1'), r[12:16]))
        else:
            out.append(FieldDef(app, desc, typ, struct.unpack('>H', r[10:12])[0], None, r[12:16]))
    return kind, out


def pack_dctf(fields, kind='REAL'):
    return (b'DCTF' + kind.encode() + b'\0' * 4 + struct.pack('>I', len(fields)) +
            b''.join(f.pack() for f in fields))


def split_options(fields):
    """Split a definition list at 'DCSF' -> (parent_fields, option_fields)."""
    for i, f in enumerate(fields):
        if f.app == 'DCSF':
            return fields[:i], fields[i + 1:]
    return fields, []


# ---------------------------------------------------------------- addresses
def read_addr(buf, base, dword):
    """Address declaration: at base+2*dword: UL offset(words) UW namelen(words) name.
    Returns (byte_offset_in_named_file, filename)."""
    p = base + 2 * dword
    off, nl = struct.unpack_from('>IH', buf, p)
    return off * 2, buf[p + 6:p + 6 + 2 * nl].decode('latin1')


def pack_addr(byte_off, fname):
    n = fname.encode('latin1')
    if len(n) & 1:
        n += b'\0'
    return struct.pack('>IH', byte_off // 2, len(n) // 2) + n


# ---------------------------------------------------------------- frame header
SRCH_REC = ['decl', 'exsize', 'exoff', 'catdef_size', 'catdef_addr', 'catdata_size',
            'catdata_addr', 'kbd', 'parent_size', 'option_size', 'first_size',
            'first_nopt', 'first_off', 'first_kbd', 'matdef_size', 'matdef_addr',
            'mat_size', 'mat_addr', 'mat_recsize', 'mat_count', 'poi_serial',
            'next_size', 'next_addr']
POI_REC = ['decl', 'exsize', 'exoff', 'def_size', 'def_addr', 'data_size',
           'data_addr', 'recsize', 'count']


def _fields(buf, p, names):
    out = {}
    for i, n in enumerate(names):
        v = buf[p + 4 * i:p + 4 * i + 4]
        out[n] = v.decode('latin1') if n in ('decl', 'kbd', 'first_kbd') else struct.unpack('>I', v)[0]
    return out


def read_frame(buf, top=0):
    """Read a search-frame / POI-frame management header ('DFSR','DFSM','DFSA','PINR'...)
    at byte offset top.  Address fields are resolved to (byte_off, file)."""
    sig = buf[top:top + 4].decode('latin1')
    g, xs, xo = struct.unpack_from('>III', buf, top + 4)
    recs = []
    for i in range(g):
        p = top + 2 * xo + i * 2 * xs
        names = POI_REC if buf[p:p + 4] == b'DPOI' else SRCH_REC
        r = _fields(buf, p, names)
        r['_pos'] = p
        for k in list(r):
            if k.endswith('_addr') and r[k] not in (0, 0xffffffff):
                r[k.replace('_addr', '')] = read_addr(buf, p, r[k])
        if names is SRCH_REC:
            r['label'] = mc_strings(buf, p + 92, cnt_bytes=2)
        recs.append(r)
    return {'sig': sig, 'count': g, 'recsize_w': xs, 'recoff_w': xo, 'recs': recs}


# ---------------------------------------------------------------- strings
def mc_strings(buf, p, cnt_bytes=1, nlang=None):
    """Multilingual character list (MC).  Layout seen on disc:
       size(cnt_bytes) + per-language offset (cnt_bytes each, in words from the size
       field) ; string at base+2*off+(cnt_bytes==1) is len(byte/word)+chars.
       Returns list of strings per language."""
    if cnt_bytes == 1:
        size = buf[p]
        offs = []
        q = p + 1
        # offsets until first string start
        first = None
        while first is None or q < first:
            o = buf[q]
            offs.append(o)
            s = p + 2 * o + 1
            first = s if first is None else min(first, s)
            q += 1
            if nlang and len(offs) == nlang:
                break
        res = []
        for o in offs:
            s = p + 2 * o + 1
            res.append(buf[s + 1:s + 1 + buf[s]].decode('latin1'))
        return res
    else:  # word variant used in detailed records: size, offs.., strings with UW len
        size = struct.unpack_from('>H', buf, p)[0]
        offs = []
        q = p + 2
        first = None
        while first is None or q < first:
            o = struct.unpack_from('>H', buf, q)[0]
            offs.append(o)
            s = p + 2 * o
            first = s if first is None else min(first, s)
            q += 2
        res = []
        for o in offs:
            s = p + 2 * o
            n = struct.unpack_from('>H', buf, s)[0]
            res.append(buf[s + 2:s + 2 + 2 * n].rstrip(b'\0').decode('latin1'))  # len in words
        return res


def pack_mc1(strings):
    """Build MC (UB-count) block incl. leading size byte; dedups identical strings."""
    n = len(strings)
    hdr = 1 + n
    uniq = sorted(set(strings))
    body = bytearray()
    pos = {}
    start = hdr
    for s in uniq:
        if (start + len(body)) % 2 == 0:  # length byte must be at odd position
            body += b'\0'
        pos[s] = (start + len(body) - 1) // 2
        e = s.encode('latin1')
        body += bytes([len(e)]) + e
    blk = bytes([hdr - 1 + len(body)]) + bytes(pos[s] for s in strings) + bytes(body)
    return blk


# ---------------------------------------------------------------- P6 coordinates
def p6_decode(b):
    """P6 = 48 bits: S(1) lat(23, 1/8 arc-sec) lon(24, 1/8 arc-sec; top bit = West?)."""
    w = int.from_bytes(b[:6], 'big')
    lat = ((w >> 24) & 0x7fffff) / 28800.0
    lon = (w & 0xffffff)
    west = lon & 0x800000
    lon = (lon & 0x7fffff) / 28800.0
    return (-lat if w >> 47 else lat), (-lon if west else lon)


def p6_encode(lat, lon):
    la = int(round(abs(lat) * 28800)) & 0x7fffff
    lo = int(round(abs(lon) * 28800)) & 0x7fffff
    w = ((1 << 47) if lat < 0 else 0) | (la << 24) | ((0x800000 if lon < 0 else 0) | lo)
    return w.to_bytes(6, 'big')


# ---------------------------------------------------------------- bit reader/writer
class BitReader:
    def __init__(self, buf, pos):
        self.buf, self.bit = buf, pos * 8

    def align(self):
        self.bit = (self.bit + 7) & ~7

    def read(self, nbits):
        if not (self.bit & 7) and not (nbits & 7):  # byte-aligned fast path
            p = self.bit >> 3
            self.bit += nbits
            return int.from_bytes(self.buf[p:p + (nbits >> 3)], 'big')
        v = 0
        for _ in range(nbits):  # fine for our field sizes
            byte = self.buf[self.bit >> 3]
            v = (v << 1) | ((byte >> (7 - (self.bit & 7))) & 1)
            self.bit += 1
        return v

    def bytes(self, n):
        self.align()
        p = self.bit >> 3
        self.bit += 8 * n
        return self.buf[p:p + n]

    @property
    def pos(self):
        return (self.bit + 7) >> 3


class BitWriter:
    def __init__(self):
        self.out, self.nbit = bytearray(), 0

    def align(self):
        while self.nbit & 7:
            self.write(0, 1)

    def write(self, v, nbits):
        if not (self.nbit & 7) and not (nbits & 7):  # byte-aligned fast path
            self.out += v.to_bytes(nbits >> 3, 'big')
            self.nbit += nbits
            return
        for i in range(nbits - 1, -1, -1):
            if not self.nbit & 7:
                self.out.append(0)
            if (v >> i) & 1:
                self.out[-1] |= 0x80 >> (self.nbit & 7)
            self.nbit += 1

    def bytes(self, b):
        self.align()
        self.out += b
        self.nbit += 8 * len(b)

    def getvalue(self, even=True):
        self.align()
        if even and len(self.out) & 1:
            self.out.append(0)
        return bytes(self.out)


def _sign(v, bits):
    return v - (1 << bits) if v >> (bits - 1) else v


def _read_item(br, typ):
    nb = TYPE_BITS[typ]
    if nb >= 8:
        br.align()
        if typ == 'P6':
            return br.bytes(6)
    v = br.read(nb)
    return _sign(v, nb) if typ in SIGNED else v


def decode_fields(fields, buf, pos):
    """Decode one record laid out by `fields` (a definition list, no DCSF).
    Honors storage-data flags (STFG/SEFG, LSB-first over following fields),
    VRBL counts, sub-byte packing (nibbles packed MSB-first, byte types aligned).
    Returns (dict app->value, end_pos (byte, even-aligned not applied))."""
    br = BitReader(buf, pos)
    rec = {}
    present = None  # list of bools for following fields
    pi = 0
    for f in fields:
        if present is not None and pi < len(present):
            ok = present[pi]
            pi += 1
            if not ok:
                continue
        if f.vrbl:
            n = _read_item(br, f.cnttype)
            if f.typ in ('CH', 'MC'):
                br.align()
                raw = br.bytes(n)
                # MC keeps its leading size byte so mc_strings(val, 0) works
                val = raw.decode('latin1') if f.typ == 'CH' else bytes([n]) + raw
            elif f.typ in ('BT',) and f.cnttype == 'UH':  # compressed blobs (CMP6/CMUL)
                val = br.bytes(n)
            else:
                val = [_read_item(br, f.typ) for _ in range(n)]
            rec[f.app] = val
        elif f.typ == 'BF' or f.typ == 'NB':
            rec[f.app] = br.read(f.count)
        elif f.typ == 'CH':
            rec[f.app] = br.bytes(f.count).decode('latin1')
        elif f.typ == 'P6':
            rec[f.app] = _read_item(br, 'P6')
        else:
            vals = [_read_item(br, f.typ) for _ in range(max(f.count, 1))]
            if f.typ == 'SG':
                vals = [v.to_bytes(4, 'big').decode('latin1') for v in vals]
            rec[f.app] = vals[0] if len(vals) == 1 else vals
        if f.app in ('STFG', 'SEFG'):
            v = rec[f.app]
            bs = v if isinstance(v, list) else [v]
            present = [bool((b >> i) & 1) for b in bs for i in range(8)]
            pi = 0
            rec['_' + f.app] = bs
    br.align()
    return rec, br.pos


def encode_fields(fields, rec):
    """Inverse of decode_fields.  rec must contain STFG list (or it is computed
    from which following fields exist in rec).  FDRL fields are left as given."""
    bw = BitWriter()
    present = None
    pi = 0
    for idx, f in enumerate(fields):
        if present is not None and pi < len(present):
            ok = present[pi]
            pi += 1
            if not ok:
                continue
        if f.app in ('STFG', 'SEFG'):
            n = max(f.count, 1)
            follow = fields[idx + 1: idx + 1 + 8 * n]
            bits = [ff.app in rec for ff in follow] + [False] * (8 * n - len(follow))
            bs = [sum(1 << i for i in range(8) if bits[8 * k + i]) for k in range(n)]
            present = bits
            pi = 0
            val = bs if n > 1 else bs[0]
        else:
            val = rec.get(f.app, 0)
        nb = TYPE_BITS.get(f.typ, 8)
        if f.vrbl:
            if f.typ == 'MC':  # value includes its size byte
                _write_item(bw, f.cnttype, val[0])
                bw.bytes(val[1:])
            elif f.typ == 'CH' or (f.typ == 'BT' and f.cnttype == 'UH'):
                raw = val.encode('latin1') if isinstance(val, str) else bytes(val)
                _write_item(bw, f.cnttype, len(raw))
                bw.bytes(raw)
            else:
                _write_item(bw, f.cnttype, len(val))
                for v in val:
                    _write_item(bw, f.typ, v)
                if TYPE_BITS[f.typ] < 8:  # BCD-style nibble lists are padded with 1-bits (0xF)
                    while bw.nbit & 7:
                        bw.write(1, 1)
        elif f.typ in ('BF', 'NB'):
            bw.write(val, f.count)
        elif f.typ == 'CH':
            bw.bytes(val.encode('latin1').ljust(f.count, b'\0'))
        elif f.typ == 'P6':
            bw.bytes(val)
        else:
            vals = val if isinstance(val, list) else [val]
            for v in vals:
                if isinstance(v, str):  # SG signature
                    v = int.from_bytes(v.encode('latin1'), 'big')
                _write_item(bw, f.typ, v)
    return bw.getvalue()


def _write_item(bw, typ, v):
    nb = TYPE_BITS[typ]
    if nb >= 8:
        bw.align()
    bw.write(v & ((1 << nb) - 1), nb)
