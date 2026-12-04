# Burning (DVD+R, book type DVD-ROM, one closed session)

## Ubuntu 24.04 (current route)
1. Copy the image and the script from the build machine (USB stick, or `scp` over your LAN):
   `build/iso/WA_final_candidate.iso` and [`burn_dvd.sh`](/scripts/burn_dvd.sh).
2. On Ubuntu, check the copy is intact. The sha256 must equal the build machine's value
   (`shasum -a 256 build/iso/WA_final_candidate.iso` on the build machine):
   ```
   sha256sum WA_final_candidate.iso
   ```
3. Tools and permissions (once):
   ```
   sudo apt install growisofs dvd+rw-tools
   sudo usermod -aG cdrom $USER     # then log out and back in (or: newgrp cdrom)
   ```
   Don't use sudo for the burn itself: growisofs refuses to run under sudo.
4. Insert the blank DVD+R. If GNOME pops up a "blank disc" dialog, close it.
5. Dry run, then burn (the drive is usually `/dev/sr0`; `lsblk -o NAME,TYPE,MODEL | grep rom` lists it):
   ```
   bash burn_dvd.sh WA_final_candidate.iso
   DEV=/dev/sr0 bash burn_dvd.sh WA_final_candidate.iso --go
   ```
   The script stops before writing anything if it cannot open the drive (exit 4). It
   skips bitsetting when the drive already reports DVD-ROM book type, burns at the
   lowest speed offered (1x if possible), closes the disc, and ends with
   `VERIFY OK: disc == image`.

Rebuilding on Ubuntu instead of copying needs the factory ISO, all build inputs and
python3 + numpy; the image is deterministic, so copying it and checking the sha256 is equivalent.

## macOS (original notes)

Goal: make the burned DVD+R look as much like the pressed disc as recordable media allows:
**book type DVD-ROM** (bitsetting), **one track in one session, disc closed (finalized)**,
written from the exact image bytes and read back to verify.

## Tools on macOS
| Tool | Book type | Closed single session | Notes |
|---|---|---|---|
| `drutil burn` (built in) | no option | yes by default (`-appendable` is opt-in) | no bitsetting, so not enough on its own |
| `hdiutil burn` (built in) | no option | yes | same limitation |
| `xorriso`/`xorrecord` (installed) | no option | yes unless `-multi` | no bitsetting |
| **dvd+rw-tools** (`brew install dvd+rw-tools`) | **`dvd+rw-booktype`** | **`growisofs -dvd-compat`** closes the disc | the only Mac route to bitsetting |

Bitsetting is a drive-firmware feature. LiteOn, Samsung and LG burners do it out of the box;
Optiarc and Pioneer need modified firmware. If your drive refuses, the script stops (unless
`ALLOW_NO_BOOKTYPE=1`). Fallback: pass a USB burner through to the Windows VM in UTM and use
ImgBurn (Tools → Drive → Change Book Type → DVD-ROM, then Write image, "Finalise disc" on).

## Procedure
```
brew install dvd+rw-tools
cd $KIWI_WORK
kiwi-tools/scripts/build_wa_iso.sh                 # or the image you already have
# insert a blank single-layer DVD+R (Verbatim/MKM recommended)
drutil status                                  # note the /dev/diskN name
kiwi-tools/scripts/burn_dvd.sh build/iso/WA_261127.iso          # dry run: checks + prints commands
DEV=/dev/rdiskN kiwi-tools/scripts/burn_dvd.sh build/iso/WA_261127.iso --go
```
What `--go` runs:
```
dvd+rw-booktype -dvd-rom-spec -media  /dev/rdiskN    # this blank -> DVD-ROM (fallback: -unit+r)
growisofs -dvd-compat -speed=1 -Z /dev/rdiskN=IMAGE.iso  # one session, lead-out written, closed
dvd+rw-mediainfo /dev/rdiskN                          # expect Book Type DVD-ROM, Disc status complete
dd if=/dev/rdiskN bs=2048 count=<sectors> | shasum -a 256   # must equal shasum of the image
```
- Burns at **1x**, the slowest speed, for reliability in a 2010 DVD drive (`SPEED` overrides). The dry run lists the
  write speeds the drive offers for the inserted disc; if it can't go down to 1x (many DVD+R/drive pairs bottom out
  at 2.4x or 4x) it burns at the lowest one it offers and says so. Expect ~1 min per 80 MB at 1x (538 MB ≈ 7 min).
- Don't run growisofs with sudo; it refuses to start under sudo.
- If macOS mounts or claims the drive, `diskutil unmountDisk /dev/diskN` first (the script does).
- On macOS a blank disc may have no `/dev/diskN` yet; then pass `DEV` from `diskutil list`
  or growisofs's own error message. This part is untested on your Mac.

## Track and session layout vs the factory disc
Factory: pressed DVD-ROM, DVD-9 (two layers), one session, one track, read-only.
Ours: DVD+R single layer with book type DVD-ROM, one session, one track, closed. The layer
break has no equivalent on single layer; the image carries no layer info anyway.

Sources: growisofs(1) `-dvd-compat` ("unappendable recording (closed disk)"),
dvd+rw-booktype(1), Wikipedia "Book type", Homebrew formula dvd+rw-tools, ImgBurn forum drive list.

## Troubleshooting (first real run, 2026-11-27, LG BP50NB40 1.03, MCC 002 DVD+R)
- `dvd+rw-mediainfo /dev/rdisk21` worked; then the old script ran `diskutil unmountDisk` and every
  later open (`dvd+rw-booktype`, `growisofs`) failed with "unable to open: No such file or directory".
  The old script misread that as "drive refused bitsetting". Fixed: no unmount before writing, the
  node is checked before each step, and an open failure stops with exit 4 ("disc NOT written").
- The LG drive already reports `Media Book Type: 00h, DVD-ROM` for a blank DVD+R (drive-default
  bitsetting). The script then skips dvd+rw-booktype.
- MCC 002 at this drive: lowest write speed 2.4x, so 1x is not available and it burns at 2.4x.
- Set System Settings > CDs & DVDs > "When you insert a blank DVD" to **Ignore** and close any
  Finder "blank disc" dialog, so macOS does not hold the drive.
