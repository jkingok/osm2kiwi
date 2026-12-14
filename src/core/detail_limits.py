#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.13"
# dependencies = []
# ///
"""detail_limits.py - how much detail one map parcel may hold: the per-level limits the pre-burn gate checks.

The head unit has no published limit on how much a parcel may hold. Discs 1-3 crashed on parcels well past what the
factory 464210-2900 disc carries (DISC_LOG.md), so the gate started from the largest parcel of each level on that
disc (the factory maxima below; road objects sampled over WA, Sydney and Melbourne). Once a car has run a disc with
more detail in a parcel, that amount is known to work too, and a newer limit set records it. Each limit set is named
and never changes after a disc is built with it, so an older disc profile that names its set gets the same pre-burn
verdict for ever; a new set is added beside the others.

  FMAX[level] = (parcel bytes, road frame bytes, background frame bytes, name frame bytes)
  OMAX[level] = (MultiLinks, nodes, shape points) in the parcel's road frame, levels 0-4

A limit spec, as preburn_check.py --limits or the DETAIL_LIMITS profile setting take it, is a set name, optionally
followed by single changes: 'car-2026-12', or 'car-2026-12,L0.mls=1100,L1.bg=45000'. Metric names: parcel, road, bg,
name (bytes) and mls, nodes, pts (road objects). With no spec, DETAIL_LIMITS from the environment, else DEFAULT.

  detail_limits.py [SPEC]    prints the limits a spec gives, and where they differ from the factory maxima

These limits only judge a finished disc. The generators keep their own targets, set at 90% of the factory maxima
(osm_l0_roads.py, bgcap.py, namecap.py, budget.py), and the street-level step splits merged tiles that are over the
factory maxima (l0_check.py); a different limit set changes no byte of the disc.
"""
import os, sys, pathlib  # noqa: E401  kiwi-tools path bootstrap: makes every src/<area>/ importable, sets KIWI_WORK
_REPO = next(p for p in pathlib.Path(__file__).resolve().parents if (p / "pyproject.toml").is_file())
sys.path[:0] = [str(d) for d in sorted((_REPO / "src").iterdir()) if d.is_dir() and str(d) not in sys.path]
os.environ.setdefault("KIWI_WORK", str(_REPO.parent))  # work folder: inputs and outputs live outside the repo
import re

FMAX_FIELDS = ("parcel", "road", "bg", "name")
OMAX_FIELDS = ("mls", "nodes", "pts")

# Largest of each level on the factory 464210-2900 disc (whole of Australia). Do not change: published discs name it.
FACTORY_FMAX = {0: (122976, 111678, 20020, 15774), 1: (130176, 122198, 42442, 4858), 2: (130880, 129134, 104564, 3354),
                3: (130720, 119036, 92708, 2296), 4: (119264, 78600, 102452, 1746), 5: (39072, 38862, 38862, 154),
                6: (7968, 7584, 7584, 238)}
FACTORY_OMAX = {0: (919, 3430, 6070), 1: (1593, 4807, 5392), 2: (1548, 5336, 5935), 3: (1729, 4229, 6573),
                4: (1190, 2783, 3895)}

SETS = {
    "factory": dict(
        about="the largest parcel of each level on the factory 464210-2900 disc (Discs 1-5 and R26_V04 were gated on this)",
        fmax=FACTORY_FMAX, omax=FACTORY_OMAX),
    "car-2026-12": dict(
        about="factory maxima, except street-level (L0) MultiLinks up to 1,014: Footscray (144.906-144.938 E, "
              "37.771-37.750 S, 1,014) and Deer Park (144.719-144.750 E, 37.708-37.688 S, 924) are over the factory 919 "
              "on Discs 4 and 5, which ran in the car without crashes, and on R26_V04 (DISC_LOG.md)",
        fmax=FACTORY_FMAX, omax={**FACTORY_OMAX, 0: (1014, 3430, 6070)}),
}
DEFAULT = "car-2026-12"     # new builds; older profiles name "factory"


class Limits:
    def __init__(self, spec, name, about, fmax, omax, changes):
        self.spec, self.name, self.about, self.fmax, self.omax, self.changes = spec, name, about, fmax, omax, changes

    def raised(self):
        """Limits above the factory maxima, as 'L0 mls 1014 (factory 919)' strings."""
        out = []
        for tab, ftab, fields in ((self.fmax, FACTORY_FMAX, FMAX_FIELDS), (self.omax, FACTORY_OMAX, OMAX_FIELDS)):
            for L in sorted(tab):
                for k, nm in enumerate(fields):
                    if tab[L][k] != ftab[L][k]: out.append(f"L{L} {nm} {tab[L][k]} (factory {ftab[L][k]})")
        return out

    def describe(self):
        r = self.raised()
        return f"{self.spec}: " + ("; ".join(r) if r else "factory maxima")


def load(spec=None):
    """Limits for a spec (see module doc); None = $DETAIL_LIMITS, else DEFAULT."""
    spec = (spec or os.environ.get("DETAIL_LIMITS") or DEFAULT).strip()
    name, *changes = [s.strip() for s in spec.split(",") if s.strip()]
    if name not in SETS: raise SystemExit(f"detail limits: unknown set {name!r} (known: {', '.join(SETS)})")
    s = SETS[name]
    fmax = {L: list(v) for L, v in s["fmax"].items()}; omax = {L: list(v) for L, v in s["omax"].items()}
    for c in changes:
        m = re.fullmatch(r"L(\d)\.(\w+)=(\d+)", c)
        if not m: raise SystemExit(f"detail limits: cannot read {c!r} (want e.g. L0.mls=1100)")
        L, metric, v = int(m[1]), m[2], int(m[3])
        if metric in FMAX_FIELDS and L in fmax: fmax[L][FMAX_FIELDS.index(metric)] = v
        elif metric in OMAX_FIELDS and L in omax: omax[L][OMAX_FIELDS.index(metric)] = v
        else: raise SystemExit(f"detail limits: no limit {c!r} (metrics {FMAX_FIELDS + OMAX_FIELDS}; road objects at L0-L4)")
    return Limits(spec, name, s["about"], {L: tuple(v) for L, v in fmax.items()}, {L: tuple(v) for L, v in omax.items()},
                  changes)


if __name__ == "__main__":
    lim = load(sys.argv[1] if len(sys.argv) > 1 else None)
    print(f"{lim.spec}\n  {lim.about}")
    for L in sorted(lim.fmax):
        o = lim.omax.get(L)
        print(f"  L{L}  bytes " + " ".join(f"{n}={v}" for n, v in zip(FMAX_FIELDS, lim.fmax[L])) +
              ("  objects " + " ".join(f"{n}={v}" for n, v in zip(OMAX_FIELDS, o)) if o else ""))
    print("  above factory: " + ("; ".join(lim.raised()) or "none"))
