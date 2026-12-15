#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.13"
# dependencies = []
# ///
"""selftest_disc_params.py [TMPDIR] - check disc_params.py, kiwi_compact.py --drop-tail and disc_bind.py on synthetic
discs (no factory data): building the map on the disc parameters and adding the Denso records at the end gives the
same ALLDATA.KWI, byte for byte, as building it on the factory disc's own ALLDATA.KWI.

Makes three small fake factory disc images with iso_build.py, each with a structurally valid ALLDATA.KWI (two levels,
block sets, PMIs, a divided parcel, an integrated parcel, the Denso records 4, 6, 7, 21 and 27 after the parcels),
index manifest files and coverage pictures:
  2900  the disc the parameters are read from;
  3100  the same grid, the Denso records further on (more padding before them);
  2410  like the 2014 disc against the 2017 one: one parcel fewer, the Denso records spaced differently and record 21
        holding other bytes.
Then it checks that:
  1. the parameters' ALLDATA skeleton is the factory file's size, gives the same parcel geometry, and holds none of
     the parcel content or Denso records;
  2. a build on the factory file (the stages as they were: compact with the tail, region references, compact again)
     and a build on the skeleton (compact --drop-tail twice, then disc_bind.py with the 2900 image) give the same file;
  3. disc_bind.py with the 3100 and 2410 images gives files whose map part is the same and whose Denso records are
     each disc's own, found through the file's own Management Header Table;
  4. compare/check: 2900 and 3100 share grid and headers (exit 0), 2410 differs (exit 1) with the records noted.
Exit 0 = all passed."""
import os, sys, pathlib  # noqa: E401  kiwi-tools path bootstrap: makes every src/<area>/ importable, sets KIWI_WORK
_REPO = next(p for p in pathlib.Path(__file__).resolve().parents if (p / "pyproject.toml").is_file())
sys.path[:0] = [str(d) for d in sorted((_REPO / "src").iterdir()) if d.is_dir() and str(d) not in sys.path]
os.environ.setdefault("KIWI_WORK", str(_REPO.parent))  # work folder: inputs and outputs live outside the repo
sys.path.insert(0, str(_REPO / "pipelines" / "release"))
import hashlib, random, shutil, struct, subprocess, tempfile
from selftest_release import Files, node, build, fake_volume, bmp
from kiwi_levels import Alldata, U2, parcel_geometry
from kiwi_build_levels import parcel

SS = 2048
HERE = pathlib.Path(__file__).resolve().parent
PY = sys.executable


