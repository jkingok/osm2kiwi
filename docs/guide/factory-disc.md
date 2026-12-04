# Make an image of your factory disc

The build copies the unit's own software, voice, symbols and the disc layout from your factory map DVD, so you need
an exact image of it. Use the disc that came with your car; do not share the image.

**macOS**
```sh
diskutil list                         # find the DVD, e.g. /dev/disk4
diskutil unmountDisk /dev/disk4
dd if=/dev/rdisk4 of="$HOME/kiwi-work/464210-2900 Aus 24 NZ 13.iso" bs=2048
```
**Linux**
```sh
dd if=/dev/sr0 of="$HOME/kiwi-work/464210-2900 Aus 24 NZ 13.iso" bs=2048 status=progress
```
Then check it (about 2 minutes):
```sh
shasum -a 256 "$HOME/kiwi-work/464210-2900 Aus 24 NZ 13.iso"     # Linux: sha256sum
```
The tools were developed with disc **464210-2900** (Australia 24 / New Zealand 13, 5,138,743,296 bytes), sha256
`52c6105903e6b84a952f6dd246b3efae6a906d4eb25dbeb17912189736acd7b2`. If yours differs, the published maps will not
rebuild bit for bit; a different disc of the same family may still work for [a new map](/docs/guide/make-a-new-map.md),
but it is untested.
