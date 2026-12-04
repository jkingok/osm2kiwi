#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.13"
# dependencies = []
# ///
"""dctr.py - generic reader/writer for Denso 'DCTR' index data (KIWI v1.22 ch.11).

Covers:
  * INDEXDAT.KWI  - data management frame (spec 11.A.2.1): header, title char list,
                    volume management records, POI information management records,
                    expansion field (DFDA -> DFCF -> DFC1 -> DFM2 chain).  Parse + write
                    (byte identical round trip), plus helpers to drop / retarget records.
  * IDX\\*.IDX    - search frames (DFSR/DFSA/DFSM/DFM2 + SRxx detail record) and POI info
                    frames (PINR + DPOI detail record), DCTF definition frames and a
                    definition-driven record decoder/encoder.

Conventions observed on the AU 2.30 disc (Denso), all big endian:
  * every 'D' offset and 'SWS' size is in 2-byte words.
  * PID (8 bytes) = lat,lon int32 sign-magnitude (bit31 = S / W), unit 1/2048 arc-second.
  * P6  (6 bytes) = lat,lon 24-bit sign-magnitude, unit 1/8 arc-second.
  * Storage data flags (STFG/SEFG, UB) - bits are assigned LSB first to the fields that
    follow (the spec text 11.A.1.7.1 says MSB but the data is LSB-first, cf. 11.5.10).
  * VRBL with a UH count: high nibble = byte count, low nibble = pad, then the bytes.
  * Consecutive UH/BF/NB fields are packed MSB-first inside bytes.
No external dependencies.
"""
import os, sys, pathlib  # noqa: E401  kiwi-tools path bootstrap: makes every src/<area>/ importable, sets KIWI_WORK
_REPO = next(p for p in pathlib.Path(__file__).resolve().parents if (p / "pyproject.toml").is_file())
sys.path[:0] = [str(d) for d in sorted((_REPO / "src").iterdir()) if d.is_dir() and str(d) not in sys.path]
os.environ.setdefault("KIWI_WORK", str(_REPO.parent))  # work folder: inputs and outputs live outside the repo
import struct

INVALID = 0xFFFFFFFF
U32 = struct.Struct('>I')


def u16(b, o): return (b[o] << 8) | b[o + 1]
def u32(b, o): return U32.unpack_from(b, o)[0]
def p16(v): return struct.pack('>H', v)
def p32(v): return struct.pack('>I', v & 0xFFFFFFFF)


# ---------------------------------------------------------------- coordinates
def pid_decode(raw8):
    """PID 8 bytes -> (lat_deg, lon_deg)."""
    out = []
    for v in struct.unpack('>II', raw8):
        d = (v & 0x7FFFFFFF) / 7372800.0
        out.append(-d if v & 0x80000000 else d)
    return tuple(out)


def pid_encode(lat, lon):
    r = b''
    for d in (lat, lon):
        v = int(round(abs(d) * 7372800.0))
        r += p32(v | (0x80000000 if d < 0 else 0))
    return r


def p6_decode(raw6):
    out = []
    for i in (0, 3):
        v = int.from_bytes(raw6[i:i + 3], 'big')
        d = (v & 0x7FFFFF) / 28800.0
        out.append(-d if v & 0x800000 else d)
    return tuple(out)


def p6_encode(lat, lon):
    r = b''
    for d in (lat, lon):
        v = int(round(abs(d) * 28800.0)) | (0x800000 if d < 0 else 0)
        r += v.to_bytes(3, 'big')
    return r


