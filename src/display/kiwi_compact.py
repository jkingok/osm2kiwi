#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.13"
# dependencies = []
# ///
"""kiwi_compact.py - write a standalone, compact ALLDATA.KWI holding only rebuilt (OSM)
parcels: the 'trim' step. Mirrors what KFE's own writer does (ALLDATA2.KWI): head + parcel
management frame + PMIs + parcels, then the support tail moved as one block.

Layout of the output
  [0, base)          Data Volume + Mgmt Header Table + rec30, copied (record DSAs patched)
  [base, +frame)     Parcel Data Management Frame (levels, block sets, block tables), patched:
                     block sets with nothing kept -> tbl ffffffff/0; empty blocks -> ffffffff/0
  PMIs               one per block that keeps >=1 parcel; dropped slots -> ffffffff/0,
                     divided sub-lists likewise; route-guidance lists all ffffffff/0
  parcels            every kept parcel once (integrated parcels share one copy), 32-B aligned
  tail               Mgmt Header records 4,6,7,21,27 + the 549 MB block between rec7 and rec21
                     (graphics/maker data), copied verbatim with one uniform shift. KFE does the
                     same (ALLDATA2: shift 530,520,864, byte-identical), so its internal references
                     are relative. Placed at the same offset mod 2048 as on the disc.
Kept = parcels stored at or beyond --keep-min-off (default: original disc ALLDATA size, i.e.
everything kiwi_build_levels.py / kiwi_redivide.py appended). All disc (TomTom) parcels and
route-guidance frames are dropped.
--drop-tail leaves the tail out and empties its records' entries: the common map, finished for each
factory disc by disc_bind.py, which adds that disc's own tail the same way. An input without the
tail (record 4 empty) is compacted the same way.

Usage: kiwi_compact.py IN_LEVELS.KWI OUT.KWI [--keep-min-off N] [--drop-tail]"""
import os, sys, pathlib  # noqa: E401  kiwi-tools path bootstrap: makes every src/<area>/ importable, sets KIWI_WORK
_REPO = next(p for p in pathlib.Path(__file__).resolve().parents if (p / "pyproject.toml").is_file())
sys.path[:0] = [str(d) for d in sorted((_REPO / "src").iterdir()) if d.is_dir() and str(d) not in sys.path]
os.environ.setdefault("KIWI_WORK", str(_REPO.parent))  # work folder: inputs and outputs live outside the repo
import struct, sys, argparse
from kiwi_levels import Alldata, U2, U4, dsa

