#!/usr/bin/env python3
"""check_env.py - refuse to build with a toolchain other than the pinned one (REPRODUCE.md)."""
import sys, platform
want = {'python': '3.13.16', 'osmium': '4.3.2', 'libosmium': '2.23.1', 'shapely': '2.2.0',
        'geos': '3.14.1', 'numpy': '2.5.3', 'protobuf': '7.36.2'}
have = {'python': platform.python_version()}
try:
    import osmium.version as ov; have['osmium'] = ov.pyosmium_release; have['libosmium'] = ov.libosmium_version
except Exception: pass
try:
    import shapely; have['shapely'] = shapely.__version__; have['geos'] = shapely.geos_version_string
except Exception: pass
try:
    import numpy; have['numpy'] = numpy.__version__
except Exception: pass
try:
    import google.protobuf as pb; have['protobuf'] = pb.__version__
except Exception: pass
bad = {k: (have.get(k), v) for k, v in want.items() if have.get(k) != v}
print('toolchain:', ' '.join('%s %s' % (k, have.get(k)) for k in want), '|', platform.platform())
if bad:
    sys.exit('toolchain mismatch (have, want): %r  -> run repro/setup_env.sh' % bad)
