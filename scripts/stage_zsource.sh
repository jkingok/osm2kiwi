#!/bin/bash
# stage_zsource.sh OUTDIR [VERSION] -- stage the /ZSOURCE folder for a self-describing car disc.
# Writes OUTDIR/README.md and OUTDIR/KIWITOOL.ZIP, and OUTDIR/puts.txt with one --put per file for iso_build.py.
# Source files are referenced in place (copied as-is onto the disc by iso_build). See docs/design/SELF_DESCRIBING_DISC.md.
# Env: PRADO (work folder; default $KIWI_WORK, else the folder holding the repo), SOURCES (space-separated paths, default = national set),
#      EXTRA_REFS (paths listed by URL/date/hash only, default = G-NAF), MAP_ISO (the disc image WITHOUT ZSOURCE:
#      room = DVD-R cap - its size - 64 MB margin) or FIT_BYTES (room for ZSOURCE, overrides MAP_ISO).
# the owner 2026-11-29: if the source files are collectively too large, put NONE of them on the disc; the README then
# lists every source by URL, download date and sha256 (always listed, copied or not).
set -euo pipefail
OUT=${1:?OUTDIR}; VER=${2:-R26_Vxx}
PRADO=${PRADO:-${KIWI_WORK:-$(cd "$(dirname "$0")/../.." && pwd)}}
SOURCES=${SOURCES:-"$PRADO/australia-261127.osm.pbf $PRADO/opendata/abs/2021_GCP_SAL_for_AUS_short-header.zip $PRADO/opendata/abs/2021_GCP_LGA_for_AUS_short-header.zip $(ls $PRADO/opendata/mrwa/*.geojson.gz* | tr '\n' ' ') $PRADO/opendata/mrwa/MANIFEST.tsv"}
EXTRA_REFS=${EXTRA_REFS:-"$PRADO/g-naf_nov26_allstates_gda2020_psv_120.zip"}
if [ -z "${FIT_BYTES:-}" ] && [ -n "${MAP_ISO:-}" ]; then FIT_BYTES=$(( 2298496*2048 - $(wc -c < "$MAP_ISO" | tr -d " ") - 64*1024*1024 )); fi
export FIT_BYTES=${FIT_BYTES:-0} EXTRA_REFS
mkdir -p "$OUT"; T=$(mktemp -d)
for b in $(git -C "$PRADO/kiwi-tools" for-each-ref --format='%(refname:short)' refs/heads); do
  git -C "$PRADO/kiwi-tools" archive --format=zip --prefix="$b/" -o "$T/$b.zip" "$b"; done
PRADO="$PRADO" python3 - "$OUT" "$VER" "$T" $SOURCES <<'EOF'
import sys, os, glob, zipfile, hashlib, subprocess, datetime
out, ver, tmp, srcs = sys.argv[1], sys.argv[2], sys.argv[3], sys.argv[4:]
EXCL = ("genre_menu.csv",)            # Denso-derived text: never on the disc's open folder
z = zipfile.ZipFile(os.path.join(out, "KIWITOOL.ZIP"), "w", zipfile.ZIP_DEFLATED, compresslevel=9); n = 0
for f in sorted(glob.glob(tmp + "/*.zip")):
    src = zipfile.ZipFile(f)
    for i in src.infolist():
        if i.filename.endswith(EXCL) or "__pycache__" in i.filename: continue
        z.writestr(i, src.read(i)); n += 1
for f in sorted(glob.glob(os.path.join(os.environ["PRADO"], "docs", "*.md"))):   # living spec appendix + design docs
    z.write(f, "docs/" + os.path.basename(f)); n += 1
z.close()
def sha(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 24), b""): h.update(b)
    return h.hexdigest()
LIC = [("osm.pbf", "OpenStreetMap contributors", "ODbL 1.0"), ("GCP_", "Australian Bureau of Statistics, Census 2021", "CC BY 4.0"),
       ("g-naf", "Geoscape G-NAF via data.gov.au", "Open G-NAF EULA (CC BY 4.0 based; no unsolicited mail-outs)"),
       ("mrwa", "Main Roads Western Australia", "CC BY 4.0"), ("MANIFEST", "Main Roads Western Australia", "CC BY 4.0")]
URLS = {"osm.pbf": lambda b: "https://download.geofabrik.de/australia-oceania/" + b,
        "GCP_": lambda b: "https://www.abs.gov.au/census/find-census-data/datapacks (2021 GCP, " + b + ")",
        "g-naf": lambda b: "https://data.gov.au/data/dataset/geocoded-national-address-file-g-naf (" + b + ")",
        "MANIFEST": lambda b: "(our list of the MRWA layers, URLs and sha256)"}
mrwa = {}   # MANIFEST.tsv: local_file -> (download_url, metadata_modified)
mf = os.path.join(os.environ["PRADO"], "opendata", "mrwa", "MANIFEST.tsv")
if os.path.exists(mf):
    for line in open(mf).read().splitlines()[1:]:
        c = line.split("\t")
        if len(c) >= 8: mrwa[c[4].split(" ")[0]] = (c[3], c[7][:10])
