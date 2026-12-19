# Burn and check a disc

## Burn
Use a blank single-layer **DVD-R** (Verbatim recommended), never DVD+R or DVD-RW. Every disc so far was burned on DVD-R,
which needs no "book type" step, so your computer's own disc burner does the job. Burn the **image** (it becomes the
whole disc), choose the slowest speed offered and keep the check after burning on:

- **macOS:** in Finder, right-click the `.iso` and choose **Burn Disk Image "…" to Disc**, open the options, pick the
  slowest **Burn Speed** and tick **Verify burned data**.
- **Windows:** right-click the `.iso`, **Burn disc image**, tick **Verify disc after burning**.
- **Linux:** a disc burner such as Brasero or K3b, with its **burn image** option and its check after burning.

Do not drag the `.iso` onto a blank disc: that makes a data disc holding the `.iso` file, which the car cannot read.
If the check after burning fails, do not use that disc.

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
