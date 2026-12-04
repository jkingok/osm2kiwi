#!/usr/bin/env python3
"""Route Planning Data Frame model + encoder (KIWI v1.22 ch.10).

model = decode(frame_bytes, level_rec)  ->  dict (structured where decoded, raw elsewhere)
bytes = encode(model)                   ->  byte-identical to the factory frame (verified)

Structured: distribution header, node frame (ranks, node records), link frame (per-node
link tables: link records, regulation recs, between-link cost recs, upper-level record
number, boundary-link upper table), link cost frame, node coordinate frame.
Raw passthrough (not needed to build a basic network): upnode, uplink, passage,
statcost, roadref, extended (Denso) frames, header expansion bbox.
"""
import os, sys, pathlib  # noqa: E401  kiwi-tools path bootstrap: makes every src/<area>/ importable, sets KIWI_WORK
_REPO = next(p for p in pathlib.Path(__file__).resolve().parents if (p / "pyproject.toml").is_file())
sys.path[:0] = [str(d) for d in sorted((_REPO / "src").iterdir()) if d.is_dir() and str(d) not in sys.path]
os.environ.setdefault("KIWI_WORK", str(_REPO.parent))  # work folder: inputs and outputs live outside the repo
import struct
from kiwi_route import RP_FRAMES, u2, u4, RPFrame

def p2(v): return struct.pack('>H', v)
def p4(v): return struct.pack('>I', v)

# ---------------------------------------------------------------- decode
def decode(b, L):
    F = RPFrame(b, L)
    m = dict(region=F.region, pmc=F.pmc, expansion=F.expansion, L=L,
             raw={}, ext=[], order=[])
    # physical order of sub-frames (by offset) so encode can reproduce layout
    subs = [(off, n) for n, (off, sz) in F.basic[0].items() if off is not None]
    subs += [(off, 'ext%d' % i) for i, (off, sz) in enumerate(F.ext) if off is not None]
    m['order'] = [n for off, n in sorted(subs)]
    m['ext_slots'] = len(F.ext)
    m['ext_zero'] = [i for i, (off, sz) in enumerate(F.ext) if off is None and
                     struct.unpack_from('>I', b, 8 + 54 + 6*i)[0] == 0]
    for n in RP_FRAMES:
        s = F.sub(n)
        m['raw'][n] = s
    for i, (off, sz) in enumerate(F.ext):
        m['ext'].append(None if off is None else b[off:off+sz])
    m['nodes'] = dec_nodes(m['raw']['node'], m['raw']['link'], L)
    m['linkcost'] = dec_linkcost(m['raw']['linkcost'], L)
    m['nodecoord'] = dec_coord(m['raw']['nodecoord'])
    for n in ('node', 'link', 'linkcost', 'nodecoord'):
        if m[{'node': 'nodes', 'link': 'nodes'}.get(n, n)] is not None: m['raw'][n] = None
    return m

def dec_nodes(nb, lb, L):
    if nb is None: return None
    hs = u2(nb, 0) * 2; nn = u2(nb, 2); nl = u2(nb, 4); nr = u2(nb, 6)
    ranks = [nb[8+10*i:18+10*i] for i in range(nr)]
    hdr_tail = nb[8+10*nr:hs]
    rs = L['node_size']; base = L['link_size']
    offs = [(u4(nb, hs+rs*i) & 0x3ffff) * 2 for i in range(nn)]
    nodes = []
    for i in range(nn):
        o = hs + rs * i; a = u4(nb, o); c = u2(nb, o+4)
        nlinks = ((a >> 21) & 0xf) + 1; bnd = (a >> 25) & 1
        lo = offs[i]; end = offs[i+1] if i + 1 < nn else len(lb)
        lsz = base + 2 * bnd; p = lo
        links = [lb[p+lsz*k:p+lsz*(k+1)] for k in range(nlinks)]; p += lsz * nlinks
        reg = lb[p:p + 2*(c >> 8)]; p += 2 * (c >> 8)
        blc = lb[p:p + 4*(c & 0xff)]; p += 4 * (c & 0xff)
        upnum = None
        if (a >> 27) & 7: upnum = u2(lb, p); p += 2
        uptbl = lb[p:end] if (a >> 30) & 1 else b''
        assert p + len(uptbl) == end, (i, p, end)
        nodes.append(dict(attr=a & ~0x3ffff & ~(0xf << 21), links=links, reg=reg, blcost=blc,
                          upnum=upnum, uptbl=uptbl, ext=nb[o+6:o+rs]))
    return dict(n_links=nl, ranks=ranks, hdr_tail=hdr_tail, recs=nodes, link_tail=b'')

