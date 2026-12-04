#!/usr/bin/env bash
# check_clean.sh - fail if anything that looks like proprietary disc data is tracked or staged.
# Run from the repo root: before every commit and before any push to GitHub.
set -uo pipefail
cd "$(git rev-parse --show-toplevel)"
bad=0
files=$(git ls-files --cached)
# 1. disc-data / binary extensions
echo "$files" | grep -i -E '\.(kwi|idx|iso|bin|dat|bmp|png|pkl|npz|gz|zip|pbf|osm|tar)$|\.part_' && { echo "FAIL: disc data or binary file tracked"; bad=1; }
# 2. named factory-derived files
echo "$files" | grep -E '(^|/)(genre_menu\.csv|zone_table\.json|\.spec_ch11\.txt|layout(_ref)?\.json)$' && { echo "FAIL: factory-derived file tracked"; bad=1; }
# 3. size: nothing over 512 KB
while IFS= read -r f; do [ -f "$f" ] && [ "$(wc -c < "$f")" -gt 524288 ] && { echo "FAIL: $f is over 512 KB"; bad=1; }; done <<< "$files"
# 4. binary content
while IFS= read -r f; do [ -f "$f" ] && ! grep -Iq . "$f" 2>/dev/null && [ -s "$f" ] && { echo "FAIL: $f is binary"; bad=1; }; done <<< "$files"
# 5. raw factory byte strings (DENSO copyright field as hex)
git grep -n -i -E '44454e534f20434f52504f52''4154494f4e' -- . ':!scripts/check_clean.sh' && { echo "FAIL: factory header bytes in a tracked file"; bad=1; }
# 6. machine-specific paths (home folders, mounts, scratch dirs)
git grep -n -E '/Users/[a-z]|/home/[a-z]+/|/sessions/|/mnt/user-data|scratchpad' -- . ':!scripts/check_clean.sh' && { echo "FAIL: machine-specific path in a tracked file"; bad=1; }
[ $bad = 0 ] && echo "check_clean: OK ($(echo "$files" | wc -l | tr -d ' ') tracked files)"
exit $bad
