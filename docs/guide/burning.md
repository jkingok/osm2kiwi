# Burn and check a disc

## Burn
Use a blank single-layer **DVD-R** (Verbatim recommended). DVD-R needs no extra "book type" step and every disc so far
was burned this way. The scripts write one track in one closed session at the slowest speed, then read the disc back
and compare it with the image.

**macOS** (built-in tools only):
```sh
cd ~/kiwi-work
kiwi-tools/scripts/burn_dvdr_mac.sh build_au_r26_v04/disc/AU_R26_V04_osm.iso          # checks only
kiwi-tools/scripts/burn_dvdr_mac.sh build_au_r26_v04/disc/AU_R26_V04_osm.iso --test   # optional: simulated burn, disc stays blank
kiwi-tools/scripts/burn_dvdr_mac.sh build_au_r26_v04/disc/AU_R26_V04_osm.iso --go     # burn
```
**Linux** (`sudo apt install growisofs dvd+rw-tools`, and be in the `cdrom` group):
```sh
kiwi-tools/scripts/burn_dvd.sh IMAGE.iso         # checks only
kiwi-tools/scripts/burn_dvd.sh IMAGE.iso --go    # burn
```
Both end with `VERIFY OK`. Anything else: do not use that disc.

## Check in the car
1. Park, engine running (not just accessory power), handbrake on, and keep the factory disc in the car.
2. Insert the new disc, wait for it to load fully and check the version label on the map screen.
3. Step the zoom from the closest to the widest scale and back, one step at a time, waiting for each to draw. Repeat
   over the busiest area you plan to drive in.
4. Tap a street; search for an address and a point of interest; route to each.
5. Any freeze, reboot or missing map: stop, eject when possible, put the factory disc back and do not drive with
   the new disc.
6. Only then drive. Note what worked and what did not (a disc log like [docs/DISC_LOG.md](/docs/DISC_LOG.md) helps).

Earlier burning notes (DVD+R book type, other tools): [docs/history/BURN_NOTES_2026-11.md](/docs/history/BURN_NOTES_2026-11.md).