def dec_linkcost(cb, L):
    if cb is None: return None
    hs = u2(cb, 0) * 2
    n1, n2 = u2(cb, 2), u2(cb, 4); rs = L['linkcost_size']
    assert hs + rs * (n1 + n2) == len(cb)
    return dict(hdr_tail=cb[6:hs], n1=n1, recs=[cb[hs+rs*i:hs+rs*(i+1)] for i in range(n1+n2)])

def dec_coord(cb):
    if cb is None: return None
    hs = u2(cb, 0) * 2
    gt_off, gt_sz, ct_off, ct_sz = u2(cb, 10)*2, u2(cb, 12)*2, u2(cb, 14)*2, u2(cb, 16)*2
    assert gt_off == hs and ct_off == gt_off + gt_sz and ct_off + ct_sz == len(cb)
    return dict(gw=cb[2:8], ngrid=cb[8:10], hdr_tail=cb[18:hs],
                grids=[cb[gt_off+6*i:gt_off+6*i+6] for i in range(gt_sz // 6)],
                coords=[u4(cb, ct_off+4*i) for i in range(ct_sz // 4)])

# ---------------------------------------------------------------- encode
def enc_nodes(N, L):
    rs = L['node_size']; base = L['link_size']
    hdr = p2(0) + p2(len(N['recs'])) + p2(N['n_links']) + p2(len(N['ranks'])) + b''.join(N['ranks']) + N['hdr_tail']
    hdr = p2(len(hdr) // 2) + hdr[2:]
    nb, lb = bytearray(hdr), bytearray()
    for n in N['recs']:
        bnd = (n['attr'] >> 25) & 1
        assert len(lb) % 2 == 0 and len(lb) // 2 < (1 << 18)
        a = n['attr'] | ((len(n['links']) - 1) << 21) | (len(lb) // 2)
        c = (len(n['reg']) // 2) << 8 | (len(n['blcost']) // 4)
        nb += p4(a) + p2(c) + n['ext']
        for l in n['links']: assert len(l) == base + 2 * bnd; lb += l
        lb += n['reg'] + n['blcost']
        if n['upnum'] is not None: lb += p2(n['upnum'])
        lb += n['uptbl']
    return bytes(nb), bytes(lb) + N['link_tail']

def enc_linkcost(C, L):
    hdr = p2(0) + p2(C['n1']) + p2(len(C['recs']) - C['n1']) + C['hdr_tail']
    return p2(len(hdr) // 2) + hdr[2:] + b''.join(C['recs'])

def enc_coord(C):
    hs = 18 + len(C['hdr_tail']); gt = b''.join(C['grids']); ct = b''.join(p4(v) for v in C['coords'])
    return (p2(hs // 2) + C['gw'] + C['ngrid'] + p2(hs // 2) + p2(len(gt) // 2) +
            p2((hs + len(gt)) // 2) + p2(len(ct) // 2) + C['hdr_tail'] + gt + ct)

def encode(m):
    L = m['L']; subs = dict(m['raw'])
    if m['nodes'] is not None: subs['node'], subs['link'] = enc_nodes(m['nodes'], L)
    if m['linkcost'] is not None: subs['linkcost'] = enc_linkcost(m['linkcost'], L)
    if m['nodecoord'] is not None: subs['nodecoord'] = enc_coord(m['nodecoord'])
    for i, e in enumerate(m['ext']): subs['ext%d' % i] = e
    hsize = 8 + 6 * len(RP_FRAMES) + 6 * m['ext_slots'] + len(m['expansion'])
    body = bytearray(); offs = {}
    for n in m['order']:
        offs[n] = hsize + len(body); body += subs[n]
        assert len(body) % 2 == 0
    h = bytearray(p2(hsize // 2) + p2(m['region']) + m['pmc'])
    for n in RP_FRAMES:
        s = subs.get(n)
        h += (p4(offs[n] // 2) + p2(len(s) // 2)) if n in offs else (p4(0xffffffff) + p2(0))
    for i in range(m['ext_slots']):
        n = 'ext%d' % i
        if n in offs: h += p4(offs[n] // 2) + p2(len(subs[n]) // 2)
        elif i in m['ext_zero']: h += p4(0) + p2(0)
        else: h += p4(0xffffffff) + p2(0)
    h += m['expansion']
    out = bytes(h + body)
    return out + b'\0' * (-len(out) % 32)
