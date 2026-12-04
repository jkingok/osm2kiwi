# OSM → KIWI display-class & level-of-detail mapping

> **2026-11-27 correction:** Road Distribution Header slot *i* is display class code
> **15-i**, so high slots are the *major* roads (slot 12 = code 3 freeway, slot 7 = code 8
> residential). The hypothesis table below had it inverted. The verified per-level budget
> is in [LEVELS.md](/docs/format/LEVELS.md).

How OSM road detail is filtered and bucketed so the car shows the right roads at
each zoom. Three-axis LOD model (from KIWI spec §5.1/§6.x/§7.2):

    Level (parcel aggregation)  ×  Display Class (within a parcel)  ×  Scale Flag

- **Level** 0–6. Level 0 = finest; 16 (4×4) level-N parcels aggregate into one
  level-(N+1) parcel with coarser content. The car picks a Level from map zoom.
- **Display Class** — roads within a parcel are bucketed into display classes
  (ascending index = finer/less-important, by observed convention). The Road
  Distribution Header lists up to 16; each renders only when its scale flag is active.
- **Scale Flag** — each Level Management Record carries 5 Display Scale Flags
  (denominator of scale, e.g. 10000 = 1/10,000). A class shows when its flag matches
  the active level scale.

## Disc-observed display-class usage (parcel 6/51/9/280, Level 0)

| DC | lines | role (inferred) |
|----|-------|-----------------|
| 2  | 11    | arterials / through-roads |
| 3  | 1     | arterial (sparse) |
| 4  | 2     | arterial/collector (sparse) |
| 7  | 373   | **local/residential catch-all** |
| 10 | 6     | links / ramps |
| 12 | 2     | links / service connectors |

Convention to preserve: ascending DC index, DCs laid contiguously in ascending order,
residential bulk in DC7, major roads in low DCs, links in high DCs.

## Proposed OSM highway → display class (Level 0)  [WORKING HYPOTHESIS]

| OSM highway            | DC | car intent                 | show at coarse levels? |
|------------------------|----|----------------------------|------------------------|
| motorway, trunk        | 2  | primary through-route      | yes (all levels)       |
| primary                | 3  | arterial                   | yes                    |
| secondary              | 4  | collector                  | down to ~L2            |
| tertiary               | 4  | collector                  | down to ~L1            |
| unclassified           | 7  | minor through              | L0 only                |
| residential            | 7  | local street               | L0 only                |
| living_street          | 7  | local street               | L0 only                |
| *_link (on/off ramps)  | 10 | ramp                       | with parent road       |
| service                | 12 | car-park aisle / access    | L0 only (optional)     |

### Dropped entirely (not drivable — never a car road)
footway, cycleway, path, pedestrian, steps, bridleway, track(ped), corridor,
construction, proposed, raceway, busway (unless car-accessible).

## Per-level detail budget  (scale ladder CONFIRMED from disc; DC-population = next walk)

7 MainMap levels (level 0 = finest). Scale denominators read from each Level Management
Record's scale flags (parcel mgmt frame @0x2000, 170-B records @ +30):

| Level | scale 1/n            | parcel grid (lat×lon) | role / what it should show |
|-------|----------------------|-----------------------|----------------------------|
| 0     | 5k · 10k · 20k       | 64×32                 | street level — ALL drivable (our cr3) |
| 1     | 40k · 80k            | 32×32                 | suburb — drop service/living_street |
| 2     | 160k · 320k          | 32×32                 | town — residential thins/drops |
| 3     | 640k · 1.28M         | 32×16                 | district — collectors + arterials |
| 4     | 2.56M · 5.12M        | 8×4                   | region — arterials only |
| 5     | 10.24M · 20.48M      | 2×1                   | state — trunk/primary only |
| 6     | 40.96M               | 1×1                   | continent — trunk only |

DC-population per level (which display classes actually appear at each level) is read by
walking each level's block-set records (off_bsmr) -> blocks -> parcel lists -> parcel DCs.
That walk also enumerates every parcel for the disc-wide clean-room build.


## Open questions
- Confirm DC→scale-flag binding (Display Class Information Items, spec §7.2 (2)).
- Does the car hard-limit links/nodes per parcel? (parcel 280 ≈ 395 links at L0.)
- Secondary/tertiary cutoff level — empirical from disc once hierarchy is walked.
