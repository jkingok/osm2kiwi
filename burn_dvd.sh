#!/bin/bash
# burn_dvd.sh - burn a KIWI image to a single-layer DVD+R, DVD-R or DVD-RW as a "pressed-like" disc:
#   ONE track, ONE session, disc CLOSED (finalized), read-back verified.
#   DVD+R/+RW: book type set to DVD-ROM (bitsetting). DVD-R/-RW: no book type exists (already DVD-ROM
#   compatible), written Disc-At-Once (no linking blocks). DVD-RW: works but reflects less light than
#   DVD-R, so older car drives may struggle; prefer DVD-R.
# Linux (Ubuntu 24.04): sudo apt install growisofs dvd+rw-tools ; you must be in group 'cdrom'
# macOS:                brew install dvd+rw-tools
#
#   burn_dvd.sh IMAGE.iso              dry run: checks image, drive, media; prints the commands
#   burn_dvd.sh IMAGE.iso --go         actually set book type (if needed), burn, verify
# Env: DEV (Linux default /dev/sr0; macOS auto from drutil)  SPEED=1 (slowest; falls back to the
#      lowest speed the drive offers)  ALLOW_NO_BOOKTYPE=1 (burn even if bitsetting is refused)
set -euo pipefail
IMG=${1:?usage: burn_dvd.sh IMAGE.iso [--go]}; GO=${2:-}
SPEED=${SPEED:-1}                       # 1x = slowest, most reliable (the owner, 2026-11-27)
SS=2048; CAP=2295104                    # DVD+R single layer (DVD-R SL holds 2,298,496): use the smaller
OS=$(uname -s)
for t in growisofs dvd+rw-booktype dvd+rw-mediainfo; do
  command -v "$t" >/dev/null || { [ "$OS" = Darwin ] && echo "missing $t: brew install dvd+rw-tools" \
    || echo "missing $t: sudo apt install growisofs dvd+rw-tools"; exit 1; }; done
[ "$(id -u)" = 0 ] && { echo "Don't run as root/sudo: growisofs refuses. On Linux add yourself to group cdrom."; exit 1; }
sha() { if command -v sha256sum >/dev/null; then sha256sum | cut -d' ' -f1; else shasum -a 256 | cut -d' ' -f1; fi; }
BYTES=$(stat -c %s "$IMG" 2>/dev/null || stat -f %z "$IMG")
(( BYTES % SS == 0 )) || { echo "image size not a multiple of 2048"; exit 1; }
SECT=$((BYTES / SS)); echo "image: $IMG  $SECT sectors ($BYTES B)  sha256 $(sha < "$IMG")"
(( SECT <= CAP )) || { echo "image does not fit a single-layer DVD ($CAP sectors)"; exit 1; }
python3 - "$IMG" <<'PY'
import sys,struct,os; f=open(sys.argv[1],'rb'); n=os.path.getsize(sys.argv[1])//2048
f.seek(16*2048); assert f.read(6)==b'\x01CD001', 'no PVD'
for s in (256,n-1):
    f.seek(s*2048); t=struct.unpack('<HHBBHHHI',f.read(16)); assert t[0]==2 and t[7]==s, f'no AVDP @{s}'
print('image: ISO9660 PVD ok, UDF AVDP @256 and @%d ok'%(n-1))
PY
if [ "$OS" = Darwin ]; then
  drutil status
  if [ -z "${DEV:-}" ]; then BSD=$(drutil status | awk '/Name:/{print $NF; exit}'); [ -n "$BSD" ] && DEV=${BSD/\/dev\/disk//dev/rdisk}; fi
  NODE=${DEV:+${DEV/rdisk/disk}}
else
  DEV=${DEV:-/dev/sr0}; NODE=$DEV
  [ -r "$DEV" ] && [ -w "$DEV" ] || { echo "No read/write access to $DEV. Run: sudo usermod -aG cdrom \$USER, then log out and in (or: newgrp cdrom)."; exit 1; }
  if findmnt -rn -S "$DEV" >/dev/null 2>&1; then echo "$DEV is mounted (not blank?). Unmount it first: udisksctl unmount -b $DEV"; exit 1; fi
fi
[ -n "${DEV:-}" ] || { echo "No device node for the media. Insert a blank DVD+R and set DEV."; exit 1; }
echo "device: $DEV"
MI=$(dvd+rw-mediainfo "$DEV" 2>&1 || true)
grep -qiE "unable to open|No such file|Permission denied|Resource busy" <<<"$MI" && { echo "$MI" | head -5; echo "ERROR: cannot open $DEV"; exit 4; }
echo "$MI" | grep -E "INQUIRY|Mounted Media|Media Book Type|Disc status|Free Blocks|Number of Sessions" || true
MEDIA=$(sed -n 's/.*Mounted Media: *\([0-9A-Fa-f]*h\).*/\1/p' <<<"$MI" | head -1)
case "$MEDIA" in
  1Bh) KIND=plusr ;;                         # DVD+R
  1Ah) KIND=plusr; echo "NOTE: DVD+RW" ;;
  11h) KIND=minusr ;;                        # DVD-R Sequential
  14h) KIND=minusr; echo "WARNING: DVD-RW: lower reflectivity than DVD-R; some car drives read it poorly. Prefer DVD-R." ;;
  13h) echo "DVD-RW is in Restricted Overwrite mode. Blank it to sequential first (about 15-60 min):"
       echo "  dvd+rw-format -blank=full $DEV"; exit 6 ;;
  2Bh|15h|16h) echo "dual-layer media ($MEDIA): not supported here, use single-layer DVD-R or DVD+R"; exit 6 ;;
  *)   echo "WARNING: unrecognised media '$MEDIA'"; KIND=unknown ;;
