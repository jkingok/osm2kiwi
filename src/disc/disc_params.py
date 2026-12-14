#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.13"
# dependencies = []
# ///
"""disc_params.py - the disc parameters: everything a map build needs from a factory disc before its last stage,
read once into a folder, so the build itself runs without the disc image.

  disc_params.py extract FACTORY.iso PARAMS_DIR      read the parameters out of a factory disc image
  disc_params.py show PARAMS_DIR                     what a parameters folder holds, in one screen
  disc_params.py compare PARAMS_A PARAMS_B           do two discs share what a common map is built on?
  disc_params.py check PARAMS_DIR FACTORY.iso        can a map built on PARAMS_DIR be finished with this disc?
  disc_params.py tag FACTORY.iso                     the disc's tag for VERSION.TXT: A13 for factory R24_V13

A parameters folder mirrors the paths on the disc, so every build step that used to read the extracted factory files
reads it unchanged:

  ALLDATA.KWI        a skeleton of the factory map file, the same size, written as a sparse file: the Data Volume and
                     Management Header Table, the parcel management frame, the parcel management information (PMIs)
                     and each parcel's header (KIWI spec 7.1.1 fields 1-14). Those are the grid the map is built on:
                     which slots hold a parcel, which are divided or integrated, each parcel's reference point.
                     Every other byte is zero: no map content and none of the Denso support records (the "tail",
                     records 4, 6, 7, 21 and 27). The tail is the only part of ALLDATA a finished disc takes from a
                     factory disc, and the last build stage takes it from each disc in turn (disc_bind.py).
  INDEXDAT.KWI, IDX/ZONESEL.IDX, IDX/ZN*SRC.IDX, IDX/ARGSR001.IDX
                     the index manifest and zone layer the index builder lays its files out by
  COVERAGE/...       the coverage pictures, whose size, header, palette and colours the new pictures reuse
  disc_params.json   where it came from (volume id, ALLDATA size), the Management Header Table, a fingerprint of the
                     parcel grid and of the parcel headers, the Denso records, and the sha256 of every file above

The folder is factory-derived: keep it in the work folder, never in the repository or a release.

`compare` and `check` answer whether one common map can be finished with several discs. A map is built on one
folder's grid and headers; finishing it with another disc (disc_bind.py) takes only that disc's Denso records, so
those may differ. A different grid or different parcel headers mean the other disc's own parcels sit elsewhere; our
map does not use them, but the difference is reported so that a car test of that disc knows what changed. Exit
status of compare/check: 0 same grid and headers, 1 they differ (the map can still be finished), 2 an error."""
import os, sys, pathlib  # noqa: E401  kiwi-tools path bootstrap: makes every src/<area>/ importable, sets KIWI_WORK
_REPO = next(p for p in pathlib.Path(__file__).resolve().parents if (p / "pyproject.toml").is_file())
sys.path[:0] = [str(d) for d in sorted((_REPO / "src").iterdir()) if d.is_dir() and str(d) not in sys.path]
os.environ.setdefault("KIWI_WORK", str(_REPO.parent))  # work folder: inputs and outputs live outside the repo
import argparse, hashlib, io, json, struct
from kiwi_levels import Alldata, U2, U4, dsa
from iso_read import ISO

FORMAT = 'kiwi-disc-params-1'
SS = 2048
INDEX_FILES = ['/INDEXDAT.KWI', '/IDX/ZONESEL.IDX', '/IDX/ARGSR001.IDX'] + \
              ['/IDX/ZN%sSRC.IDX' % z for z in ('SAD', 'ITS', 'FWY', 'POI', 'ARC')]
REC_TABLE = (2048, 40, 18)       # Management Header Table: offset, records, bytes per record (spec 5.2)


class Slice(io.RawIOBase):
    """A read-only file object over one file inside a disc image."""
    def __init__(self, f, start, size):
        self.f, self.start, self.size, self.pos = f, start, size, 0
    def readable(self): return True
    def seekable(self): return True
    def seek(self, off, whence=0):
        self.pos = off if whence == 0 else (self.pos + off if whence == 1 else self.size + off); return self.pos
    def tell(self): return self.pos
    def read(self, n=-1):
        n = self.size - self.pos if n < 0 else max(0, min(n, self.size - self.pos))
        self.f.seek(self.start + self.pos); b = self.f.read(n); self.pos += len(b); return b


def sha(b): return hashlib.sha256(b).hexdigest()


def records(head):
    """Management Header Table: {record number: dict(entry, dsa, off, size, name)} for the records in use."""
    o0, n, rl = REC_TABLE; out = {}
    for i in range(n):
        o = o0 + rl * i; v = U4(head, o)
        if v in (0, 0xffffffff): continue
        out[i + 1] = dict(entry=o, dsa=v, off=dsa(v), size=U2(head, o + 4),
                          name=head[o + 6:o + rl].rstrip(b'\0').decode('latin-1'))
    return out