def dsa_of(off):
    assert off % 32 == 0
    return ((off // 2048) << 8) | ((off % 2048) // 32)

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('inp'); ap.add_argument('out')
    ap.add_argument('--keep-min-off', type=int, default=1122191168)
    ap.add_argument('--drop-tail', action='store_true')
    ap.add_argument('--data-version', help='replace the Data Volume "DATA VERSION yy/mm/dd/nn" text '
                    '(the factory one dates the TomTom release), e.g. 26/11/27/01')
    a = ap.parse_args()
    A = Alldata(a.inp)
    head = bytearray(A.read(0, 4096))
    if a.data_version:
        k = head.find(b'DATA VERSION ')
        assert k >= 0 and len(a.data_version) == 11
        head[k + 13:k + 24] = a.data_version.encode()
    recs = {}
    for i in range(40):
        o = 2048 + 18 * i; v = U4(head, o)
        if v not in (0, 0xffffffff): recs[i + 1] = (o, dsa(v), U2(head, o + 4))
    base = A.base; fsize = recs[1][2] * 32
    assert base == recs[1][1]
    frame = bytearray(A.read(base, fsize))
    pre = A.read(4096, base - 4096)                       # rec30 etc.
    keep = lambda off: off >= a.keep_min_off
    # ---------------- pass 1: decide PMIs and kept parcels -----------------------------
    plan = []          # (blk_entry_in_frame, old_pmi_off, new_pmi_bytes(bytearray), [patch list])
    kept = {}          # old parcel offset -> size
    lvl_of = {L['num']: L for L in A.levels}
    o0 = 30 + A.n_levels * A.lvl_size
    stats = {}
    for j in range(A.n_bs):
        bo = o0 + j * A.bs_size; h = U2(frame, bo)
        num = (h >> 10) - 64 if (h >> 10) >= 32 else (h >> 10)
        tbl, tsz = U4(frame, bo + 2), U4(frame, bo + 6)
        if tbl == 0xffffffff or tsz == 0: continue
        L = lvl_of[num]; plat, plon = L['par']
        any_blk = False
        for b in range(tsz * 2 // 6):
            be = tbl * 2 + b * 6
            pa, psz = U4(frame, be), U2(frame, be + 4)
            if pa == 0xffffffff or psz == 0: continue
            pmi = bytearray(A.read(dsa(pa), psz * 32)); ptype = U2(pmi, 0)
            rec = 6 if (ptype & 0xff) == 0 else (8 if (ptype & 0xff) in (1, 2) else 18)
            patches = []; nk = 0
            for k in range(plat * plon):
                po = 4 + k * rec; ad, s = U4(pmi, po), U2(pmi, po + 4)
                if ad == 0xffffffff: continue
                if s == 0:                                   # divided -> sub-list
                    so = ad * 2; t = (U2(pmi, so) >> 8) & 3; dl, dn = L['div'][t - 1]; sk = 0
                    for q in range(dl * dn):
                        sp = so + 4 + q * rec; sa, ss = U4(pmi, sp), U2(pmi, sp + 4)
                        if sa == 0xffffffff or ss == 0: continue
                        if keep(dsa(sa)):
                            kept[dsa(sa)] = ss * 32; patches.append((sp, dsa(sa))); sk += 1
                        else:
                            struct.pack_into('>IH', pmi, sp, 0xffffffff, 0)
                    if not sk: struct.pack_into('>IH', pmi, po, 0xffffffff, 0)
                    nk += sk
                elif keep(dsa(ad)):
                    kept[dsa(ad)] = s * 32; patches.append((po, dsa(ad))); nk += 1
                else:
                    struct.pack_into('>IH', pmi, po, 0xffffffff, 0)
            rgo = U2(pmi, 2)
            if rgo != 0xffff:                                # drop route guidance (TomTom)
                for k in range(plat * plon):
                    ro = rgo * 2 + k * 6
                    if ro + 6 <= len(pmi): struct.pack_into('>IH', pmi, ro, 0xffffffff, 0)
            if nk:
                plan.append((be, pmi, patches)); any_blk = True
                st = stats.setdefault(A.ordinal[num], [0, 0]); st[0] += 1
            else:
                struct.pack_into('>IH', frame, be, 0xffffffff, 0)
        if not any_blk:
            struct.pack_into('>II', frame, bo + 2, 0xffffffff, 0)
    # ---------------- layout ----------------------------------------------------------
    cur = base + fsize; cur += -cur % 2048
    pmi_at = []
    for be, pmi, patches in plan:
        pmi_at.append(cur); cur += len(pmi); cur += -cur % 32
    cur += -cur % 2048
    new_off = {}
    for old in sorted(kept):
        new_off[old] = cur; cur += kept[old]; cur += -cur % 32
    tail_lo = recs[4][1] if 4 in recs else None            # none: an earlier --drop-tail pass already left it out
    if tail_lo is None: a.drop_tail = True
    tail_hi = a.keep_min_off                               # end of the disc file (appended parcels excluded)
    if not a.drop_tail:
        cur += -cur % 2048; cur += tail_lo % 2048          # same offset mod 2048 as the disc
        shift = cur - tail_lo
    # ---------------- write -----------------------------------------------------------
    out = open(a.out, 'wb')
    for (be, pmi, patches), at in zip(plan, pmi_at):
        for po, old in patches:
            struct.pack_into('>IH', pmi, po, dsa_of(new_off[old]), kept[old] // 32)
        struct.pack_into('>IH', frame, be, dsa_of(at), len(pmi) // 32)
    for k, (o, off, sz) in recs.items():
        if k in (1, 30): continue
        if tail_lo is not None and tail_lo <= off < tail_hi:
            if a.drop_tail: struct.pack_into('>IH', head, o, 0xffffffff, 0)
            else: struct.pack_into('>I', head, o, dsa_of(off + shift))
    out.write(head); out.write(pre); out.write(frame)
    for (be, pmi, patches), at in zip(plan, pmi_at):
        out.seek(at); out.write(pmi)
    for old in sorted(kept):
        out.seek(new_off[old]); out.write(A.read(old, kept[old]))
    end = (max(new_off.values()) + kept[max(new_off, key=new_off.get)]) if kept else cur
    if not a.drop_tail:
        out.seek(tail_lo + shift); pos = tail_lo
        while pos < tail_hi:
            n = min(64 << 20, tail_hi - pos); out.write(A.read(pos, n)); pos += n
        end = tail_hi + shift
    out.truncate(end + (-end % 2048)); out.close()
    print('blocks kept per level', {k: v[0] for k, v in sorted(stats.items())})
    print('parcels kept', len(kept), '%.1f MB' % (sum(kept.values()) / 1e6))
    print('tail', 'dropped' if a.drop_tail else 'moved by %d (%.1f MB)' % (shift, (tail_hi - tail_lo) / 1e6))
    print('output', end + (-end % 2048), 'bytes')

if __name__ == '__main__':
    main()
