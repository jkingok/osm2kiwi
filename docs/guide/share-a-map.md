# Share a map

A built disc image holds the unit's own software, voice, symbols and parts of the factory map file, so the image itself
is never shared. Instead, the `release` stage of [pipelines/au/build_all.sh](/pipelines/au/build_all.sh) and
[pipelines/wa/build_all.sh](/pipelines/wa/build_all.sh) writes a folder that holds only what is not on the factory disc,
plus a small tool that puts the image together on the downloader's computer from their own factory disc image.

## What the release folder holds

`WORK/release/` (override with `RELEASE_DIR`), written by [make_release.py](/pipelines/release/make_release.py) after
the `assemble` stage:

| File | What it is |
|---|---|
| `<image>.recipe.json` | how to rebuild the image byte for byte: ranges to copy from the factory image, fills, and literal data; sha256 of the expected factory image, of the factory bytes used and of the result |
| `<image>.data.000`, `.001`, ... | the literal data, zlib-compressed, in parts of at most 1 GiB (GitHub allows up to 2 GiB per release file) |
| [splice_disc.py](/pipelines/release/splice_disc.py) | the downloader's tool: Python 3.8 or later, standard library only, on macOS, Windows and Linux |
| `README.md` | instructions for the downloader, from [RELEASE_README.md](/pipelines/release/RELEASE_README.md) |
| `SHA256SUMS` | checksums of the files above |

What counts as "not on the factory disc" is decided byte by byte against the factory image, not from a list of files:

- a 2048-byte sector that exists anywhere on the factory disc is copied from it (firmware, voice, the ALLDATA support
  tail even after it moves, any factory file kept as it is);
- a sector of one repeated byte is a fill;
- any other sector is compared with its factory counterpart (the sector at the same place, or the continuation of the
  copied block before or after it). When at least half of it is equal (patched headers and tables, file system
  records, the first sector of a moved block), only the bytes that differ are shipped; otherwise runs of 32 or more
  equal bytes are still copied and the rest is shipped.

So the data never holds a factory sector or a 32-byte run of factory bytes at its counterpart place. The stage also
writes `WORK/release_report.tsv`, which lists per disc file how many bytes come from the factory disc and how many are
shipped (and of those, how many sit inside factory-derived sectors, such as the ALLDATA header and management frame).
Read it before publishing; it stays out of the release folder.

Last, the stage runs the release's own `splice_disc.py` on your factory image into a temporary file and checks that it
reproduces the built image exactly (`RELEASE_SELFTEST=0` skips this; it needs room for one more image).

## Run it

```sh
kiwi-tools/pipelines/au/build_all.sh pipelines/au/discs/au_r26_v04.env release     # after assemble
```

A full build runs it between `assemble` and `verify`. To check the tools themselves on synthetic images (no factory
data, a few seconds): `uv run kiwi-tools/pipelines/release/selftest_release.py`.

## Publish it

Upload every file in the release folder as an asset of one release (for example a GitHub Release) and say which
factory disc it needs; the README in the folder already does. Each image gets its own recipe and data file names, so
two discs can share one release page. The zlib parts can differ in bytes between machines (zlib versions differ), but
the recipe checks the uncompressed data, so use the folder from one build as a whole.

## What the downloader does

1. Makes an image of their factory disc ([factory-disc.md](/docs/guide/factory-disc.md); any file name).
2. In the release folder: `python3 splice_disc.py /path/to/factory.iso` (Windows: `py splice_disc.py C:\path\to\factory.iso`).
   It checks the downloaded parts and their factory image, writes the image, and keeps it only when its sha256 matches.
   A factory image that differs from the expected one is still tried, with a warning; only the parts the release
   reads must match.
3. Burns and checks it ([burning.md](/docs/guide/burning.md)).