# ---------------------------------------------------------------- char lists
class CharList:
    """Representation-item character data list (11.2.2 13):
       UW total size (SWS) | UW offset per language (SWS from list top) | strings,
       string = UW size (SWS) + bytes (NUL padded to even).  Languages may share a string."""

    def __init__(self, strings, nlang=None):
        self.strings = list(strings)          # raw padded bytes per language

    @classmethod
    def parse(cls, b, o):
        size = u16(b, o) * 2
        first = u16(b, o + 2)
        n = first - 1                          # offsets table fills words 1..first-1
        strs = []
        for i in range(n):
            so = o + u16(b, o + 2 + 2 * i) * 2
            strs.append(bytes(b[so + 2:so + 2 + u16(b, so) * 2]))
        cl = cls(strs)
        cl.size = size
        return cl

    def text(self, lang=0):
        return self.strings[lang].rstrip(b'\0').decode('latin1')

    def build(self):
        n = len(self.strings)
        uniq, offs, body = {}, [], b''
        for s in self.strings:
            if len(s) % 2: s += b'\0'
            if s not in uniq:
                uniq[s] = 1 + n + len(body) // 2
                body += p16(len(s) // 2) + s
            offs.append(uniq[s])
        out = b''.join(p16(x) for x in offs) + body
        return p16(len(out) // 2 + 1) + out

    @classmethod
    def single(cls, text, nlang=9):
        s = text.encode('latin1')
        return cls([s + b'\0' * (len(s) % 2)] * nlang)


# ---------------------------------------------------------------- FNME address
class Fnme:
    """Additional address (11.A.2.1.2 7): UL offset(SWS) | UW name size(SWS) | name."""

    def __init__(self, offset, name):
        self.offset, self.name = offset, name   # name: str like 'IDX\\ZONESEL.IDX'

    @classmethod
    def parse(cls, b, o):
        off = u32(b, o); n = u16(b, o + 4) * 2
        f = cls(off, bytes(b[o + 6:o + 6 + n]).rstrip(b'\0').decode('latin1'))
        f.len = 6 + n
        return f

    def build(self):
        nb = self.name.encode('latin1')
        if len(nb) % 2: nb += b'\0'
        return p32(self.offset) + p16(len(nb) // 2) + nb

    def __repr__(self): return 'Fnme(%s@0x%x)' % (self.name, self.offset * 2)


# ---------------------------------------------------------------- INDEXDAT
class MgmtRecord:
    """Volume management record (11.A.2.1.2.1) or POI information management
       record (11.A.2.1.3).  Both share one layout on this disc."""
    FIX = struct.Struct('>4s4s4sII4s8s8sII')

    def __init__(self, **kw):
        self.__dict__.update(kw)

    @classmethod
    def parse(cls, b, o, size):
        (decl, func, addr_decl, exp_size, exp_off, kb, mn, mx,
         frame_size, frame_addr) = cls.FIX.unpack_from(b, o)
        title = CharList.parse(b, o + 48)
        f = Fnme.parse(b, o + frame_addr * 2)
        tail = bytes(b[o + frame_addr * 2 + f.len:o + size])
        return cls(decl=decl, func=func, addr_decl=addr_decl, exp_size=exp_size,
                   exp_off=exp_off, kb=kb, min=mn, max=mx, frame_size=frame_size,
                   title=title, target=f, tail=tail, size=size)

    def build(self, size=None):
        size = size or self.size
        tl = self.title.build()
        addr = (48 + len(tl)) // 2
        body = self.FIX.pack(self.decl, self.func, self.addr_decl, self.exp_size,
                             self.exp_off, self.kb, self.min, self.max,
                             self.frame_size, addr) + tl + self.target.build()
        if len(body) > size: raise ValueError('mgmt record overflow')
        return body + b'\0' * (size - len(body))

    @property
    def filename(self): return self.target.name

    def bbox(self): return pid_decode(self.min) + pid_decode(self.max)

    def __repr__(self):
        return '%s%s %s frame=%dB %s bbox=%s' % (
            self.decl.decode(), self.func.decode(), self.title.text(),
            self.frame_size * 2, self.target,
            ','.join('%.2f' % x for x in self.bbox()))


class ExtTable:
    """DFDA / DFCF / DFCn table frame (11.A.2.1.4): sig | 8 rsv | N | records.
       record = sig4 [MID12] SWS size | 'FNME' | UB nlen | name | UL off(SWS) | pad->4 [48 rsv]"""

    def __init__(self, sig, recs, rsv=b'\0' * 8):
        self.sig, self.recs, self.rsv = sig, recs, rsv

    @classmethod
    def parse(cls, b, o):
        sig = bytes(b[o:o + 4]); n = u32(b, o + 12); p = o + 16; recs = []
        top = sig == b'DFDA'
        for _ in range(n):
            r = {'sig': bytes(b[p:p + 4])}; q = p + 4
            if top: r['mid'] = bytes(b[q:q + 12]); q += 12
            r['size'] = u32(b, q); r['adecl'] = bytes(b[q + 4:q + 8])
            nl = b[q + 8]; r['name'] = bytes(b[q + 9:q + 9 + nl]).decode('latin1')
            q += 9 + nl; r['off'] = u32(b, q); q += 4
            ln = q - p; ln += (-ln) % 4
            r['pad'] = bytes(b[q:p + ln]); q = p + ln
            if not top: r['rsv'] = bytes(b[q:q + 48]); q += 48
            recs.append(r); p = q
        t = cls(sig, recs, bytes(b[o + 4:o + 12])); t.len = p - o
        return t

    def build(self):
        out = self.sig + self.rsv + p32(len(self.recs))
        for r in self.recs:
            x = r['sig'] + r.get('mid', b'')
            nm = r['name'].encode('latin1')
            x += p32(r['size']) + r['adecl'] + bytes([len(nm)]) + nm + p32(r['off'])
            x += r.get('pad', b'\0' * ((-len(x)) % 4))[:(-len(x)) % 4].ljust((-len(x)) % 4, b'\0')
            if 'rsv' in r: x += r['rsv']
            elif self.sig != b'DFDA': x += b'\0' * 48
            out += x
        return out


class IndexDat:
    """INDEXDAT.KWI - DCTR data management frame."""
    HDR = struct.Struct('>4s8s8s32sIIIIIIIIII')

    @classmethod
    def parse(cls, b):
        self = cls()
        (self.decl, self.version, self.date, self.copyright, self.user_size,
         self.user_off, self.exp_size, self.exp_off, nvol, self.vol_size, vol_off,
         npoi, self.poi_size, poi_off) = cls.HDR.unpack_from(b, 0)
        assert self.decl == b'DCTR'
        self.title = CharList.parse(b, 92)
        self.user = b[self.user_off * 2:self.user_off * 2 + self.user_size * 2] \
            if self.user_off != INVALID else b''
        self.volumes = [MgmtRecord.parse(b, vol_off * 2 + i * self.vol_size * 2,
                                         self.vol_size * 2) for i in range(nvol)]
        self.pois = [MgmtRecord.parse(b, poi_off * 2 + i * self.poi_size * 2,
                                      self.poi_size * 2) for i in range(npoi)]
        # expansion chain: DFDA, then every table it (transitively) points into this file
        self.ext = []
        if self.exp_off != INVALID:
            o = self.exp_off * 2
            while o < len(b):
                t = ExtTable.parse(b, o); self.ext.append(t); o += t.len
        self.trailer = b''
        return self

    def date_str(self):
        h = self.date.hex(); return '%s-%s-%s %s:%s:%s.%s' % (
            h[0:4], h[4:6], h[6:8], h[8:10], h[10:12], h[12:14], h[14:16])

    def build(self):
        title = self.title.build()
        hdr_len = 92 + len(title)
        user = self.user
        user_off = hdr_len // 2 if user else INVALID
        vol_off = (hdr_len + len(user)) // 2
        vols = b''.join(v.build(self.vol_size * 2) for v in self.volumes)
        poi_off = vol_off + len(vols) // 2
        pois = b''.join(p.build(self.poi_size * 2) for p in self.pois)
        exp_off = poi_off + len(pois) // 2
        # lay out expansion tables and patch the self-references into INDEXDAT.KWI
        ext = b''; pos = exp_off * 2; offs = []
        for t in self.ext: offs.append(pos); pos += len(t.build())
        for i, t in enumerate(self.ext[:-1]):
            for r in t.recs:
                if r['name'].upper() == 'INDEXDAT.KWI':
                    r['off'] = offs[i + 1] // 2
                    r['size'] = len(self.ext[i + 1].build()) // 2
        for t in self.ext: ext += t.build()
        exp_size = len(self.ext[0].build()) // 2 if self.ext else self.exp_size
        hdr = self.HDR.pack(self.decl, self.version, self.date, self.copyright,
                            len(user) // 2 if user else self.user_size, user_off,
                            exp_size, exp_off if self.ext else INVALID,
                            len(self.volumes), self.vol_size, vol_off,
                            len(self.pois), self.poi_size, poi_off)
        return hdr + title + user + vols + pois + ext + self.trailer

    # ---- editing helpers
    def drop_pois(self, pred):
        self.pois = [p for p in self.pois if not pred(p)]

    def keep_zone(self, zone=1):
        """keep only POI-info records whose IDX\\xxxxxNNN.IDX number == zone."""
        self.drop_pois(lambda p: p.filename[-7:-4].isdigit()
                       and int(p.filename[-7:-4]) != zone)

    def set_bbox(self, lat0, lon0, lat1, lon1, recs=None):
        for r in (recs if recs is not None else self.volumes + self.pois):
            r.min, r.max = pid_encode(lat0, lon0), pid_encode(lat1, lon1)

    def dump(self):
        print('%s ver=%r date=%s (%s) user=%d/%x exp=%dB@0x%x' % (
            self.decl.decode(), self.version.rstrip(b'\0').decode(), self.date_str(),
            self.copyright.rstrip(b'\0').decode(), self.user_size, self.user_off,
            self.exp_size * 2, self.exp_off * 2))
        print('title:', self.title.text(), '(%d langs)' % len(self.title.strings))
        for i, v in enumerate(self.volumes): print(' VOL%d' % i, v)
        for i, v in enumerate(self.pois): print(' POI%02d' % i, v)
        for t in self.ext:
            for r in t.recs:
                print(' %s %s -> %s %s@0x%x %dB' % (t.sig.decode(), r['sig'].decode(),
                      r['adecl'].decode(), r['name'], r['off'] * 2, r['size'] * 2))


# ---------------------------------------------------------------- DCTF definitions
SIZES = {'CH': 8, 'BT': 8, 'UB': 8, 'BD': 8, 'WD': 16, 'UW': 16, 'LG': 32, 'UL': 32,
         'SG': 32, 'FL': 32, 'BL': 32, 'DO': 64, 'P6': 48, 'UH': 4, 'HB': 4, 'UQ': 2,
         'QB': 2, 'BF': 1, 'NB': 1, 'MC': 8}
SIGNED = {'BT', 'WD', 'LG', 'HB', 'QB'}


class FieldDef:
    def __init__(self, raw):
        self.raw = bytes(raw)
        self.app = raw[0:4].decode('latin1'); self.desc = raw[4:8].decode('latin1')
        self.type = raw[8:10].decode('latin1')
        c = raw[10:12]
        self.ctype = c.decode('latin1') if self.desc == 'VRBL' else None
        self.count = None if self.ctype else u16(raw, 10)
        self.addl = raw[12:16]

    def __repr__(self):
        a = '' if self.addl == b'\0\0\0\0' else '[%s]' % (
            self.addl.decode('latin1') if self.addl.isalnum() else self.addl.hex())
        return '%s.%s.%s%s%s' % (self.app, self.desc, self.type,
                                 '+' + self.ctype if self.ctype else self.count, a)


class Dctf:
    """'DCTF' definition frame (11.5.1/11.5.2): sig, data type, rsv, M, M x 16B."""

    def __init__(self, fields, dtype=b'REAL', rsv=b'\0' * 4):
        self.fields, self.dtype, self.rsv = fields, dtype, rsv

    @classmethod
    def parse(cls, b, o):
        assert b[o:o + 4] == b'DCTF', b[o:o + 4]
        n = u32(b, o + 12)
        return cls([FieldDef(b[o + 16 + 16 * i:o + 32 + 16 * i]) for i in range(n)],
                   bytes(b[o + 4:o + 8]), bytes(b[o + 8:o + 12]))

    def build(self):
        return b'DCTF' + self.dtype + self.rsv + p32(len(self.fields)) + \
            b''.join(f.raw for f in self.fields)

    def split(self):
        """-> (parent_fields, child_fields).  'DCSF REAL 0 [N]' opens a child (option)
           record made of the next N fields, repeated SELN times after the parent."""
        for i, f in enumerate(self.fields):
            if f.app == 'DCSF':
                n = u32(f.addl, 0)
                return self.fields[:i], self.fields[i + 1:i + 1 + n]
        return self.fields, []

    def __repr__(self): return 'DCTF(%s)' % ' '.join(map(repr, self.fields))


class _Bits:
    def __init__(self, b, o): self.b, self.bit = b, o * 8
    def align(self): self.bit = (self.bit + 7) & ~7
    def read(self, n):
        v = 0
        for _ in range(n):
            v = (v << 1) | ((self.b[self.bit >> 3] >> (7 - (self.bit & 7))) & 1)
            self.bit += 1
        return v
    def bytes(self, n):
        self.align(); o = self.bit >> 3; self.bit += 8 * n; return bytes(self.b[o:o + n])


class _WBits:
    def __init__(self): self.out, self.acc, self.n = bytearray(), 0, 0
    def write(self, v, n):
        for i in range(n - 1, -1, -1):
            self.acc = (self.acc << 1) | ((v >> i) & 1); self.n += 1
            if self.n == 8: self.out.append(self.acc); self.acc = self.n = 0
    def align(self):
        if self.n: self.write(0, 8 - self.n)
    def bytes(self, data): self.align(); self.out += data
    def get(self): self.align(); return bytes(self.out)


def _scalar(bits, t):
    n = SIZES[t]
    if n % 8 == 0:
        raw = bits.bytes(n // 8)
        if t == 'P6': return p6_decode(raw)
        if t == 'CH': return raw
        v = int.from_bytes(raw, 'big')
    else:
        v = bits.read(n)
    if t in SIGNED and v >> (n - 1): v -= 1 << n
    return v


def flag_bits(v):
    """storage-flag value (int or list of UB) -> presence list, LSB first per byte."""
    return [(byte >> i) & 1 for byte in (v if isinstance(v, list) else [v]) for i in range(8)]


def decode_record(b, o, fields, present=None):
    """Decode one record laid out by `fields` at byte offset o.
       Returns (OrderedDict name->value, end_offset).  Absent (storage-flag) fields
       are omitted; VRBL values are raw bytes; repeated fields give lists.
       `present` = flag_bits(SEFG) of the parent when decoding option records."""
    bits = _Bits(b, o); rec = {}; present = list(present) if present else None
    for f in fields:
        if present is not None:
            if not present: present = None
            else:
                if not present.pop(0): continue
        if f.desc == 'VRBL':
            cnt = _scalar(bits, f.ctype)
            val = bits.bytes(cnt) if SIZES[f.type] == 8 else \
                [_scalar(bits, f.type) for _ in range(cnt)]
        elif f.type in SIZES:
            vals = [_scalar(bits, f.type) for _ in range(f.count or 1)] \
                if f.type != 'CH' else bits.bytes(f.count)
            val = vals[0] if isinstance(vals, list) and len(vals) == 1 else vals
        else:
            raise ValueError('type %s' % f.type)
        rec[f.app] = val
        if f.app in ('STFG', 'SEFG'):
            if f.app == 'STFG': present = flag_bits(val)
    bits.align()
    return rec, bits.bit >> 3


def encode_record(rec, fields):
    """Inverse of decode_record.  If a storage flag field is present in `rec` it is
       recomputed from which of its governed fields are in `rec`."""
    w = _WBits(); fl = list(fields)
    for i, f in enumerate(fl):
        if f.app in ('STFG', 'SEFG'):
            nb = (f.count or 1) * 8
            gov = fl[i + 1:i + 1 + nb]
            flag = sum(1 << j for j, g in enumerate(gov) if g.app in rec)
            nbytes = f.count or 1
            vals = [(flag >> (8 * k)) & 0xFF for k in range(nbytes)]
            rec[f.app] = vals[0] if nbytes == 1 else vals
    for f in fl:
        if f.app not in rec: continue
        v = rec[f.app]
        if f.desc == 'VRBL':
            items = v if isinstance(v, (bytes, bytearray)) else v
            n = len(items)
            _wscalar(w, f.ctype, n)
            if SIZES[f.type] == 8: w.bytes(bytes(items))
            else:
                for x in items: _wscalar(w, f.type, x)
        elif f.type == 'CH':
            w.bytes(bytes(v).ljust(f.count, b'\0'))
        else:
            for x in (v if isinstance(v, (list, tuple)) and f.type != 'P6' else [v]):
                _wscalar(w, f.type, x)
    return w.get()


def _wscalar(w, t, v):
    n = SIZES[t]
    if t == 'P6': w.bytes(p6_encode(*v)); return
    if v < 0: v += 1 << n
    if n % 8 == 0: w.bytes(v.to_bytes(n // 8, 'big'))
    else: w.write(v, n)


# ---------------------------------------------------------------- frame files (*.IDX)
# Address ('D') fields inside the detail record that point at FNME entries, by byte
# offset within the record.  The FNME entries follow the char list.
ADDR_FIELDS = {'SR': (16, 24, 60, 68, 88), 'DP': (16, 24)}


class Detail:
    """Detailed search information record (SRxx, 11.A.2.2.1.2) or detailed POI info
       record (DPOI, 11.4.1.2): fixed UL words, optional char list, FNME addresses."""

    def __init__(self, raw, size):
        self.sig = raw[0:4]
        self.kind = 'DP' if self.sig == b'DPOI' else 'SR'
        nfix = 92 if self.kind == 'SR' else 36
        self.words = [u32(raw, i) for i in range(4, nfix, 4)]
        self.nfix = nfix
        p = nfix
        self.title = None
        if self.kind == 'SR':
            self.title = CharList.parse(raw, nfix); p += self.title.size
        self.fnmes = {}       # byte offset of addr field -> Fnme
        order = sorted((self.word(a), a) for a in ADDR_FIELDS[self.kind]
                       if self.word(a) not in (0, INVALID) and self.word(a) * 2 < size)
        for wv, a in order:
            self.fnmes[a] = Fnme.parse(raw, wv * 2)
        end = max([wv * 2 + self.fnmes[a].len for wv, a in order] + [p])
        self.tail = bytes(raw[end:size]); self.size = size

    def word(self, off): return self.words[(off - 4) // 4]
    def set(self, off, v): self.words[(off - 4) // 4] = v & 0xFFFFFFFF

    def target(self, off):
        """(Fnme, size_bytes) for the address field at byte `off`."""
        return self.fnmes.get(off), self.word(off - 4) * 2

    def build(self):
        body = self.title.build() if self.title else b''
        pos = self.nfix + len(body); fn = b''
        for a in sorted(self.fnmes, key=lambda a: self.word(a)):
            self.set(a, (pos + len(fn)) // 2); fn += self.fnmes[a].build()
        out = self.sig + b''.join(p32(w) for w in self.words) + body + fn
        if len(out) > self.size: self.size = len(out)
        return out + self.tail[:max(0, self.size - len(out))].ljust(self.size - len(out), b'\0')


class FrameFile:
    """Any DCTR *.IDX: 16-byte frame header (sig, G, record size, record offset) +
       G detail records.  Data/definition frames are reached through the detail
       record's FNME addresses (usually back into the same file)."""

    def __init__(self, b, name=None, base=0):
        self.b = b; self.name = name; self.base = base
        self.sig = bytes(b[base:base + 4]); self.g = u32(b, base + 4)
        self.rsize = u32(b, base + 8) * 2; self.roff = u32(b, base + 12) * 2
        r0 = base + self.roff
        self.details = [Detail(b[r0 + i * self.rsize:r0 + (i + 1) * self.rsize],
                               self.rsize) for i in range(self.g)]
        self.d = self.details[0]

    @property
    def mgmt_size(self):   # size of the management frame (as INDEXDAT/ZN* record it)
        return self.roff + self.g * self.rsize

    def frame(self, addr_off, d=None):
        """bytes offset in this file of the frame addressed by detail field addr_off."""
        f, size = (d or self.d).target(addr_off)
        return (f.offset * 2, size) if f else (None, size)

    def dctf(self, addr_off=16):
        o, _ = self.frame(addr_off)
        out = []
        while o is not None and self.b[o:o + 4] == b'DCTF':
            df = Dctf.parse(self.b, o); out.append((o, df)); o += 16 + 16 * len(df.fields)
        return out

    def summary(self):
        d = self.d
        s = ['%s G=%d rec=%dB %s' % (self.sig.decode(), self.g, self.rsize, d.sig.decode())]
        if d.title: s.append('"%s"' % d.title.text())
        for a, f in sorted(d.fnmes.items()):
            s.append('@%d:%s+%dB' % (a, f, d.word(a - 4) * 2))
        return ' '.join(s)


def build_frame_file(sig, detail, frames, rsize=None):
    """Assemble header + one detail record + frames (list of (addr_field_off, bytes)).
       Frames are appended in the given order and the detail's FNME offsets/sizes
       are patched to point at them (same file)."""
    hdr_len = 16
    drec = detail.build(); rsize = rsize or len(drec)
    pos = hdr_len + rsize; blob = b''
    for a, data in frames:
        f = detail.fnmes[a]; f.offset = (pos + len(blob)) // 2
        detail.set(a - 4, len(data) // 2); blob += data
        if len(blob) % 2: blob += b'\0'
    drec = detail.build()
    return sig + p32(1) + p32(rsize // 2) + p32(8) + drec + blob


# ---------------------------------------------------------------- MC strings
def mc_decode(raw, nlang=9):
    """Multilingual char list 2 (11.5.2, 'MC') with 1-byte offsets (SWS from table top)
       pointing at UB length + chars.  -> list of bytes per language."""
    return [bytes(raw[raw[i] * 2 + 1:raw[i] * 2 + 1 + raw[raw[i] * 2]]) for i in range(nlang)]


def mc_encode(strings):
    """Inverse of mc_decode.  Distinct strings are stored sorted by bytes (as Denso
       does), each length byte on an even position, whole list padded to even."""
    n = len(strings); pos = n + (n & 1); body = b''; where = {}
    for s in sorted(set(strings)):
        where[s] = (pos + len(body)) // 2
        body += bytes([len(s)]) + s
        if len(body) % 2: body += b'\0'
    out = bytes(where[s] for s in strings) + b'\0' * (n & 1) + body
    return out


# ---------------------------------------------------------------- empty writer
def empty_frame_file(b):
    """Return a well-formed but empty version of a top-level DCTR frame file:
       same header/detail/definition frames; PINR -> 0 records, empty data frame;
       search frames -> category data = parent record with all-zero fields (SELN=0),
       matching data and next-level frame removed.  Structurally valid per spec;
       NOT verified on the head unit (prefer dropping the zone from ZN*/INDEXDAT)."""
    ff = FrameFile(b); d = ff.d
    frames = []
    for a in sorted(d.fnmes, key=lambda a: d.word(a)):
        o, sz = ff.frame(a)
        if a == 16 or a == 60:
            frames.append((a, bytes(b[o:o + sz])))
        elif a == 24 and d.kind == 'SR':
            df = Dctf.parse(b, ff.frame(16)[0]); pf, _ = df.split()
            rec = {f.app: (b'' if f.desc == 'VRBL' else
                           (b'\0' * f.count if f.type == 'CH' else
                            ((0.0, 0.0) if f.type == 'P6' else
                             ([0] * f.count if (f.count or 1) > 1 else 0))))
                   for f in pf}
            if 'SFTO' in rec:
                rec['SFTO'] = rec['SFBO'] = 0
            frames.append((a, encode_record(rec, pf)))
        elif a in (24, 68):
            frames.append((a, b''))
        else:                                   # next-level frame: drop
            del d.fnmes[a]; d.set(a - 4, 0); d.set(a, INVALID)
    if d.kind == 'DP':
        d.set(32, 0)                            # record count
    else:
        d.set(44, 0); d.set(76, 0)              # option items, matching records
        d.set(40, len(dict(frames).get(24, b'')) // 2)
    return build_frame_file(ff.sig, d, frames, ff.rsize)


# ---------------------------------------------------------------- CLI
def _main(argv):
    import os
    here = os.path.dirname(os.path.abspath(__file__))
    disc = os.environ['KIWI_WORK']
    cmd = argv[0] if argv else 'dump'
    if cmd in ('dump', 'rt', 'wa'):
        src = os.path.join(disc, 'INDEXDAT.KWI')
        b = open(src, 'rb').read(); x = IndexDat.parse(b)
        if cmd == 'dump': return x.dump()
        out = argv[1]
        if cmd == 'wa':
            zone = int(argv[2]) if len(argv) > 2 else 1
            x.keep_zone(zone)
            if '--bbox' in argv:            # shrink volume bboxes to the zone's bbox
                ref = x.pois[0]
                for v in x.volumes: v.min, v.max = ref.min, ref.max
        o = x.build(); open(out, 'wb').write(o)
        print('%s: %d bytes, %d volumes, %d POI-info records%s' % (
            out, len(o), len(x.volumes), len(x.pois), ' IDENTICAL' if o == b else ''))
        IndexDat.parse(o)                   # self-check
    elif cmd == 'summary':
        for fn in argv[1:]:
            with open(fn, 'rb') as f: print(os.path.basename(fn), FrameFile(f.read(65536)).summary())
    elif cmd == 'empty':
        with open(argv[1], 'rb') as f: b = f.read()
        open(argv[2], 'wb').write(empty_frame_file(b))
    else:
        print('usage: dctr.py dump | rt OUT | wa OUT [zone] [--bbox] | summary FILES | empty IN OUT')


if __name__ == '__main__':
    import sys
    _main(sys.argv[1:])