def dsa_of(off): return ((off // SS) << 8) | ((off % SS) // 32)
def pad(b, n): return b + bytes(-len(b) % n)
def P3(deg):
    v = int(round(abs(deg) * 3600 * 8)); return (v | (0x800000 if deg < 0 else 0)).to_bytes(3, 'big')


LEVELS = [  # num, bs, blk, par
    (0, (1, 1), (2, 2), (2, 2)),
    (1, (1, 1), (1, 1), (2, 2)),
]


def kiwi_alldata(edition):
    """A structurally valid ALLDATA.KWI (KIWI spec 5.2 head, 6 parcel management, 7.1.1 parcel headers)."""
    r = random.Random(11)
    nlv, lsz, bsz, bksz = len(LEVELS), 40, 10, 6
    o_bs = 30 + nlv * lsz
    o_tbl = o_bs + nlv * bsz
    tables, tbl_at = bytearray(), {}
    for i, (num, bs, blk, par) in enumerate(LEVELS):
        tbl_at[i] = o_tbl + len(tables); tables += bytes(blk[0] * blk[1] * bksz)
    frame = bytearray(o_tbl + len(tables)); frame = bytearray(pad(bytes(frame), 32))
    struct.pack_into('>H', frame, 0, (o_tbl) // 2)
    frame[8:11], frame[11:14], frame[14:17], frame[17:20] = P3(-50 + 256 / 3), P3(-50.0), P3(90.0), P3(218.0)
    struct.pack_into('>HHHHH', frame, 20, lsz // 2, bsz // 2, bksz // 2, nlv, nlv)
    for i, (num, bs, blk, par) in enumerate(LEVELS):
        o = 30 + i * lsz
        struct.pack_into('>HH', frame, o, (num << 10) | 0x11, 3)
        struct.pack_into('>5I', frame, o + 4, 1000 * (i + 1), *[0xffffffff] * 4)
        frame[o + 24:o + 36] = bytes([bs[0] - 1, bs[1] - 1, blk[0] - 1, blk[1] - 1, par[0] - 1, par[1] - 1, 1, 1, 1, 1, 1, 1])
        struct.pack_into('>HI', frame, o_bs + i * bsz, (num << 10) | 0, tbl_at[i] // 2)
        struct.pack_into('>I', frame, o_bs + i * bsz + 6, blk[0] * blk[1] * bksz // 2)
    base = 4096 + SS
    fsize = len(frame)
    pmi_start = base + fsize; pmi_start += -pmi_start % SS
    body = bytearray()                       # PMIs, then parcels, from pmi_start

    def new_parcel(level, pidn, di=0):
        nreg = 1; hsize = 36 + 4 * nreg + 36
        h = bytearray(hsize); struct.pack_into('>H', h, 0, hsize // 2)
        struct.pack_into('>4H', h, 2, 0x0100 + pidn, 0x0800, 0x0200 + pidn, 0x1000)
        struct.pack_into('>H', h, 12, di); h[14:28] = r.randbytes(14)
        struct.pack_into('>H', h, 34, nreg); h[36:40] = r.randbytes(4)
        return pad(bytes(h) + r.randbytes(r.randrange(200, 3000)), 32)

    # slots: level -> block -> [(row, col): spec]; spec = ('p', n) parcel / ('i', n) integrated (shared) / ('d', [...])
    plan = {0: {}, 1: {}}
    n = 0
    for b in range(4):
        for rc in [(0, 0), (0, 1), (1, 0), (1, 1)]:
            n += 1
            if edition == 3 and (b, rc) == (3, (1, 1)): continue          # one parcel fewer on the 2014-like disc
            if (b, rc) == (0, (1, 1)): continue                            # an empty slot
            plan[0].setdefault(b, {})[rc] = ('d', [1, 1, 0, 1]) if (b, rc) == (1, (0, 0)) else (
                ('i', 'I1') if (b, rc) in ((2, (0, 0)), (2, (0, 1))) else ('p', n))
    plan[1][0] = {rc: ('p', 100 + k) for k, rc in enumerate([(0, 0), (0, 1), (1, 0), (1, 1)])}
    parcels = []                             # (level, block, rc, sub, bytes) placed later
    shared = {}
    pmis = []
    for lv, (num, bs, blk, par) in enumerate(LEVELS):
        for b in range(blk[0] * blk[1]):
            slots = plan[lv].get(b)
            if not slots: pmis.append((lv, b, None)); continue
            pmis.append((lv, b, slots))
    # lay out PMIs first (their sizes do not depend on parcel offsets), then parcels; fill addresses after
    pmi_bytes, pmi_off = {}, {}
    for lv, b, slots in pmis:
        if slots is None: continue
        par = LEVELS[lv][3]; rec = 6
        pmi = bytearray(4 + par[0] * par[1] * rec); struct.pack_into('>HH', pmi, 0, 0, 0xffff)
        for k in range(par[0] * par[1]): struct.pack_into('>IH', pmi, 4 + k * rec, 0xffffffff, 0)
        subs = {}
        for (row, col), spec in slots.items():
            if spec[0] == 'd':
                so = len(pmi); pmi += bytes(4 + 4 * rec)
                struct.pack_into('>HH', pmi, so, 1 << 8, 0)
                for q in range(4): struct.pack_into('>IH', pmi, so + 4 + q * rec, 0xffffffff, 0)
                subs[(row, col)] = so
        pmi_bytes[(lv, b)] = (pmi, subs)
    cur = pmi_start
    for k in sorted(pmi_bytes):
        pmi_off[k] = cur; cur += len(pad(bytes(pmi_bytes[k][0]), 32))
    cur += -cur % SS
    entries = []                             # (pmi key, entry offset in pmi, parcel offset, size)
    for lv, b, slots in pmis:
        if slots is None: continue
        pmi, subs = pmi_bytes[(lv, b)]; par = LEVELS[lv][3]
        for (row, col), spec in sorted(slots.items()):
            po = 4 + (row * par[1] + col) * 6
            if spec[0] == 'd':
                so = subs[(row, col)]; struct.pack_into('>IH', pmi, po, so // 2, 0)
                for q, on in enumerate(spec[1]):
                    if not on: continue
                    pb = new_parcel(lv, 50 + q); parcels.append((cur, pb)); entries.append(((lv, b), so + 4 + q * 6, cur, len(pb)))
                    cur += len(pb)
            elif spec[0] == 'i':
                if spec[1] not in shared:
                    pb = new_parcel(lv, 77, di=(2 << 14) | 1); parcels.append((cur, pb)); shared[spec[1]] = (cur, len(pb)); cur += len(pb)
                off, sz = shared[spec[1]]; entries.append(((lv, b), po, off, sz))
            else:
                pb = new_parcel(lv, spec[1]); parcels.append((cur, pb)); entries.append(((lv, b), po, cur, len(pb))); cur += len(pb)
    for key, po, off, sz in entries:
        struct.pack_into('>IH', pmi_bytes[key][0], po, dsa_of(off), sz // 32)
    for (lv, b), off in pmi_off.items():
        pmi = pad(bytes(pmi_bytes[(lv, b)][0]), 32)
        struct.pack_into('>IH', frame, tbl_at[lv] + b * 6, dsa_of(off), len(pmi) // 32)
    for lv, b, slots in pmis:
        if slots is None: struct.pack_into('>IH', frame, tbl_at[lv] + b * 6, 0xffffffff, 0)
    # the Denso support records after the parcels (selftest_release.kiwi_alldata's spacing per edition)
    r2 = random.Random(13)                   # the same support records on every edition, except record 21 on 2410
    recs = {4: r2.randbytes(11296), 6: r2.randbytes(3000), 7: r2.randbytes(60 * SS + 448), 21: r2.randbytes(5000), 27: r2.randbytes(4704)}
    if edition == 3: recs[21] = recs[21][:1000] + bytes(912) + recs[21][1912:]
    lo = 1312 if edition == 3 else 672
    gaps = {4: 1888, 6: 64, 7: 640, 21: 992} if edition == 3 else {4: 96, 6: 2016, 7: 640, 21: 2976}
    t = cur + (3 * SS if edition == 2 else 0); pos = t + (-t % SS) + lo; at = {}
    tail = bytearray(); p = pos
    for k, b in recs.items():
        at[k] = p; chunk = b + bytes(gaps.get(k, 0)); chunk += bytes(-(p + len(chunk)) % 32); tail += chunk; p += len(chunk)
    end = p + (-p % SS)
    out = bytearray(end)
    head = bytearray(r2.randbytes(2048)); head[100:124] = b'DATA VERSION 17/03/31/01'
    if edition == 3: head[100:124] = b'DATA VERSION 14/02/20/01'; head[300:302] = b'\x01\x02'   # an older media version
    out[:2048] = head
    table = bytearray(b'\xff' * 18 * 40)
    def put(k, off, size, name=b''):
        table[18 * (k - 1):18 * k] = struct.pack('>IH', dsa_of(off), size) + name.ljust(12, b'\0')
    put(1, base, fsize // 32); put(2, 0, 5, b'REGION.KWI'); put(30, 4096, 1)
    for k, off in at.items(): put(k, off, -(-len(recs[k]) // SS))
    out[2048:2048 + len(table)] = table
    out[4096:base] = r.randbytes(base - 4096)
    out[base:base + fsize] = frame
    for (lv, b), off in pmi_off.items():
        pmi = pad(bytes(pmi_bytes[(lv, b)][0]), 32); out[off:off + len(pmi)] = pmi
    for off, pb in parcels: out[off:off + len(pb)] = pb
    out[pos:pos + len(tail)] = tail
    return bytes(out), at, recs


def factory_disc(w, edition, volid):
    f = Files(os.path.join(w, 'src%d' % edition))
    alldata, at, recs = kiwi_alldata(edition)
    r = random.Random(5)
    idx = [node(n, path=f(n, r.randbytes(3000 + i))) for i, n in enumerate(
        ['ARGSR001.IDX', 'ZONESEL.IDX', 'ZNSADSRC.IDX', 'ZNITSSRC.IDX', 'ZNFWYSRC.IDX', 'ZNPOISRC.IDX', 'ZNARCSRC.IDX'])]
    tree = node('', [
        node('LOADING.KWI', path=f('LOADING.KWI', r.randbytes(20000))),
        node('ALLDATA.KWI', path=f('ALLDATA.KWI', alldata)),
        node('INDEXDAT.KWI', path=f('INDEXDAT.KWI', b'DCTR2.30_AU\0' + r.randbytes(8000))),
        node('COVERAGE', [node('AUC_D.BMP', path=f('AUC_D.BMP', bmp(r.randbytes(4000))))]),
        node('IDX', idx),
        node('VERSION.TXT', path=f('VERSION.TXT', {1: b'COMMENT=ver.R24_V13;', 2: b'COMMENT=ver.R25_V14;',
                                                   3: b'COMMENT=ver.R21_V10;'}[edition])),
    ])
    iso = os.path.join(w, 'factory_%s.iso' % volid[-4:])
    build({'ref_image': '', 'volume': fake_volume(volid), 'tree': tree}, iso)
    return iso, alldata, at, recs


def simulate_levels(base, out):
    """What kiwi_build_levels.py does to a copy of its base: a new parcel per slot, built from the base parcel's header
    (kiwi_build_levels.parcel), appended and repointed."""
    shutil.copyfile(base, out); A = Alldata(base)
    f = open(out, 'r+b'); f.seek(0, 2); end = f.tell(); end += -end % SS; rep = []
    for g in sorted(parcel_geometry(A, [0, 1]), key=lambda g: g['off']):
        h = A.read(g['off'], 512)
        body = hashlib.sha256(h[2:14]).digest() * 20
        pb = parcel(h, body[:64], body[64:300], body[300:340])
        f.seek(end); f.write(pb)
        for e in g['slots']: rep.append((e, end, len(pb)))
        end += len(pb)
    for e, off, size in rep:
        f.seek(e); f.write(struct.pack('>IH', dsa_of(off), size // 32))
    f.seek(end); f.write(bytes(-end % SS)); f.close()


def simulate_region_refs(c1, out):
    """What region_refs.py does: every kept parcel rewritten (here: its region reference changed) and appended."""
    shutil.copyfile(c1, out); A = Alldata(c1)
    f = open(out, 'r+b'); f.seek(0, 2); end = f.tell(); end += -end % SS; rep = []
    for g in sorted(parcel_geometry(A, [0, 1]), key=lambda g: g['off']):
        pb = bytearray(A.read(g['off'], g['size'])); pb[38] ^= 0x5a
        f.seek(end); f.write(pb)
        for e in g['slots']: rep.append((e, end, len(pb)))
        end += len(pb)
    for e, off, size in rep:
        f.seek(e); f.write(struct.pack('>IH', dsa_of(off), size // 32))
    f.seek(end); f.write(bytes(-end % SS)); f.close()


def run(*cmd, ok=(0,)):
    p = subprocess.run([PY, *map(str, cmd)], capture_output=True, text=True)
    if p.returncode not in ok:
        print(p.stdout, p.stderr); raise SystemExit('FAILED: %s (exit %d)' % (' '.join(map(str, cmd)), p.returncode))
    return p


def compact(inp, out, keep_min, drop=False):
    run(HERE.parent / 'display' / 'kiwi_compact.py', inp, out, '--keep-min-off', keep_min, '--data-version',
        '26/12/04/05', *(['--drop-tail'] if drop else []))


def main():
    w = pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else tempfile.mkdtemp(prefix='discparams_')); w.mkdir(exist_ok=True)
    good = True
    def check(cond, what):
        nonlocal good
        print(('PASS  ' if cond else 'FAIL  ') + what); good &= bool(cond)
    iso1, all1, at1, recs1 = factory_disc(str(w), 1, '464210-2900')
    iso2, all2, at2, recs2 = factory_disc(str(w), 2, '464210-3100')
    iso3, all3, at3, recs3 = factory_disc(str(w), 3, '464210-2410')
    fac = w / 'factory_ALLDATA.KWI'; fac.write_bytes(all1)

    # 1. the parameters
    P = w / 'params'; run(HERE / 'disc_params.py', 'extract', iso1, P)
    sk = P / 'ALLDATA.KWI'; skb = sk.read_bytes()
    check(len(skb) == len(all1), '1. skeleton is the factory file\'s size (%d bytes)' % len(skb))
    geo = lambda p: sorted((g['level'], g['off'], g['anchor'], g['box'], g['slots']) for g in parcel_geometry(Alldata(str(p)), [0, 1]))
    check(geo(sk) == geo(fac), '1. same parcel geometry (%d parcels) from the skeleton' % len(geo(fac)))
    tail_lo = min(at1.values())
    check(not any(skb[tail_lo:]), '1. no Denso record bytes in the skeleton')
    A = Alldata(str(fac)); bodies = [(g['off'] + U2(A.read(g['off'], 2), 0) * 2, g['off'] + g['size'])
                                     for g in parcel_geometry(A, [0, 1])]
    check(all(not any(skb[a:b]) for a, b in bodies) and all(any(all1[a:b]) for a, b in bodies),
          '1. no parcel content in the skeleton (headers only)')
    for p in ['INDEXDAT.KWI', 'IDX/ZONESEL.IDX', 'IDX/ARGSR001.IDX', 'COVERAGE/AUC_D.BMP', 'disc_params.json']:
        check((P / p).exists(), '1. parameters hold %s' % p)

    # 2. old build (factory file as base) vs new build (skeleton as base, Denso records added at the end)
    simulate_levels(fac, w / 'old_full.KWI'); compact(w / 'old_full.KWI', w / 'old_c1.KWI', len(all1))
    simulate_region_refs(w / 'old_c1.KWI', w / 'old_work.KWI')
    compact(w / 'old_work.KWI', w / 'old_final.KWI', (w / 'old_c1.KWI').stat().st_size)
    simulate_levels(sk, w / 'new_full.KWI'); compact(w / 'new_full.KWI', w / 'new_c1.KWI', len(skb), drop=True)
    simulate_region_refs(w / 'new_c1.KWI', w / 'new_work.KWI')
    compact(w / 'new_work.KWI', w / 'common.KWI', (w / 'new_c1.KWI').stat().st_size, drop=True)
    run(HERE / 'disc_bind.py', w / 'common.KWI', iso1, w / 'new_final.KWI')
    old, new = (w / 'old_final.KWI').read_bytes(), (w / 'new_final.KWI').read_bytes()
    check(old == new, '2. map built on the parameters + Denso records from the disc == map built on the disc (%d bytes)' % len(old))
    run(HERE / 'disc_bind.py', w / 'common.KWI', fac, w / 'new_final_file.KWI')
    check((w / 'new_final_file.KWI').read_bytes() == old, '2. the same from an ALLDATA.KWI file instead of the image')
    run(HERE.parent / 'display' / 'kiwi_compact.py', w / 'common.KWI', w / 'common2.KWI', '--keep-min-off', 0)
    check((w / 'common2.KWI').exists(), '2. kiwi_compact.py takes an input without Denso records')

    # 3. other editions
    from disc_params import records
    common = (w / 'common.KWI').read_bytes()
    for iso, alld, recs, name in ((iso2, all2, recs2, '3100'), (iso3, all3, recs3, '2410')):
        out = w / ('final_%s.KWI' % name); run(HERE / 'disc_bind.py', w / 'common.KWI', iso, out)
        b = out.read_bytes(); R = records(b[:4096]); good_recs = True
        for k, data in recs.items():
            good_recs &= k in R and b[R[k]['off']:R[k]['off'] + len(data)] == data
        check(good_recs, '3. %s: every Denso record is that disc\'s own, where the Management Header Table says' % name)
        check(b[4096:len(common)] == common[4096:], '3. %s: the map part is the common map' % name)
        if name == '2410': print(run(HERE / 'disc_bind.py', w / 'common.KWI', iso, out).stdout)

    # 4. compare / check
    P2 = w / 'params2'; run(HERE / 'disc_params.py', 'extract', iso2, P2)
    p = run(HERE / 'disc_params.py', 'compare', P, P2, ok=(0, 1))
    check(p.returncode == 0 and 'one common map fits both' in p.stdout, '4. 2900 vs 3100: same grid and headers (exit 0)')
    p = run(HERE / 'disc_params.py', 'check', P, iso3, ok=(0, 1))
    check(p.returncode == 1 and 'parcel grid L0' in p.stdout and 'Denso record 21: content differs' in p.stdout
          and 'Denso record 27: same content, placed differently' in p.stdout,
          '4. 2900 vs 2410: the grid differs (exit 1), record 21 differs, the others are placed differently')
    print(p.stdout)

    # 5. the content audit takes each disc's own Denso records, copied verbatim, and nothing else
    import json
    for iso, name in ((iso2, '3100'), (iso3, '2410')):
        cand = w / ('cand_%s.iso' % name)
        run(HERE / 'iso_build.py', 'layout', iso, '-o', w / ('lay_%s.json' % name))
        run(HERE / 'iso_build.py', 'build', w / ('lay_%s.json' % name), cand, '--put', '/ALLDATA.KWI=%s' % (w / ('final_%s.KWI' % name)))
        js = w / ('audit_%s.json' % name); run(HERE / 'iso_audit.py', cand, iso, '--json', js, ok=(0, 1))
        t = json.load(open(js))["denso_tail"]
        check(t['candidate_rec4'] is not None and t['exempt_blocks'] > 0,
              '5. %s: the audit exempts that disc\'s own Denso records (%d blocks)' % (name, t['exempt_blocks']))
    js = w / 'audit_wrong.json'; run(HERE / 'iso_audit.py', w / 'cand_2410.iso', iso2, '--json', js, ok=(0, 1))
    check(json.load(open(js))['denso_tail']['candidate_rec4'] is None,
          '5. 2410 image audited against the 3100 disc: no Denso exemption (not that disc\'s records)')
    # 6. the tag that VERSION.TXT carries with several discs
    tags = [run(HERE / 'disc_params.py', 'tag', i).stdout.strip() for i in (iso1, iso3)]
    check(tags == ['A13', 'A10'], '6. disc tags from the factory VERSION.TXT: 2900 %s, 2410 %s' % tuple(tags))
    print('ALL PASSED' if good else 'SOME CHECKS FAILED'); sys.exit(0 if good else 1)


if __name__ == '__main__':
    main()
