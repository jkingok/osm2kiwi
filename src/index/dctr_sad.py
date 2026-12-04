"""Generic reader for Denso/KIWI 'DCTR' index files (KIWI v1.22 ch.11).

Self-describing: data frames are laid out by 'DCTF' definition frames
(sec 11.5.1/11.5.2): M x 16-byte records
   [app sig 4][descriptor 4][type 2][count 2 | count-type 2][addl 4]
All integers big-endian.  'D' offsets and 'SWS' sizes are 2-byte words.

Empirical decoding rules (verified on the AU 2.30 disc, see SAD_FORMAT.md):
 * fields >= 1 byte start on a byte boundary; sub-byte fields (UH, UQ, BF,
   NB) are packed MSB-first and padded to a byte before the next byte field
 * VRBL fields: count-type gives the length prefix (UB = 1 byte, UH = high
   nibble of a padded byte); element type CH/BT = bytes, UL = 4-byte items
 * STFG (storage data flag, NORM UB xN): bit i (LSB-first in each byte)
   tells whether the i-th field *after* the STFG field is present
   (sec 11.5.10; note: LSB-first contradicts the spec's 'MSB first').
   Fields beyond the bit count always exist.  A later STFG starts a new run.
 * FDRL BFRL/NFRL (UB): size in SWS of previous / this record; records are
   padded to an even byte count (sec 11.5.9).  NFRL == 0 terminates a list.
 * category frames (DCSF splits parent fields from option fields): parent
   record then SELN option records, each padded to an even length.
"""
import os, sys, pathlib  # noqa: E401  kiwi-tools path bootstrap: makes every src/<area>/ importable, sets KIWI_WORK
_REPO = next(p for p in pathlib.Path(__file__).resolve().parents if (p / "pyproject.toml").is_file())
sys.path[:0] = [str(d) for d in sorted((_REPO / "src").iterdir()) if d.is_dir() and str(d) not in sys.path]
os.environ.setdefault("KIWI_WORK", str(_REPO.parent))  # work folder: inputs and outputs live outside the repo
import struct

TYPE_BITS = {'UQ': 2, 'QB': 2, 'UH': 4, 'HB': 4, 'BF': 1, 'NB': 1}
TYPE_BYTES = {'CH': 1, 'BT': 1, 'UB': 1, 'BD': 1, 'WD': 2, 'UW': 2, 'LG': 4,
              'UL': 4, 'FL': 4, 'SG': 4, 'BL': 4, 'PT': 4, 'P6': 6, 'BN': 8,
              'DO': 8, 'FD': 16}
SIGNED = {'BT', 'WD', 'LG'}


class Field:
    __slots__ = ('app', 'desc', 'typ', 'cnt', 'ctype', 'addl')

    def __init__(self, raw):
        self.app = raw[0:4].decode('latin1')
        self.desc = raw[4:8].decode('latin1')
        self.typ = raw[8:10].decode('latin1').strip()
        c = raw[10:12]
        if self.desc == 'VRBL':
            self.ctype, self.cnt = c.decode('latin1'), None
        else:
            self.ctype, self.cnt = None, struct.unpack('>H', c)[0]
        a = raw[12:16]
        self.addl = a.decode('latin1') if a.isalpha() else struct.unpack('>I', a)[0]

    def pack(self):
        c = self.ctype.encode() if self.desc == 'VRBL' else struct.pack('>H', self.cnt)
        a = self.addl.encode() if isinstance(self.addl, str) else struct.pack('>I', self.addl)
        return (self.app.encode() + self.desc.encode() + self.typ.ljust(2).encode() + c + a)

    @classmethod
    def make(cls, app, desc, typ, cnt=1, addl=0):
        raw = app.encode() + desc.encode() + typ.ljust(2).encode()
        raw += cnt.encode() if isinstance(cnt, str) else struct.pack('>H', cnt)
        raw += addl.encode() if isinstance(addl, str) else struct.pack('>I', addl)
        return cls(raw)

    def __repr__(self):
        return '%s.%s.%s.%s' % (self.app, self.desc, self.typ, self.ctype or self.cnt)


def parse_dctf(buf, off):
    """-> (list[Field], byte length of frame).  buf[off:off+4]=='DCTF'."""
    assert buf[off:off + 4] == b'DCTF', (hex(off), buf[off:off + 4])
    n = struct.unpack('>I', buf[off + 12:off + 16])[0]
    return [Field(buf[off + 16 + 16 * i: off + 32 + 16 * i]) for i in range(n)], 16 + 16 * n


def build_dctf(fields, dtype='REAL'):
    return b'DCTF' + dtype.encode() + bytes(4) + struct.pack('>I', len(fields)) + \
        b''.join(f.pack() for f in fields)


def split_category(fields):
    """category definition -> (parent fields, option fields) split at DCSF."""
    for i, f in enumerate(fields):
        if f.app == 'DCSF':
            return fields[:i], fields[i + 1:]
    return fields, []


