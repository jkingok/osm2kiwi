# @@TITLE@@

A replacement map disc for Toyota/Lexus cars with the Denso DVD navigation that uses KIWI-format discs, built from
open data with kiwi-tools (commit `@@COMMIT@@`). Disc version: `@@VERSION_TEXT@@`.

This download does **not** contain a disc image. The unit's own software, voice, symbols and disc layout belong to
the maker of your factory disc, so they are not shared here. You combine this release with an image of the factory
map disc that came with your car, on your own computer, in one step.

## What you need

- The factory map DVD from your car, read into an image file. This release was made from **@@FACTORY_LABEL@@**
  (@@FACTORY_SIZE@@ bytes, sha256 `@@FACTORY_SHA256@@`). Any file name is fine.
- Python 3.8 or later: already on macOS and Linux; on Windows install it from
  [python.org](https://www.python.org/downloads/) (nothing else to install).
- Every file of this release in one folder, and about @@OUTPUT_SIZE@@ bytes of free space for the new image.

| File | What it is |
|---|---|
| `@@STEM@@.recipe.json` | how to put the image together |
| `splice_disc.py` | the tool that does it |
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
the file into the window). It checks the downloaded files and your factory image, writes `@@OUTPUT@@` into the
current folder (`-o` chooses another name), and checks the result. It ends with `OK:` and the image's sha256,
`@@OUTPUT_SHA256@@`.

If your factory image is not the one above, the tool says so and still tries; it only gives you an image when the
result is exactly right. A different disc of the same family usually fails here: the release then cannot be used
with it.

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
