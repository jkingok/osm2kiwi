"""Deterministic numerics for the /IDX build (platform-, libm- and Python-version-independent).

Every decision and every number written by the IDX pipeline is computed here from integers
(coordinates in 1e-7 degree units, "e7") or from single IEEE-754 operations that are correctly
rounded on every platform (+ - * / sqrt, int<->float conversion).  No libm transcendental
(cos, hypot, ...) and no float sum() (Python 3.12 made it compensated) is used anywhere.

Metric (shared by link_snap, sad_write, minor_osm, poi_write):
  * 1e-7 deg of latitude  = 11132 um exactly (111 320 m/deg, as before);
  * 1e-7 deg of longitude = kx_nm(lat) nm, where kx_nm = round(11 132 000 * cos(lat_c)) and
    lat_c is the centre of the lat's 0.001-deg band; cos is a fixed-point Taylor series in
    Python integers (scale 10**50), so the table is identical everywhere;
  * x_um = rdiv(dlon * kx_nm, 1000) (round half even), y_um = dlat * 11132;
  * dist_mm = floor((isqrt(x_um**2 + y_um**2) + 500) / 1000), i.e. sqrt rounded half up to mm.

Coordinates handed to the P6 encoders (dctr*.p6_encode: round(abs(d) * 28800.0)) are always
"e7-exact" floats (the nearest double to n * 1e-7: parsed from 7-decimal text or made by f7())
or P6-decoded values (v / 28800.0).  For such inputs the single IEEE multiply is off by
< 1e-9 units while n * 28800 / 10**7 is never within 1.6e-4 of a half-integer (gcd(576, 10**5)
= 32), so the result equals round-half-even of the exact rational on every platform.
"""
import os, sys, pathlib  # noqa: E401  kiwi-tools path bootstrap: makes every src/<area>/ importable, sets KIWI_WORK
_REPO = next(p for p in pathlib.Path(__file__).resolve().parents if (p / "pyproject.toml").is_file())
sys.path[:0] = [str(d) for d in sorted((_REPO / "src").iterdir()) if d.is_dir() and str(d) not in sys.path]
os.environ.setdefault("KIWI_WORK", str(_REPO.parent))  # work folder: inputs and outputs live outside the repo
from math import isqrt

E7 = 10 ** 7
KY_UM = 11132                 # um per 1e-7 deg latitude (111320 m/deg)
KY_NM = 11132000
BAND = 10000                  # 1e-7 deg units per cos band (0.001 deg)

_S = 10 ** 50
_PI = 314159265358979323846264338327950288419716939937510   # pi * 10**50 (truncated)
_KX = {}


def rdiv(a, b):
    """a / b rounded half to even (b > 0), exact for Python ints."""
    q, r = divmod(a, b)
    r2 = 2 * r
    if r2 > b or (r2 == b and q & 1):
        q += 1
    return q


def _cos_fixed(lat_e7):
    """cos(lat_e7 * 1e-7 deg) * 10**50, integer-only Taylor series."""
    x = abs(lat_e7) * _PI // (180 * E7)             # radians * S
    x2 = x * x // _S
    term, acc, k = _S, _S, 0
    while term:
        k += 1
        term = term * x2 // (_S * (2 * k - 1) * (2 * k))
        acc += -term if k & 1 else term
    return acc


def kx_nm(lat_e7):
    """nm per 1e-7 deg of longitude at latitude lat_e7 (band centre, cached)."""
    b = lat_e7 // BAND
    v = _KX.get(b)
    if v is None:
        v = _KX[b] = rdiv(KY_NM * _cos_fixed(b * BAND + BAND // 2), _S)
    return v


def e7(x):
    """float degrees -> int 1e-7 deg: round(x * 1e7) (one IEEE multiply, then round half even).
    Exact recovery for any float parsed from a <=7-decimal string or produced by f7()."""
    return round(x * 1e7)


def f7(n):
    """int 1e-7 deg -> nearest float (one correctly rounded division)."""
    return n / 1e7


def parse_e7(s):
    """decimal string -> int 1e-7 deg, exact (round half even beyond 7 decimals); None if blank."""
    s = s.strip()
    if not s:
        return None
    neg = s[0] == '-'
    if s[0] in '+-':
        s = s[1:]
    ip, _, fp = s.partition('.')
    if len(fp) <= 7:
        v = int(ip or '0') * E7 + int((fp + '0000000')[:7])
    else:
        v = rdiv(int(ip or '0') * 10 ** len(fp) + int(fp), 10 ** (len(fp) - 7))
    return -v if neg else v


def fmt_e7(n):
    """int 1e-7 deg -> '%.7f' text, exact."""
    sg = '-' if n < 0 else ''
    q, r = divmod(abs(n), E7)
    return '%s%d.%07d' % (sg, q, r)


def mean_e7(vals):
    """exact mean of ints, rounded half even."""
    return rdiv(sum(vals), len(vals))


def mean_ll(pts):
    """mean of float (lat, lon) points via e7 integers -> float (lat, lon) (e7-exact)."""
    n = len(pts)
    return (f7(rdiv(sum(e7(p[0]) for p in pts), n)), f7(rdiv(sum(e7(p[1]) for p in pts), n)))


def xy_um(dlat_e7, dlon_e7, kx):
    return rdiv(dlon_e7 * kx, 1000), dlat_e7 * KY_UM


def dist_mm_e7(lat1, lon1, lat2, lon2):
    """integer distance in mm between two e7 points (metric above, kx at the mid latitude)."""
    kx = kx_nm((lat1 + lat2) // 2)
    dx, dy = xy_um(lat1 - lat2, lon1 - lon2, kx)
    return (isqrt(dx * dx + dy * dy) + 500) // 1000


def dist_mm(a, b):
    """integer mm between float (lat, lon) points a and b."""
    return dist_mm_e7(e7(a[0]), e7(a[1]), e7(b[0]), e7(b[1]))


def fmt_dm(mm):
    """mm -> metres with one decimal, round half even on the exact value."""
    q = rdiv(mm, 100)
    return '%s%d.%d' % ('-' if q < 0 else '', abs(q) // 10, abs(q) % 10)