class _Bits:
    def __init__(self, buf, pos):
        self.buf, self.byte, self.bit = buf, pos, 0

    def align(self):
        if self.bit:
            self.byte += 1
            self.bit = 0

    def bits(self, n):
        v = 0
        for _ in range(n):
            v = (v << 1) | ((self.buf[self.byte] >> (7 - self.bit)) & 1)
            self.bit += 1
            if self.bit == 8:
                self.bit = 0
                self.byte += 1
        return v

    def take(self, n):
        self.align()
        b = self.buf[self.byte:self.byte + n]
        self.byte += n
        return bytes(b)


def _int(b, signed):
    return int.from_bytes(b, 'big', signed=signed)


def decode_record(fields, buf, pos):
    """Decode one record.  Returns (dict, consumed_bytes_unpadded).
    Repeated apps get suffixes (STFG, STFG2...)."""
    r = _Bits(buf, pos)
    out = {}
    flags = None    # (bitlist, index)
    for f in fields:
        if f.app == 'DCSF':
            continue
        if flags is not None and f.app != 'STFG':
            bl, i = flags
            flags = (bl, i + 1)
            if i < len(bl) and not bl[i]:
                continue
        key = f.app
        k = 2
        while key in out:
            key = '%s%d' % (f.app, k)
            k += 1
        if f.desc == 'VRBL':
            if f.ctype in TYPE_BITS:
                n = r.bits(TYPE_BITS[f.ctype])
            else:
                n = _int(r.take(TYPE_BYTES[f.ctype]), False)
            esz = TYPE_BYTES.get(f.typ, 1)
            raw = r.take(n * esz if f.typ not in ('BT', 'CH') else n)
            if f.typ == 'CH':
                v = raw.decode('latin1')
            elif esz > 1:
                v = [_int(raw[j:j + esz], f.typ in SIGNED) for j in range(0, len(raw), esz)]
            else:
                v = raw
        elif f.typ in TYPE_BITS:
            nb = TYPE_BITS[f.typ] * f.cnt
            v = r.bits(nb)
        else:
            sz = TYPE_BYTES[f.typ]
            if f.typ == 'CH':
                v = r.take(f.cnt).decode('latin1').rstrip('\0 ')
            elif f.cnt == 1 or f.typ in ('P6', 'BN', 'FD'):
                raw = r.take(sz * f.cnt)
                v = raw if f.typ in ('P6', 'BN', 'FD') else _int(raw, f.typ in SIGNED)
            else:
                raw = r.take(sz * f.cnt)
                v = [_int(raw[j:j + sz], f.typ in SIGNED) for j in range(0, len(raw), sz)]
            if f.app == 'STFG':
                fb = raw
                flags = ([(fb[j // 8] >> (j % 8)) & 1 for j in range(8 * len(fb))], 0)
                v = fb.hex()
        out[key] = v
    r.align()
    return out, r.byte - pos


def iter_records(fields, buf, pos, end=None, count=None):
    """Iterate FDRL-linked variable-length records starting at pos.
    yields (offset, dict)."""
    n = 0
    while (end is None or pos < end) and (count is None or n < count):
        rec, used = decode_record(fields, buf, pos)
        size = rec.get('NFRL', 0) * 2 if 'NFRL' in rec else used + (used & 1)
        yield pos, rec
        n += 1
        if size == 0:
            return
        pos += size


def decode_category(parent_f, option_f, buf, pos):
    """Category table: parent record then SELN option records."""
    par, used = decode_record(parent_f, buf, pos)
    p = pos + used + (used & 1)
    opts = []
    for _ in range(par.get('SELN', 0)):
        o, u = decode_record(option_f, buf, p)
        opts.append(o)
        p += u + (u & 1)
    return par, opts, p - pos


# ---------------- encoding ----------------
class _BitW:
    def __init__(self):
        self.out = bytearray()
        self.bit = 0

    def align(self):
        self.bit = 0

    def bits(self, v, n):
        for i in range(n - 1, -1, -1):
            if self.bit == 0:
                self.out.append(0)
            self.out[-1] |= ((v >> i) & 1) << (7 - self.bit)
            self.bit = (self.bit + 1) % 8

    def put(self, b):
        self.bit = 0
        self.out += b


def encode_record(fields, rec):
    """Inverse of decode_record.  Fields missing from rec are omitted and
    their STFG bit cleared (STFG values in rec are recomputed).  FDRL fields
    BFRL/NFRL are taken from rec (caller patches NFRL via fixup).  Returns
    bytes padded to even length."""
    # compute STFG flags
    rec = dict(rec)
    stfg_idx = None
    flagbits = {}
    for i, f in enumerate(fields):
        if f.app == 'STFG':
            stfg_idx = i
            flagbits[i] = []
        elif stfg_idx is not None and f.app != 'DCSF':
            flagbits[stfg_idx].append(1 if f.app in rec else 0)
    w = _BitW()
    for i, f in enumerate(fields):
        if f.app == 'DCSF':
            continue
        if f.app == 'STFG':
            nbytes = f.cnt
            bl = flagbits[i][:8 * nbytes]
            fb = bytearray(nbytes)
            for j, b in enumerate(bl):
                fb[j // 8] |= b << (j % 8)
            w.put(bytes(fb))
            continue
        if f.app not in rec:
            continue
        v = rec[f.app]
        if f.desc == 'VRBL':
            if f.typ == 'CH':
                raw = v.encode('latin1') if isinstance(v, str) else bytes(v)
                n = len(raw)
            elif f.typ == 'BT':
                raw = bytes(v)
                n = len(raw)
            else:
                esz = TYPE_BYTES[f.typ]
                raw = b''.join(int(x).to_bytes(esz, 'big', signed=f.typ in SIGNED) for x in v)
                n = len(v)
            if f.ctype in TYPE_BITS:
                w.bits(n, TYPE_BITS[f.ctype])
            else:
                w.put(n.to_bytes(TYPE_BYTES[f.ctype], 'big'))
            w.put(raw)
        elif f.typ in TYPE_BITS:
            w.bits(v, TYPE_BITS[f.typ] * f.cnt)
        else:
            sz = TYPE_BYTES[f.typ]
            if f.typ == 'CH':
                w.put(v.encode('latin1').ljust(f.cnt, b'\0'))
            elif f.typ in ('P6', 'BN', 'FD'):
                w.put(bytes(v))
            elif isinstance(v, list):
                w.put(b''.join(int(x).to_bytes(sz, 'big', signed=f.typ in SIGNED) for x in v))
            else:
                w.put(int(v).to_bytes(sz * f.cnt, 'big', signed=f.typ in SIGNED))
    b = bytes(w.out)
    return b + b'\0' * (len(b) & 1)


def encode_linked(fields, recs):
    """Encode a list of FDRL-linked records: BFRL = SWS size of previous
    record (0 for the first), NFRL = own SWS size, except the last record
    whose NFRL = 0 (ends the list, as on the disc).  -> list of bytes"""
    out = []
    prev = 0
    for k, rec in enumerate(recs):
        rec = dict(rec, BFRL=prev, NFRL=0)
        b = encode_record(fields, rec)
        n = len(b) // 2
        assert n < 256, 'record too long for UB FDRL'
        if k < len(recs) - 1:
            rec['NFRL'] = n
            b = encode_record(fields, rec)
        out.append(b)
        prev = n
    return out


# ---------------- coordinates ----------------
def p6_decode(b):
    """'P6' 6-byte position: 24-bit lat (bit23 = south) then 24-bit lon
    (bit23 = west), units 1/8 arc-second.  -> (lat, lon) degrees."""
    la = int.from_bytes(b[0:3], 'big')
    lo = int.from_bytes(b[3:6], 'big')
    lat = (la & 0x7fffff) / 28800.0 * (-1 if la & 0x800000 else 1)
    lon = (lo & 0x7fffff) / 28800.0 * (-1 if lo & 0x800000 else 1)
    return lat, lon


def p6_encode(lat, lon):
    la = int(round(abs(lat) * 28800)) | (0x800000 if lat < 0 else 0)
    lo = int(round(abs(lon) * 28800)) | (0x800000 if lon < 0 else 0)
    return la.to_bytes(3, 'big') + lo.to_bytes(3, 'big')


def pid_decode(b):
    """8-byte PID (lat word pair, lon word pair) per HANDOFF."""
    res = []
    for k in (0, 4):
        w0, w1 = struct.unpack('>HH', b[k:k + 4])
        sec = ((w0 & 0x7fff) << 5) | (w1 >> 11)
        e = (w1 >> 8) & 7
        v = (sec + e / 8.0) / 3600.0
        res.append(-v if w0 & 0x8000 else v)
    return tuple(res)


# ---------------- frame-level helpers ----------------
def fnme(buf, rec_top, d):
    """Resolve an 'FNME' address: D (SWS from record top) -> entry
    [LG offset SWS from file top][UW name length SWS][name]. -> (byteoff, name)"""
    if d in (0, 0xffffffff):
        return None, None
    p = rec_top + 2 * d
    off, nl = struct.unpack('>IH', buf[p:p + 6])
    name = bytes(buf[p + 6:p + 6 + 2 * nl]).rstrip(b'\0').decode('latin1')
    return 2 * off, name


def mlstring(buf, p):
    """Representation-item character info list (ML): [SWS size][8 x D lang
    offsets][N len SWS? + string].  Returns first language string."""
    size = struct.unpack('>H', buf[p:p + 2])[0]
    o = struct.unpack('>H', buf[p + 2:p + 4])[0]
    q = p + 2 * o
    n = struct.unpack('>H', buf[q:q + 2])[0]
    return bytes(buf[q + 2:q + 2 + 2 * n]).rstrip(b'\0').decode('latin1'), 2 * size
