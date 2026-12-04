#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.13"
# dependencies = []
# ///
"""minor.py - schema walker for the non-POI / non-address indexes
(ARCSR, FWYSR/FWYDT, ITSSR/ITSDT, FMCDT, and any other DCTR frame file).

  python3 minor.py FILE.IDX [FILE.IDX ...]   prints every (nested) frame: header,
  detail-record fields, DCTF definitions and the first decoded record of each
  data frame, plus PINR record counts.  Reads only the first few MB.
"""
import os, sys, pathlib  # noqa: E401  kiwi-tools path bootstrap: makes every src/<area>/ importable, sets KIWI_WORK
_REPO = next(p for p in pathlib.Path(__file__).resolve().parents if (p / "pyproject.toml").is_file())
sys.path[:0] = [str(d) for d in sorted((_REPO / "src").iterdir()) if d.is_dir() and str(d) not in sys.path]
os.environ.setdefault("KIWI_WORK", str(_REPO.parent))  # work folder: inputs and outputs live outside the repo
import sys
import dctr

SR_NAMES = {12: 'catdef', 20: 'catdata', 56: 'matchdef', 64: 'matchdata', 84: 'next'}


def walk(b, base, depth=0, maxdepth=3):
    pad = '  ' * depth
    ff = dctr.FrameFile(b, base=base)
    print(pad + ff.summary())
    d = ff.d
    if d.kind == 'DP':
        print(pad + '  records=%d maxrec=%dB' % (d.word(32), d.word(28) * 2))
        o, _ = ff.frame(16); df = dctr.Dctf.parse(b, o)
        print(pad + '  def:', df)
        do, _ = ff.frame(24)
        if not d.word(32): return
        try:
            r, e = dctr.decode_record(b, do, df.fields)
            print(pad + '  rec0:', short(r))
        except Exception as ex:
            print(pad + '  rec0 decode failed:', ex)
        return
    w = {i * 4 + 4: v for i, v in enumerate(d.words)}
    print(pad + '  parent=%dB option=%dB first=%dB n=%d kb=%s/%s matchrec=%dB matchn=%d' % (
        w[32] * 2, w[36] * 2, w[40] * 2, w[44], kb(w[28]), kb(w[52]), w[72] * 2, w[76]))
    for def_at, data_at in ((16, 24), (60, 68)):
        o, sz = ff.frame(def_at)
        if o is None: continue
        dfs = []
        while b[o:o + 4] == b'DCTF':
            df = dctr.Dctf.parse(b, o); dfs.append(df); o += 16 + 16 * len(df.fields)
        for df in dfs: print(pad + '  %s: %s' % (SR_NAMES[def_at - 4], df))
        do, dsz = ff.frame(data_at)
        if do is None or not dfs: continue
        try:
            pf, cf = dfs[0].split()
            r, e = dctr.decode_record(b, do, pf)
            print(pad + '  %s@0x%x %dB parent:' % (SR_NAMES[data_at - 4], do, dsz), short(r))
            if cf and r.get('SELN', 1):
                if 'SFTO' in r: e = do + r['SFTO'] * 2
                c, _ = dctr.decode_record(b, e, cf, dctr.flag_bits(r['SEFG']) if 'SEFG' in r else None)
                print(pad + '    child0:', short(c))
        except Exception as ex:
            print(pad + '  decode failed:', ex)
    no, _ = ff.frame(88)
    if no is not None and depth < maxdepth:
        walk(b, no, depth + 1)


def kb(v):
    x = v.to_bytes(4, 'big'); return x.decode('latin1') if x.isalnum() else hex(v)


def short(r):
    out = {}
    for k, v in r.items():
        if isinstance(v, bytes):
            out[k] = v.rstrip(b'\0').decode('latin1') if v.rstrip(b'\0').isascii() and len(v) > 2 else v.hex()
        elif isinstance(v, int) and v > 255: out[k] = hex(v)
        elif isinstance(v, tuple): out[k] = tuple(round(x, 5) for x in v)
        else: out[k] = v
    return out


if __name__ == '__main__':
    for fn in sys.argv[1:]:
        with open(fn, 'rb') as f: b = f.read(4 << 20)
        print('=====', fn.split('/')[-1])
        walk(b, 0)
