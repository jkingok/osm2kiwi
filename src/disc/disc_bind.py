#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.13"
# dependencies = []
# ///
"""disc_bind.py - finish a common map file for one factory disc: add that disc's Denso support records.

  disc_bind.py COMMON_ALLDATA.KWI FACTORY.iso|FACTORY_ALLDATA.KWI OUT_ALLDATA.KWI

COMMON is the map's ALLDATA.KWI as the build makes it without a factory disc (kiwi_compact.py --drop-tail): Data
Volume, Management Header Table, parcel management frame, PMIs and our parcels, and no Denso support records (their
Management Header Table entries empty). The factory disc gives the tail of its own ALLDATA.KWI, from record 4 to the
end of the file (records 4, 6, 7, 21 and 27 and the graphics and maker data between them), copied verbatim with one
uniform shift, at the same offset mod 2048 as on that disc, right after COMMON's last parcel. The tail records'
Management Header Table entries are taken from that disc's own table and moved by the shift.

That is exactly what kiwi_compact.py does when it keeps the tail, so for the disc the parameters were read from the
result is byte for byte the file the build made before it was split, and for another edition of the disc the result
holds that edition's own support records, however they are spaced. COMMON's Data Volume is kept; bytes of it that
differ from the factory disc's (other than the DATA VERSION text) are listed, for the car test."""
import os, sys, pathlib  # noqa: E401  kiwi-tools path bootstrap: makes every src/<area>/ importable, sets KIWI_WORK
_REPO = next(p for p in pathlib.Path(__file__).resolve().parents if (p / "pyproject.toml").is_file())
sys.path[:0] = [str(d) for d in sorted((_REPO / "src").iterdir()) if d.is_dir() and str(d) not in sys.path]
os.environ.setdefault("KIWI_WORK", str(_REPO.parent))  # work folder: inputs and outputs live outside the repo
import argparse, struct
from disc_params import Slice, records, tail_records, REC_TABLE, SS
from iso_read import ISO


def dsa_of(off):
    assert off % 32 == 0
    return ((off // SS) << 8) | ((off % SS) // 32)


def open_factory(path):
    """-> (file object, size) of ALLDATA.KWI in a disc image, or of an ALLDATA.KWI file."""
    with open(path, 'rb') as f:
        f.seek(16 * SS); is_iso = f.read(6)[1:6] == b'CD001'
    if not is_iso:
        return open(path, 'rb'), os.path.getsize(path)
    e = ISO(path).find('/ALLDATA.KWI')
    if not e: sys.exit('%s: no /ALLDATA.KWI' % path)
    return Slice(open(path, 'rb'), e[0] * SS, e[1]), e[1]


def runs(a, b, skip):
    """Byte ranges [lo, hi) where a and b differ, outside skip."""
    out = []; i = 0
    while i < min(len(a), len(b)):
        if a[i] != b[i] and not skip[0] <= i < skip[1]:
            j = i
            while j < min(len(a), len(b)) and a[j] != b[j]: j += 1
            out.append((i, j)); i = j
        else:
            i += 1
    return out


def bind(common, factory, out):
    F, fsize = open_factory(factory)
    F.seek(0); fhead = bytearray(F.read(4096))
    frecs = records(fhead); tail, tail_lo = tail_records(frecs, fsize)
    if not tail: sys.exit('%s: no Denso support records (record 4) in its ALLDATA.KWI' % factory)
    csize = os.path.getsize(common)
    with open(common, 'rb') as c: head = bytearray(c.read(4096))
    crecs = records(head)
    left = sorted(n for n in tail if n in crecs)
    if left:
        sys.exit('%s still has Denso records %s: make it with kiwi_compact.py --drop-tail' % (common, left))
    cur = csize + (-csize % SS) + tail_lo % SS               # same offset mod 2048 as on the factory disc
    shift = cur - tail_lo
    o0, _, rl = REC_TABLE
    for n, r in tail.items():
        e = o0 + rl * (n - 1)
        head[e:e + rl] = fhead[e:e + rl]
        struct.pack_into('>I', head, e, dsa_of(r['off'] + shift))
    with open(common, 'rb') as c, open(out, 'wb') as w:
        w.write(head); c.seek(len(head))
        for b in iter(lambda: c.read(64 << 20), b''): w.write(b)
        w.write(bytes(cur - csize))
        F.seek(tail_lo); pos = tail_lo
        while pos < fsize:
            b = F.read(min(64 << 20, fsize - pos))
            if not b: sys.exit('%s: ALLDATA.KWI ends early' % factory)
            w.write(b); pos += len(b)
        end = fsize + shift; w.write(bytes(-end % SS))
    k = fhead.find(b'DATA VERSION ')
    diff = runs(head[:o0], fhead[:o0], (k + 13, k + 24) if k >= 0 else (0, 0))
    print('Denso records %s from %s: %.1f MB moved by %d to %d' % (
        sorted(tail), os.path.basename(factory), (fsize - tail_lo) / 1e6, shift, cur))
    if diff:
        print('Data Volume differs from the factory disc\'s at %s (the map keeps its own)' % ', '.join(
            '%d-%d' % (a, b - 1) for a, b in diff[:12]) + (' and %d more' % (len(diff) - 12) if len(diff) > 12 else ''))
    print('output', end + (-end % SS), 'bytes')
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('common'); ap.add_argument('factory'); ap.add_argument('out')
    a = ap.parse_args(); sys.exit(bind(a.common, a.factory, a.out))


if __name__ == '__main__':
    main()
