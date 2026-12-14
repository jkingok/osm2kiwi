# @@TITLE@@

A replacement map disc for Toyota/Lexus cars with the Denso DVD navigation that uses KIWI-format discs, built from
open data with kiwi-tools (commit `@@COMMIT@@`). Disc version: `@@VERSION_TEXT@@`.

This download does **not** contain a disc image. The unit's own software, voice, symbols and disc layout belong to
the maker of your factory disc, so they are not shared here. You combine this release with an image of the factory
map disc that came with your car, on your own computer, in one step.

## What you need

- The factory map DVD from your car, read into an image file. This release was made from **@@FACTORY_LABEL@@**
  (volume `@@FACTORY_VOLUME@@`); another edition of the same family may work too (see step 2). Any file name is fine.
- @@PYTHON@@: already on macOS (with the command line tools) and Linux; on Windows install it from
  [python.org](https://www.python.org/downloads/) (nothing else to install).
- This release unzipped (`@@STEM@@-release.zip` holds one folder with every file), and about @@OUTPUT_SIZE@@ bytes
  of free space for the new image.

| File | What it is |
|---|---|
| `@@STEM@@.recipe.json` | the list of files on the new disc and where each comes from |
| `splice_disc.py` | the tool that puts the image together |
| `iso_build.py`, `iso_profile.py` | the disc image reader and writer it uses |
@@PARTS@@
| `SHA256SUMS` | checksums of all of the above |

## 1. Make an image of your factory disc

Read the whole disc, not just its files.

- **macOS**: `diskutil list` to find the DVD (for example `/dev/disk4`), `diskutil unmountDisk /dev/disk4`, then
  `dd if=/dev/rdisk4 of="$HOME/factory.iso" bs=2048`
- **Linux**: `dd if=/dev/sr0 of="$HOME/factory.iso" bs=2048 status=progress`
- **Windows**: any tool that saves a DVD as an `.iso` image sector by sector (for example ImgBurn, "Create image file
  from disc").

Keep this image to yourself.

## 2. Splice

Open a terminal (Windows: Command Prompt or PowerShell) in the folder with the release files and run:

```sh
python3 splice_disc.py /path/to/factory.iso
```

On Windows the command is `py splice_disc.py C:\path\to\factory.iso`. Without a path, it asks for one (you can drag
the file into the window). It reads the file system of your factory image and makes a new image in the current folder
(`-o` chooses another name):

- @@TAKE@@ files (the unit's software, voice and symbols) are taken from your factory disc as they are;
- @@PATCH@@ files (the map file, ALLDATA.KWI) are put together from pieces of your factory
  file and the downloaded data; each piece is checked against the factory disc this release was made from;
- every other file (map coverage pictures, route data, search indexes, the source list) comes from the download.

It ends with `OK:` when the image is identical to the one built for this release (sha256 `@@OUTPUT_SHA256@@`).

If your factory disc is another edition, it says which files or pieces differ, looks for pieces that moved (on an
earlier disc the map file's support records sit at other places), uses your files where they differ, and still writes
the image. It then compares every file of the new image with the one built for this release. When they all match, it
ends with `OK:` and says that only the places of the files on the disc differ, which follow your factory disc; the
map on it is the tested one. Otherwise it ends with a warning that names the files that differ. Such an image is
untested: try it in the car as below, with your factory disc at hand. It stops without an image only when it cannot
make one (a file it needs is missing from your disc, a download is damaged or incomplete, or the disk is full).

## 3. Burn and try it

Burn `@@OUTPUT@@` to a blank single-layer **DVD-R** at the slowest speed and let the burner verify the disc
(macOS: `hdiutil burn @@OUTPUT@@`; Windows: right-click the image, "Burn disc image", tick "Verify disc after
burning"; Linux: `growisofs -dvd-compat -Z /dev/sr0=@@OUTPUT@@`).

In the car: park with the engine running, keep the factory disc with you, insert the new disc and wait for it to
load. Step through every zoom level, search for an address and route to it before you drive with it. If the unit
freezes, restarts or shows no map, eject the disc and put the factory disc back.

Use it at your own risk. Open data has gaps and errors; always follow road signs and road rules.

## Sources and licences

The map is built from OpenStreetMap (© OpenStreetMap contributors, [ODbL 1.0](https://opendatacommons.org/licenses/odbl/1-0/))
and, as listed on the disc, G-NAF (Geoscape Australia, [Open G-NAF EULA](https://data.gov.au/data/dataset/geocoded-national-address-file-g-naf)),
ABS Census 2021 ([CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)) and Main Roads WA open data
([CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)). The finished disc carries a `/ZSOURCE` folder with the
list of source files (address and sha256) and the scripts that built it.
