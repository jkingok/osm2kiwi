# Share a map

A built disc image holds the unit's own software, voice, symbols and parts of the factory map file, so the image itself
is never shared. Instead, the `release` stage of [pipelines/au/build_all.sh](/pipelines/au/build_all.sh) and
[pipelines/wa/build_all.sh](/pipelines/wa/build_all.sh) writes a folder that holds our files and a list of the rest,
plus a small tool that puts the image together on the downloader's computer from their own factory disc image. That is
much quicker than a build: it reads the factory image's file system, copies or patches files and writes a new image
with [iso_build.py](/src/disc/iso_build.py), the same writer the `disc` stage uses.

## What the release folder holds

`WORK/release/` (override with `RELEASE_DIR`), written by [make_release.py](/pipelines/release/make_release.py) after
the `disc` stage:

| File | What it is |
|---|---|
| `<image>.recipe.json` | every file of the image and where it comes from (below), the factory files left off, the volume fields that change (the disc's own volume id), and the sha256 of the image |
| `<image>.data.000`, `.001`, ... | our bytes, xz-compressed in independent 32 MiB frames, in parts of at most 1 GiB (GitHub allows up to 2 GiB per release file) |
| [splice_disc.py](/pipelines/release/splice_disc.py), [iso_build.py](/src/disc/iso_build.py), [iso_profile.py](/src/disc/iso_profile.py) | the downloader's tool: Python 3.9 or later, standard library only, on macOS, Windows and Linux |
| `README.md` | instructions for the downloader, from [RELEASE_README.md](/pipelines/release/RELEASE_README.md) |
| `SHA256SUMS` | checksums of the files above |

Beside the folder, the stage writes `<image>-release.zip`: the same files in one archive with one top folder,
`<image>-release/`, ready to upload. The parts are already compressed, so the zip only stores them; its dates and modes
are fixed, so the same folder always gives the same zip. It warns if the zip is over 2 GiB, GitHub's limit for one
file; then upload the folder's files instead.

Each file of the built image is put in one of four lists by comparing it with the factory file of the same path:

| List | Which files | What the release holds |
|---|---|---|
| take | identical to the factory file (`LOADING.KWI`, firmware, voice, symbols, kept indexes) | its size and sha256 |
| patch | a changed factory file that still holds factory content, as listed in [encumbered.txt](/pipelines/release/encumbered.txt) (`ALLDATA.KWI`, the NZ zone indexes) | pieces to copy from the factory file (offset, length, sha256) and our pieces |
| replace | any other changed factory file (`COVERAGE/` pictures, `REGION.KWI`, `INDEXDAT.KWI`, `VERSION.TXT`, rebuilt indexes) | the whole file |
| new | not on the factory disc (`ZSOURCE/`, new indexes) | the whole file |

Factory files that are not on the built image are listed as dropped. Patch pieces are found by whole 2048-byte blocks
anywhere in the factory file (so the ALLDATA support tail is found after it moves) and, inside a block that is at least
half the same as its factory counterpart, by runs of 32 or more equal bytes that are not all one byte value (patched
headers and tables). The rest of a patched file is shipped. In `ALLDATA.KWI` the Management Header Table (record addresses) is always
shipped, copy pieces are cut at every record start and each carries its record number and its offset in that record,
and one-repeated-byte filler is shipped at the end of each record and inside records under 1 MiB (record 21's cell
mask), so an earlier factory edition whose Denso support records sit at other places, like the 2014 disc against the
2017 one, still gives every piece. A file that is not in the list is shipped whole even where
parts of it match the factory file, such as the header and colour table of a coverage picture. When a build starts
keeping factory content in another file, add that file (or a glob pattern) to the list with the reason;
`make_release.py --encumbered FILE` uses another list.

The stage also writes `WORK/release_report.tsv`, which lists per disc file its list, its size, how many bytes come
from the factory disc and how many are shipped. Read it before publishing; it stays out of the release folder.

Last, the stage runs the release's own `splice_disc.py` on your factory image into a temporary file and checks that it
reproduces the built image exactly (`RELEASE_SELFTEST=0` skips this; it needs room for one more image).

`make_release.py --compress zstd` ships zstd frames instead of xz. Those need Python 3.14 or later, or the
`zstandard` package, on both sides; xz is in every Python 3, including the 3.9 that comes with macOS's command line
tools. `--compress zlib` is quickest to make and largest.

## Run it

```sh
kiwi-tools/pipelines/au/build_all.sh pipelines/au/discs/au_r26_v04.env release     # after disc
```

A full build runs it between `disc` and `verify`. With more than one disc in `FACTORY_DISCS`, it makes one release
per disc: `WORK/release` for the first and `WORK/release_<part number>` for each other, each made and checked against
the disc it is for ([pipelines/au/README.md](/pipelines/au/README.md)). Upload each to the same release page and say
which disc each one needs. To check the tools themselves on synthetic discs (no factory
data, a few seconds; `--python` also runs the splice with another Python):
`uv run kiwi-tools/pipelines/release/selftest_release.py`.

## Publish it

Upload `<image>-release.zip` (or every file in the release folder) as an asset of one release (for example a GitHub
Release) and say which
factory disc it needs; the README in the folder already does. Each image gets its own recipe and data file names, so
two discs can share one release page. Compressed bytes can differ between library versions, but the recipe checks each
frame's uncompressed sha256, so use the folder from one build as a whole.

## What the downloader does

1. Downloads and unzips the release, and makes an image of their factory disc ([factory-disc.md](/docs/guide/factory-disc.md); any file name).
2. In the release folder: `python3 splice_disc.py /path/to/factory.iso` (Windows: `py splice_disc.py C:\path\to\factory.iso`).
   It checks the downloaded parts, checks the taken files and patch pieces against the factory disc the release was
   made from, writes the image and compares it with the built one.
3. Burns and checks it ([burning.md](/docs/guide/burning.md)).

A factory disc of another edition gets warnings, not a refusal: a taken file that differs is used as it is, a patch
piece that is not where expected is looked for first at its offset in the same Management Header record of the user's
`ALLDATA.KWI`, then at the same place within a block elsewhere in the factory file, and used where it is found (a piece
found nowhere is taken from the same place in its record, or the same offset), factory files that the release does not
list are left off, and the image is written. Every file written is then compared with the built image's sha256: when
all match, the tool ends with `OK:` (only the file places differ, which follow the user's factory disc); otherwise it
names the files that differ and warns that the image is not identical. The tool stops without an image only when it cannot make one: a file the
recipe takes or patches is missing, a data part is missing or damaged, or there is not enough disk space.
