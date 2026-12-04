#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.13"
# dependencies = []
# ///
"""override.py BASE.json.gz OUT.json.gz OVERRIDE.json.gz... - replace records of BASE by those of the overrides.
Content files (lists of {level, key, ...}) are matched on (level, key); name files (dicts key -> labels) on key.
Overrides are applied in order; records only in an override are added."""
import sys, json, gzip

def load(p): return json.load(gzip.open(p, 'rt'))
base, out, overs = sys.argv[1], sys.argv[2], sys.argv[3:]
B = load(base)
if isinstance(B, dict):
    for o in overs: B.update(load(o))
else:
    idx = {(r['level'], r['key']): i for i, r in enumerate(B)}
    for o in overs:
        for r in load(o):
            k = (r['level'], r['key'])
            if k in idx: B[idx[k]] = r
            else: idx[k] = len(B); B.append(r)
json.dump(B, gzip.open(out, 'wt'), separators=(',', ':'))
print('override', base, '->', out, len(B), 'records')