def meta(p):
    b = os.path.basename(p); who, lic = next(((w, l) for k, w, l in LIC if k in b), ("?", "?"))
    if b in mrwa: url, date = mrwa[b]
    else:
        url = next((f(b) for k, f in URLS.items() if k in b), "?")
        date = datetime.date.fromtimestamp(os.path.getmtime(p)).isoformat()   # file time on the build machine = download date
    return who, lic, url, date
# rejoin files we split for transfer (x.part_aa, x.part_ab ...) so the disc holds the file as downloaded
joined = []
for p in srcs:
    if p.endswith(".part_aa"):
        base = p[:-8]; q = os.path.join(out, os.path.basename(base))
        with open(q, "wb") as w:
            for part in sorted(glob.glob(base + ".part_*")): w.write(open(part, "rb").read())
        os.utime(q, (os.path.getmtime(p), os.path.getmtime(p)))
        joined.append(q)
    elif ".part_" not in os.path.basename(p): joined.append(p)
srcs = joined
refs = [p for p in os.environ.get("EXTRA_REFS", "").split() if os.path.exists(p)]
rows = [(os.path.basename(p), os.path.getsize(p), sha(p)) + meta(p) for p in srcs]
xrows = [(os.path.basename(p), os.path.getsize(p), sha(p)) + meta(p) for p in refs]
fit = int(os.environ.get("FIT_BYTES") or 0)
total_src = sum(r[1] for r in rows)
copy = fit == 0 or total_src <= fit          # FIT_BYTES unset/0 = no limit known: copy
kt = sha(os.path.join(out, "KIWITOOL.ZIP"))
head = subprocess.run(["git", "-C", os.path.join(os.environ["PRADO"], "kiwi-tools"), "log", "-1", "--all", "--format=%h %ci"],
                      capture_output=True, text=True).stdout.strip()
tbl = lambda rs: ["| File | Bytes | sha256 | Downloaded | URL | Source | Licence |", "|---|---:|---|---|---|---|---|"] + \
    [f"| {b} | {sz:,} | `{h}` | {d} | {u} | {w} | {l} |" for b, sz, h, w, l, u, d in rs]
R = [f"# KIWI map disc {ver}: sources and rebuild kit", "",
     "This folder is ignored by the car. It documents how the map on this disc was made from open data.", "",
     "Not an official Toyota or Denso product. The map files at the disc root (ALLDATA, REGION, INDEXDAT, IDX) were",
     "generated from the open data below by the scripts in KIWITOOL.ZIP. The other root files (LOADING.KWI firmware,",
     "voice, graphics, the Denso static records inside ALLDATA) belong to Denso/Toyota and are not covered by this kit.", ""]
if copy:
    R += ["## Open data on this disc (copied exactly as downloaded)", ""] + tbl(rows) + \
         ["", "## Open data referenced only (too large for the disc)", ""] + tbl(xrows)
else:
    R += ["## Open data used (referenced: together too large for the disc)", "",
          f"The source files total {(total_src + sum(r[1] for r in xrows))/1e9:.2f} GB, more than the {fit/1e9:.2f} GB left on this disc,",
          "so none are copied. Download each by its URL; the sha256 proves you have the exact file used.", ""] + tbl(rows + xrows)
R += ["", "Note: Geofabrik and data.gov.au replace old releases; if a URL no longer serves the file, any copy with the same",
      "sha256 is the same data.", "",
      "Attribution: © OpenStreetMap contributors (ODbL). Incorporates or developed using G-NAF © Geoscape Australia",
      "licensed by the Commonwealth of Australia under the Open G-NAF End User Licence Agreement. ABS data CC BY 4.0.",
      "Main Roads Western Australia data CC BY 4.0.", "",
      "## Scripts", "", f"`KIWITOOL.ZIP` ({n} files, sha256 `{kt}`): every kiwi-tools branch as `branch/...`, last commit {head}.",
      "Start with `pipelines/wa/README.md` and `iso-compare/BUILD_R26.md`. A rebuild needs your own factory Denso disc for",
      "the firmware, voice and graphics files; this kit never contains them.", "",
      "## Format notes", "", "KIWI physical storage format (format version KIWI01-06-00); spec appendix of quirks and limits:",
      "`docs/format/KIWI_QUIRKS.md` inside KIWITOOL.ZIP.", "",
      f"Generated {datetime.date.today().isoformat()}."]
open(os.path.join(out, "README.md"), "w").write("\n".join(R) + "\n")
with open(os.path.join(out, "puts.txt"), "w") as f:
    f.write(f"--put /ZSOURCE/README.md={os.path.abspath(out)}/README.md\n--put /ZSOURCE/KIWITOOL.ZIP={os.path.abspath(out)}/KIWITOOL.ZIP\n")
    if copy:
        for p in srcs: f.write(f"--put /ZSOURCE/{os.path.basename(p)}={os.path.abspath(p)}\n")
tot = (total_src if copy else 0) + os.path.getsize(os.path.join(out, "KIWITOOL.ZIP"))
mode = "copied" if copy else f"REFERENCED ONLY (sources {total_src/1e9:.2f} GB > room {fit/1e9:.2f} GB)"
print(f"ZSOURCE staged: {len(rows)} sources {mode}, {len(xrows)} extra refs, KIWITOOL.ZIP {n} files; {tot/1e9:.3f} GB on disc -> {out}/puts.txt")
EOF
rm -rf "$T" 2>/dev/null || true