esac
echo "media: $MEDIA ($KIND)"
if ! grep -qi "Disc status: *blank" <<<"$MI"; then
  if [ "$MEDIA" = 14h ]; then echo "DVD-RW is not blank. Blank it first: dvd+rw-format -blank=full $DEV"; exit 6; fi
  echo "WARNING: media is not blank"; fi
SPEEDS=$(sed -n 's/.*Write Speed #[0-9]*: *\([0-9.]*\)x.*/\1/p' <<<"$MI" | sort -n | uniq | tr '\n' ' ')
MINSP=$(echo $SPEEDS | awk '{print $1}')
if [ -n "$MINSP" ]; then
  echo "write speeds offered for this disc: ${SPEEDS}x"
  if awk "BEGIN{exit !($MINSP > $SPEED)}"; then echo "NOTE: cannot go down to ${SPEED}x; lowest offered is ${MINSP}x, burning at ${MINSP}x"; SPEED=$MINSP
  else echo "burning at ${SPEED}x"; fi
else echo "NOTE: drive did not report write speeds; asking for ${SPEED}x (drive uses its closest)"; fi
GFLAGS=(-dvd-compat)
if [ "$KIND" = minusr ]; then BTNOTE="not applicable to DVD-R/-RW (skipped)"; GFLAGS+=(-use-the-force-luke=dao)
elif grep -q "Media Book Type: *00h, DVD-ROM" <<<"$MI"; then BTNOTE="drive already reports DVD-ROM book type: bitsetting skipped"
else BTNOTE="dvd+rw-booktype -dvd-rom-spec -media $DEV  (fallback -unit+r)"; fi
echo; echo "plan: book type: $BTNOTE"
echo "      growisofs ${GFLAGS[*]} -speed=$SPEED -Z $DEV=$IMG   (one track, one session, disc closed)"
echo "      dvd+rw-mediainfo $DEV ; dd if=$DEV bs=2048 count=$SECT | sha256  == image sha256"
[ "$GO" = "--go" ] || { echo; echo "DRY RUN only. Add --go to burn."; exit 0; }

# --- burn. No unmount before writing (on macOS 'diskutil unmountDisk' made the node vanish, 2026-11-27).
need_node() { [ -e "$NODE" ] || { echo "ERROR: $NODE no longer exists ($1). The disc was NOT written."; exit 4; }; }
opens_failed() { grep -qiE "unable to open|No such file|Resource busy|Permission denied" <<<"$1"; }
need_node "before book type"
if [ "$KIND" = minusr ]; then echo "book type: not applicable to DVD-R/-RW"
elif ! grep -q "Media Book Type: *00h, DVD-ROM" <<<"$MI"; then
  BTOK=0
  for unit in -media -unit+r; do for spec in -dvd-rom-spec -dvd-rom; do
    OUT=$(dvd+rw-booktype $spec $unit "$DEV" 2>&1) && { BTOK=1; echo "book type set ($spec $unit)"; break 2; }
    echo "$OUT"
    opens_failed "$OUT" && { need_node "dvd+rw-booktype could not open it"; echo "ERROR: dvd+rw-booktype could not open $DEV (busy/permission), not a bitsetting refusal. Disc NOT written."; exit 4; }
  done; done
  if [ $BTOK = 0 ]; then
    [ "${ALLOW_NO_BOOKTYPE:-}" = 1 ] && echo "WARNING: drive refused bitsetting; burning as book type DVD+R" \
      || { echo "Drive refused bitsetting (it answered; it did not fail to open). ALLOW_NO_BOOKTYPE=1 to burn anyway."; exit 2; }
  fi
else echo "book type: drive already reports DVD-ROM; not changing it"; fi
need_node "before growisofs"
set +e; growisofs "${GFLAGS[@]}" -speed="$SPEED" -Z "$DEV=$IMG"; RC=$?; set -e
if [ $RC != 0 ]; then
  echo "ERROR: growisofs exited $RC. Check: dvd+rw-mediainfo $DEV | grep -E 'Disc status|Book Type'"
  echo "If it still says 'Disc status: blank', nothing was written and you can retry."; exit 5; fi
if [ "$OS" = Darwin ]; then sleep 5; drutil tray close 2>/dev/null || true; sleep 10
else eject -t "$DEV" 2>/dev/null || true; sleep 15; fi
dvd+rw-mediainfo "$DEV" | grep -E "Media Book Type|Disc status|Number of Sessions|State of Last Session" || true
A=$(dd if="$DEV" bs=2048 count="$SECT" 2>/dev/null | sha); B=$(sha < "$IMG")
[ "$A" = "$B" ] && echo "VERIFY OK: disc == image ($A)" || { echo "VERIFY FAILED: disc $A image $B"; exit 3; }
