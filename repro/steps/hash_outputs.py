#!/usr/bin/env python3
"""hash_outputs.py WORK [STAGEFILTER...] - print '<sha256>  <relpath>' for build outputs
(content hash for .gz), the format of repro/expected.sha256. Used to (re)write that file."""
import gzip, hashlib, os, sys
work = sys.argv[1]
SKIP_EXT = ('.pkl', '.log', '.npz', '.txt.build')  # pickles/npz: not results; npz zip entries carry a timestamp
for root, dirs, files in os.walk(work):
    dirs.sort()
    for fn in sorted(files):
        p = os.path.join(root, fn); rel = os.path.relpath(p, work)
        if fn.endswith(SKIP_EXT) or rel.startswith('factory/') or '/build/' in '/' + rel: continue
        if len(sys.argv) > 2 and not any(rel.startswith(s) for s in sys.argv[2:]): continue
        d = hashlib.sha256()
        with (gzip.open(p, 'rb') if p.endswith('.gz') else open(p, 'rb')) as f:
            for b in iter(lambda: f.read(1 << 20), b''): d.update(b)
        print('%s  %s' % (d.hexdigest(), rel))
