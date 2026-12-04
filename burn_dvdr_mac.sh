#!/bin/bash
# burn_dvdr_mac.sh - burn a KIWI image to a blank single-layer DVD-R on macOS with the built-in hdiutil.
# DVD-R needs no book-type step (only DVD+R/+RW have one). One track, one closed session, read-back verified.
#
#   burn_dvdr_mac.sh IMAGE.iso            checks only (image, drive, media) and prints the plan
#   burn_dvdr_mac.sh IMAGE.iso --test     SIMULATED burn: drive goes through the motions, laser off,
#                                         the disc stays blank and reusable (DVD-R supports test writes)
#   burn_dvdr_mac.sh IMAGE.iso --go       real burn, then hdiutil's verify and our own sha256 read-back
# Env: SPEED=1 (drive uses its slowest supported speed at or above this)  EXPECT_SHA=<sha256 to require>
set -euo pipefail
IMG=${1:?usage: burn_dvdr_mac.sh IMAGE.iso [--test|--go]}; MODE=${2:-check}
SPEED=${SPEED:-1}; SS=2048; CAP=2298496          # DVD-R single layer
[ "$(uname -s)" = Darwin ] || { echo "macOS only (on Linux use burn_dvd.sh)"; exit 1; }
[ -f "$IMG" ] || { echo "no such image: $IMG"; exit 1; }
BYTES=$(stat -c %s "$IMG" 2>/dev/null || stat -f %z "$IMG"); (( BYTES % SS == 0 )) || { echo "image size not a multiple of 2048"; exit 1; }
SECT=$((BYTES / SS)); (( SECT <= CAP )) || { echo "image ($SECT sectors) does not fit DVD-R SL ($CAP)"; exit 1; }
echo "image: $IMG  $SECT sectors ($BYTES B)"
SHA=$(shasum -a 256 "$IMG" | cut -d' ' -f1); echo "sha256: $SHA"
[ -z "${EXPECT_SHA:-}" ] || [ "$SHA" = "$EXPECT_SHA" ] || { echo "sha256 does not match EXPECT_SHA"; exit 1; }
# anchors: ISO9660 PVD at sector 16, UDF AVDP at 256 and at the last sector
pvd=$(dd if="$IMG" bs=2048 skip=16 count=1 2>/dev/null | head -c 6 | xxd -p)
[ "$pvd" = "014344303031" ] || { echo "no ISO9660 PVD"; exit 1; }
for s in 256 $((SECT - 1)); do
  t=$(dd if="$IMG" bs=2048 skip=$s count=1 2>/dev/null | head -c 2 | xxd -p)
  [ "$t" = "0200" ] || { echo "no UDF AVDP at sector $s"; exit 1; }; done
echo "image: ISO9660 PVD ok, UDF AVDP @256 and @$((SECT - 1)) ok"
ST=$(drutil status 2>&1 || true); echo "$ST" | grep -E "Vendor|Type:|Name:|Space Free|Sessions|Writability" || true
grep -qE "Type: *DVD-R( |$)" <<<"$ST" || {
  echo "ERROR: drive does not report a DVD-R. (DVD+R: use burn_dvd.sh for the book-type step. DVD-RW: not recommended.)"; exit 2; }
if grep -qi "Writability:" <<<"$ST"; then
  grep -qi "Writability:.*blank" <<<"$ST" || { echo "ERROR: disc is not blank"; exit 2; }
else echo "WARNING: drutil did not report writability; could not confirm the disc is blank"; fi
DEVN=$(awk '/Name:/{print $NF; exit}' <<<"$ST")
OPTS=(-speed "$SPEED" -forceclose -noeject)
echo; echo "plan: hdiutil burn \"$IMG\" ${OPTS[*]}   (DAO, one closed session; hdiutil verifies the burn)"
echo "      then: sudo dd if=${DEVN:+${DEVN/\/dev\/disk//dev/rdisk}} bs=2048 count=$SECT | shasum -a 256  == $SHA"
case "$MODE" in
  check) echo; echo "CHECK ONLY. Next: --test (simulated, disc stays blank), then --go."; exit 0 ;;
  --test) echo; echo "SIMULATED burn (laser off)..."; hdiutil burn "$IMG" "${OPTS[@]}" -testburn
          echo "TEST BURN OK: drive and media accepted the job. The disc is still blank."; exit 0 ;;
  --go) ;;
  *) echo "unknown mode $MODE"; exit 1 ;;
esac
hdiutil burn "$IMG" "${OPTS[@]}"
sleep 5
ST=$(drutil status 2>&1 || true); DEVN=$(awk '/Name:/{print $NF; exit}' <<<"$ST")
[ -n "$DEVN" ] || { echo "burned, but could not find the disc device for read-back; run drutil status and verify by hand"; exit 3; }
RAW=${DEVN/\/dev\/disk//dev/rdisk}
echo "read-back from $RAW (asks for your password)..."
A=$(sudo dd if="$RAW" bs=2048 count="$SECT" 2>/dev/null | shasum -a 256 | cut -d' ' -f1)
[ "$A" = "$SHA" ] && echo "VERIFY OK: disc == image ($A)" || { echo "VERIFY FAILED: disc $A image $SHA"; exit 3; }
drutil eject >/dev/null 2>&1 || true