def tail_records(recs, size):
    """Records stored in the Denso support tail: from record 4 to the end of the file (kiwi_compact.py)."""
    lo = recs[4]['off'] if 4 in recs else size
    return {n: r for n, r in recs.items() if n not in (1, 30) and lo <= r['off'] < size}, lo


def structure(A, size):
    """(ranges to keep in the skeleton, grid signature, header signature, per-level counts, tail info)."""
    head = A.read(0, 4096); recs = records(head)
    fsize = recs[1]['size'] * 32
    keep = [(0, A.base + fsize)]                               # head, rec30, parcel management frame (block tables in it)
    for bs in A.block_sets():
        if bs['tbl'] == 0xffffffff or bs['tbl_size'] == 0: continue
        for b in range(bs['tbl_size'] * 2 // A.blk_size):
            be = A.base + bs['tbl'] * 2 + b * A.blk_size
            pa, psz = struct.unpack('>IH', A.read(be, 6))
            if pa != 0xffffffff and psz: keep.append((dsa(pa), psz * 32))
    grid, hdrs, counts, seen = [], {}, {}, set()
    for p in A.parcels():
        h = A.read(p['off'], 64)
        hsize = U2(h, 0) * 2; nreg = U2(h, 34) if len(h) >= 36 else 0
        hlen = min(max(hsize, 36 + 4 * nreg + 36), p['size'])
        di = U2(h, 12); pid = h[2:10].hex()
        grid.append([p['level'], p['bs'], p['block'], p['row'], p['col'], list(p.get('sub', ())), pid, di])
        c = counts.setdefault(str(p['level']), dict(slots=0, parcels=0, divided=0, integrated=0))
        c['slots'] += 1
        if p['off'] in seen: continue
        seen.add(p['off']); keep.append((p['off'], hlen)); c['parcels'] += 1
        c['divided'] += bool(p['divided']); c['integrated'] += (di >> 14) == 2
        hdrs['%d:%s:%04x' % (p['level'], pid, di)] = sha(A.read(p['off'] + 2, 26))   # fields we keep (not 28-35)
    grid.sort()
    tail, tail_lo = tail_records(recs, size)
    return keep, grid, hdrs, counts, recs, tail, tail_lo


def tail_hashes(A, tail, size):
    """sha256 of each Denso record: from its start to the next record (or the end), without the zero padding."""
    starts = sorted((r['off'], n) for n, r in tail.items()); out = {}
    for i, (off, n) in enumerate(starts):
        end = starts[i + 1][0] if i + 1 < len(starts) else size
        d = hashlib.sha256(); pos = off; pend = b''
        while pos < end:
            b = A.read(pos, min(16 << 20, end - pos)); pos += len(b)
            if not b: break
            b = pend + b; t = b.rstrip(b'\0'); pend = b[len(t):]; d.update(t)
        out[str(n)] = d.hexdigest()
    return out


def merged(ranges):
    out = []
    for a, n in sorted(ranges):
        if out and a <= out[-1][1]: out[-1][1] = max(out[-1][1], a + n)
        else: out.append([a, a + n])
    return out


def read_disc(iso_path):
    """-> (params dict, alldata file object, ranges to keep, {disc path: bytes} of the small files)."""
    iso = ISO(iso_path); iso.f.seek(16 * SS); pvd = iso.f.read(SS)
    ext = iso.find('/ALLDATA.KWI')
    if not ext: sys.exit('%s: no /ALLDATA.KWI (is this a KIWI map disc image?)' % iso_path)
    f = Slice(open(iso_path, 'rb'), ext[0] * SS, ext[1]); A = Alldata(f)
    keep, grid, hdrs, counts, recs, tail, tail_lo = structure(A, ext[1])
    head = A.read(0, 4096); k = head.find(b'DATA VERSION ')
    small = {}
    for p in INDEX_FILES:
        e = iso.find(p)
        if not e: sys.exit('%s: no %s' % (iso_path, p))
        small[p] = iso.extract(*e)
    for path, size, isdir in iso.walk():
        if not isdir and path.upper().startswith('/COVERAGE/') and path.upper().endswith('.BMP'):
            small[path] = iso.extract(*iso.find(path))
    P = dict(format=FORMAT,
             source=dict(image=os.path.basename(iso_path), volume_id=pvd[40:72].decode('latin-1').strip(),
                         alldata_size=ext[1]),
             data_volume=dict(data_version=head[k + 13:k + 24].decode('latin-1') if k >= 0 else None,
                              sha256=sha(head[:REC_TABLE[0]])),
             records={str(n): dict(r, in_tail=n in tail) for n, r in sorted(recs.items())},
             tail=dict(start=tail_lo, end=ext[1], records=sorted(tail),
                       sha256=tail_hashes(A, tail, ext[1])),
             grid=dict(sha256=sha(json.dumps(grid).encode()), levels=counts),
             headers=dict(sha256=sha(json.dumps(sorted(hdrs.items())).encode()), count=len(hdrs)),
             files={p.lstrip('/'): dict(size=len(b), sha256=sha(b)) for p, b in sorted(small.items())})
    P['_grid'] = grid; P['_headers'] = hdrs
    return P, f, keep, small


def cmd_extract(a):
    P, f, keep, small = read_disc(a.iso)
    out = pathlib.Path(a.out); out.mkdir(parents=True, exist_ok=True)
    sk = out / 'ALLDATA.KWI'; size = P['source']['alldata_size']; n = 0
    with open(sk, 'wb') as w:
        w.truncate(size)                                       # sparse: only the kept ranges take room
        for lo, hi in merged(keep):
            f.seek(lo); w.seek(lo); left = hi - lo; n += left
            while left:
                b = f.read(min(left, 16 << 20)); w.write(b); left -= len(b)
    for p, b in small.items():
        dst = out / p.lstrip('/'); dst.parent.mkdir(parents=True, exist_ok=True); dst.write_bytes(b)
    grid, hdrs = P.pop('_grid'), P.pop('_headers')
    P['skeleton'] = dict(kept_bytes=n, sha256=file_sha(sk))
    (out / 'disc_params.json').write_text(json.dumps(P, indent=1) + '\n')
    (out / 'grid.json').write_text(json.dumps(dict(grid=grid, headers=hdrs)) + '\n')
    print('disc parameters of %s (volume %s) in %s' % (P['source']['image'], P['source']['volume_id'], out))
    print('  ALLDATA skeleton: %d of %d bytes kept (structure only; no map content, no Denso records)' % (n, size))
    print('  %d index manifest files, %d coverage pictures' % (
        len(INDEX_FILES), sum(1 for p in small if p.upper().startswith('/COVERAGE/'))))
    return 0


def file_sha(p):
    d = hashlib.sha256()
    with open(p, 'rb') as f:
        for b in iter(lambda: f.read(16 << 20), b''): d.update(b)
    return d.hexdigest()


def load(d):
    d = pathlib.Path(d); P = json.loads((d / 'disc_params.json').read_text())
    if P.get('format') != FORMAT: sys.exit('%s: not a %s folder' % (d, FORMAT))
    g = d / 'grid.json'
    if g.exists():
        G = json.loads(g.read_text()); P['_grid'], P['_headers'] = G['grid'], G['headers']
    return P


def cmd_show(a):
    P = load(a.params); s = P['source']
    print('%s  volume %s  ALLDATA %d bytes  data version %s' % (s['image'], s['volume_id'], s['alldata_size'],
                                                                P['data_volume']['data_version']))
    for lv, c in sorted(P['grid']['levels'].items()):
        print('  L%s: %d slots, %d parcels (%d divided, %d integrated)' % (lv, c['slots'], c['parcels'], c['divided'],
                                                                         c['integrated']))
    t = P['tail']; print('  Denso records %s: %.1f MB from offset %d' % (t['records'], (t['end'] - t['start']) / 1e6,
                                                                       t['start']))
    return 0


def differences(A, B):
    """[(severity, text)] for what a map built on A meets on disc B. severity: 'same', 'differs' (grid or headers:
    reported for the car test) or 'note' (expected to differ between editions; the last stage uses B's own)."""
    out = []
    if A['grid']['sha256'] == B['grid']['sha256']:
        out.append(('same', 'parcel grid: the same (%d levels)' % len(A['grid']['levels'])))
    else:
        for lv in sorted(set(A['grid']['levels']) | set(B['grid']['levels'])):
            a, b = A['grid']['levels'].get(lv, {}), B['grid']['levels'].get(lv, {})
            if a != b:
                out.append(('differs', 'parcel grid L%s: %s here, %s on the other disc' % (lv, fmt(a), fmt(b))))
        if '_grid' in A and '_grid' in B:
            ga, gb = {json.dumps(x) for x in A['_grid']}, {json.dumps(x) for x in B['_grid']}
            out.append(('differs', 'parcel grid: %d slots only here, %d only on the other disc' % (
                len(ga - gb), len(gb - ga))))
        elif not any(s == 'differs' for s, _ in out):
            out.append(('differs', 'parcel grid: the same counts, different slots or reference points'))
    if A['headers']['sha256'] == B['headers']['sha256']:
        out.append(('same', 'parcel headers: the same (%d parcels)' % A['headers']['count']))
    elif '_headers' in A and '_headers' in B:
        ha, hb = A['_headers'], B['_headers']
        both = set(ha) & set(hb)
        out.append(('differs', 'parcel headers: %d differ in kept fields, %d only here, %d only on the other disc' % (
            sum(ha[k] != hb[k] for k in both), len(set(ha) - both), len(set(hb) - both))))
    else:
        out.append(('differs', 'parcel headers: differ'))
    if A['data_volume'] != B['data_volume']:
        out.append(('note', 'Data Volume: differs (data version %s here, %s there); the map keeps its own' % (
            A['data_volume']['data_version'], B['data_volume']['data_version'])))
    for n in sorted(set(A['records']) | set(B['records']), key=int):
        a, b = A['records'].get(n), B['records'].get(n)
        if a is None or b is None:
            out.append(('differs', 'record %s: only on %s' % (n, 'this disc' if b is None else 'the other disc')))
        elif a['in_tail'] != b['in_tail']:
            out.append(('differs', 'record %s: in the Denso tail on one disc only' % n))
        elif a['in_tail']:
            same = A['tail']['sha256'].get(n) == B['tail']['sha256'].get(n)
            moved = a['off'] - A['tail']['start'] != b['off'] - B['tail']['start'] or a['size'] != b['size']
            if not same or moved:
                out.append(('note', 'Denso record %s: %s%s; finished with the other disc\'s own' % (
                    n, 'content differs' if not same else 'same content', ', placed differently' if moved else '')))
        elif n not in ('1', '30') and (a['size'], a['name']) != (b['size'], b['name']):
            out.append(('differs', 'record %s: %s/%d here, %s/%d there' % (n, a['name'], a['size'], b['name'], b['size'])))
    for p in sorted(set(A['files']) | set(B['files'])):
        a, b = A['files'].get(p), B['files'].get(p)
        if a != b:
            kind = 'note' if p.upper().startswith('COVERAGE/') else 'differs'
            out.append((kind, '%s: %s' % (p, 'only on one disc' if a is None or b is None else 'differs')))
    return out


def fmt(c):
    return '%d slots / %d parcels' % (c['slots'], c['parcels']) if c else 'none'


def report(A, B, label_b):
    diffs = differences(A, B)
    print('map built on %s (volume %s), finished with %s (volume %s):' % (
        A['source']['image'], A['source']['volume_id'], label_b, B['source']['volume_id']))
    for s, t in diffs: print('  %-8s %s' % (s, t))
    bad = any(s == 'differs' for s, _ in diffs)
    print('verdict: %s' % ('the grid or parcel headers differ: the map can be finished with this disc, but test it '
                           'in the car before sharing' if bad else 'one common map fits both; only the Denso '
                           'records and the pictures differ, and the last stage takes those from each disc'))
    return 1 if bad else 0


def cmd_compare(a):
    return report(load(a.a), load(a.b), load(a.b)['source']['image'])


def cmd_check(a):
    B, *_ = read_disc(a.iso)
    return report(load(a.params), B, os.path.basename(a.iso))


def disc_tag(iso_path):
    """'A13' for a factory disc whose VERSION.TXT is COMMENT=ver.R24_V13; (the factory release number, Vnn)."""
    import re
    iso = ISO(iso_path); r = iso.find('/VERSION.TXT')
    if not r: raise SystemExit('%s: no VERSION.TXT' % iso_path)
    iso.f.seek(r[0] * SS); vt = iso.f.read(r[1])
    m = re.fullmatch(rb'COMMENT=ver\.R\d\d_V(\d\d);', vt.strip())
    if not m: raise SystemExit('%s: VERSION.TXT %r is not COMMENT=ver.Rnn_Vnn;' % (iso_path, vt))
    return 'A' + m[1].decode()


def cmd_tag(a):
    print(disc_tag(a.iso)); return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0]); sub = ap.add_subparsers(dest='cmd', required=True)
    p = sub.add_parser('extract'); p.add_argument('iso'); p.add_argument('out'); p.set_defaults(fn=cmd_extract)
    p = sub.add_parser('show'); p.add_argument('params'); p.set_defaults(fn=cmd_show)
    p = sub.add_parser('compare'); p.add_argument('a'); p.add_argument('b'); p.set_defaults(fn=cmd_compare)
    p = sub.add_parser('check'); p.add_argument('params'); p.add_argument('iso'); p.set_defaults(fn=cmd_check)
    p = sub.add_parser('tag'); p.add_argument('iso'); p.set_defaults(fn=cmd_tag)
    a = ap.parse_args(); sys.exit(a.fn(a))


if __name__ == '__main__':
    main()
