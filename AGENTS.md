# Working on kiwi-tools (for developers and coding agents)

[README.md](/README.md) and [docs/guide/](/docs/guide) are written for end users who rebuild or make a map. This file
is for people and agents changing the code or docs.

## Layout
| Path | What lives there |
|---|---|
| [src/core/](/src/core) | KIWI readers/writers shared by everything: parcels ([kiwi_parcel.py](/src/core/kiwi_parcel.py)), ALLDATA levels ([kiwi_levels.py](/src/core/kiwi_levels.py)), REGION ([kiwi_route.py](/src/core/kiwi_route.py)), ISO reading |
| [src/display/](/src/display) | OSM to map display (ALLDATA.KWI): extracts, per-level content, names, street-level roads, budgets, assembly, compaction |
| [src/routing/](/src/routing) | OSM to route planning (REGION.KWI): link IDs, regions, verification |
| [src/index/](/src/index) | Search indexes (/IDX, INDEXDAT.KWI): POI, street address, minor indexes, zones ([README](/src/index/README.md)) |
| [src/opendata/](/src/opendata) | G-NAF and OSM POI extraction to clean CSVs ([README](/src/opendata/README.md)) |
| [src/disc/](/src/disc) | Disc image: ISO writer/profiler/audit, coverage pictures, identity stamps, pre-burn gate |
| [src/preview/](/src/preview) | Tile renderer and the nav mock |
| [src/analysis/](/src/analysis) | Comparison tools for factory discs |
| [src/legacy/](/src/legacy) | Early Mandurah experiments, kept for reference |
| [pipelines/wa/](/pipelines/wa) | One-command, checksummed Western Australia build ([build_all.sh](/pipelines/wa/build_all.sh)) |
| [pipelines/au/](/pipelines/au) | National (Australia) build: the step scripts used for Discs 4 and 5 |
| [pipelines/release/](/pipelines/release) | Shareable release of a built disc ([make_release.py](/pipelines/release/make_release.py)) and the user's splice tool ([splice_disc.py](/pipelines/release/splice_disc.py)), which rebuilds the image file by file from their factory disc; per-file factory/ours classification scripts |
| [scripts/](/scripts) | User-facing shell entry points (build, burn, mock, checks) |
| [docs/format/](/docs/format) | What we know about the format; [docs/history/](/docs/history) plans and logs as they were written |

## Conventions
- **Python environment:** `uv sync --locked` builds `.venv` from [pyproject.toml](/pyproject.toml) and [uv.lock](/uv.lock) with
  Python 3.13.16 ([.python-version](/.python-version)). Exact pins matter: the disc checksums depend on them
  ([check_env.py](/pipelines/wa/steps/check_env.py) refuses other versions). Change a pin only together with new checksums.
- **Every Python file** starts with a PEP 723 block (runnable tools) and the three-line path bootstrap that puts every
  `src/<area>/` on `sys.path` and defaults `KIWI_WORK`. Modules import each other by plain module name
  (`import kiwi_levels`); module names are unique across `src/` and must stay unique. New tool: copy the header of an
  existing one in the same folder and list its third-party imports (including those of local modules it imports) in
  `dependencies`. Three files ship in a release and run outside the repo on the downloader's computer, so they stay Python 3.9+
  standard library only: [splice_disc.py](/pipelines/release/splice_disc.py) (no path bootstrap; imports only the other
  two), [iso_build.py](/src/disc/iso_build.py) and [iso_profile.py](/src/disc/iso_profile.py) (their bootstrap does
  nothing when there is no repo around them).
- **Work folder:** inputs and outputs never live in the repo. Scripts find them through `KIWI_WORK` (default: the
  folder holding the checkout) and are run from there ([docs/guide/work-folder.md](/docs/guide/work-folder.md)).
- **Never commit** proprietary or factory-derived data: ISOs, KWI/IDX files, extracted parcels, rendered tiles, the KIWI
  spec PDF or text extracts, owner's manual notes, or transcriptions such as `src/index/genre_menu.csv` and
  `src/index/zone_table.json` (users regenerate those from their own disc). Run [scripts/check_clean.sh](/scripts/check_clean.sh)
  before every commit and push; it also rejects machine-specific paths.
- **Docs:** link files relative to the repo root (`[x](/path/to/x)`), cite external sources by URL (KIWI spec:
  [kiwi-w.org documents](https://kiwi-w.org/documents_eng.html), not redistributed). Write for someone who has never
  seen this project: no personal names, machines, or session/agent plumbing.
- **Determinism:** no clocks or randomness in build outputs; version strings and stamps come from the disc profile.
- **Routing freeze:** changes to REGION, link IDs or route tables change how the car routes; record them in
  [docs/DISC_LOG.md](/docs/DISC_LOG.md) and give each car disc a new version.

## Checking a change
- `uv run --quiet path/to/tool.py --help` for an import check; `uv run python -m compileall -q src pipelines`.
- Full check: rebuild a profile in a new, empty `WORK` folder and run its `verify` stage
  ([pipelines/wa/README.md](/pipelines/wa/README.md)); every image goes through `iso_audit.py` and `preburn_check.py`.
- History of how the repo was assembled: [docs/history/MERGE_2026-12-04.md](/docs/history/MERGE_2026-12-04.md).
