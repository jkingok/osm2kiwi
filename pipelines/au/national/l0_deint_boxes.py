#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.13"
# dependencies = ["shapely==2.2.0"]
# ///
"""l0_deint_boxes.py L0CHECK.json BOXES_L0.json REGIONS_DIR - split over-full integrated level-0 parcels into slots.

The factory merges 2x2 or 4x4 basic slots into one integrated parcel where its (older) data was sparse; newer
suburbs can make such a parcel exceed the factory per-parcel maxima even after every cap. Those parcels are written
as one regular parcel per basic slot instead (au_deintegrate.py in the assemble stage). For each integrated parcel
in L0CHECK (l0_check.py --json) this writes REGIONS_DIR/<shard>/deint_boxes.json: one box per basic slot, key
'BASE#dx,dy', anchored at the slot's lower-left corner. Regular parcels over a limit are reported and left as they
are (the factory has divided parcels for those cases; not written by these tools)."""
import json, os, sys, collections

def main(check, boxes_path, regions):
    bad = json.load(open(check))
    B = {str(b['key']): b for b in json.load(open(boxes_path))}
    per = collections.defaultdict(list); regular = []
    for m in bad:
        if not m['integrated']: regular.append(m['key']); continue
        b = B[m['key']]; (ax, ay), (ux, uy) = b['anchor'], b['unit']; x0, y0, x1, y1 = b['box']
        sx, sy = 4096 * ux, 4096 * uy
        nx, ny = round((x1 - x0) / sx), round((y1 - y0) / sy)
        for dy in range(ny):
            for dx in range(nx):
                lx, ly = x0 + dx * sx, y0 + dy * sy
                per[m['shard']].append(dict(level=0, key='%s#%d,%d' % (m['key'], dx, dy), anchor=[lx, ly], unit=[ux, uy],
                                            box=[lx, ly, lx + sx, ly + sy]))
    for shard, bs in per.items():
        json.dump(bs, open(os.path.join(regions, shard, 'deint_boxes.json'), 'w'))
    print('de-integrate: %d parcels -> %d slots in %d shards; regular parcels left over a limit: %s' % (
        sum(1 for m in bad if m['integrated']), sum(len(v) for v in per.values()), len(per), regular or 'none'))

if __name__ == '__main__':
    main(*sys.argv[1:4])
