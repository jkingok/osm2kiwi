#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.13"
# dependencies = []
# ///
"""zsource.py OUTDIR --version R26_Vxx --profile PROFILE.env --inputs INPUTS.sha256 [--mrwa] [--fit BYTES] [--copy] [--command-env "MAP_VERSION=R26_V05 "]

Stage the /ZSOURCE folder of a self-describing disc (docs/design/SELF_DESCRIBING_DISC.md): the car ignores it; it
tells a reader how this map was made and lets them rebuild it.
  * README.md     every open-data source by file name, size, sha256, download date, URL, owner and licence
                  (pipelines/au/sources/sources.tsv, Main Roads WA layers from sources/mrwa_manifest.tsv), the
                  repository commit, the profile and the one command that rebuilds the disc.
  * KIWITOOL.ZIP  this repository at the build's commit (`git archive HEAD`, so the same commit gives the same
                  bytes), plus the profile used. Factory-derived local files are never in it.
  * puts.txt      --put lines for iso_build.py.
Sources are referenced by URL and sha256 only, because together they are larger than the room left on a DVD-R;
with --copy (and --fit large enough) they are copied as downloaded. Deterministic: no clock, sizes and hashes only."""
import argparse, csv, hashlib, os, subprocess, sys

def sha(p):
    h = hashlib.sha256()
    with open(p, 'rb') as f:
        for b in iter(lambda: f.read(1 << 24), b''): h.update(b)
    return h.hexdigest()

def main():
    ap = argparse.ArgumentParser(); ap.add_argument('out'); ap.add_argument('--version', required=True)
    ap.add_argument('--profile', required=True); ap.add_argument('--inputs', required=True)
    ap.add_argument('--mrwa', action='store_true'); ap.add_argument('--fit', type=int, default=0)
    ap.add_argument('--copy', action='store_true'); ap.add_argument('--mrwa-used')
    ap.add_argument('--command-env', default='', help='environment settings the rebuild command needs, e.g. "MAP_VERSION=R26_V05 "')
    a = ap.parse_args()
    repo = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
    work = os.environ.get('KIWI_WORK') or os.path.dirname(repo)
    srcdir = os.path.join(repo, 'pipelines', 'au', 'sources')
    os.makedirs(a.out, exist_ok=True)
    meta = {r['file']: r for r in csv.DictReader(open(os.path.join(srcdir, 'sources.tsv')), delimiter='\t')}
    want = {}                                            # file -> sha256 from the profile's input list
    for line in open(a.inputs):
        h, f = line.rstrip('\n').split('  ', 1); want[f] = h
    rows = []
    for f, h in want.items():
        if f.endswith('.iso'): continue                  # the factory disc image is yours: never listed
        m = meta.get(f) or next((dict(r, downloaded='latest release at build time') for k, r in meta.items()
                                 if (k.endswith('.osm.pbf') and f.endswith('.osm.pbf')) or
                                 (os.path.basename(k).startswith('g-naf_') and os.path.basename(f).startswith('g-naf_'))), None)
        if m is None: continue
        p = os.path.join(work, f)
        rows.append((os.path.basename(f), os.path.getsize(p), h, m['downloaded'], m['url'], m['source'], m['licence'], p))
    if a.mrwa:
        used = {}
        if a.mrwa_used and os.path.exists(a.mrwa_used):      # what the fetch stage actually used
            for line in open(a.mrwa_used):
                h, f = line.rstrip('\n').split('  ', 1); used[f.split('.part_')[0]] = h
        for r in csv.DictReader(open(os.path.join(srcdir, 'mrwa_manifest.tsv')), delimiter='\t'):
            f = r['local_file'].split(' ')[0]; p = os.path.join(work, 'opendata', 'mrwa', f)
            h, size, date = r['sha256'], int(r['bytes']), r['metadata_modified'][:10]
            if f in used and used[f] != h and os.path.exists(p):  # a newer download than the recorded one
                h, size, date = used[f], os.path.getsize(p), 'latest at build time'
            rows.append((f, size, h, date, r['download_url'], 'Main Roads Western Australia, ' + r['title'], 'CC BY 4.0', p))
    total = sum(r[1] for r in rows)
    copy = a.copy and (a.fit == 0 or total <= a.fit)
    # scripts: the repository at HEAD, plus the profile (inside the repo already) - deterministic bytes per commit
    kit = os.path.join(a.out, 'KIWITOOL.ZIP')
    subprocess.run(['git', '-C', repo, 'archive', '--format=zip', '--prefix=kiwi-tools/', '-o', kit, 'HEAD'], check=True)
    commit = subprocess.run(['git', '-C', repo, 'log', '-1', '--format=%H %cs'], capture_output=True, text=True).stdout.split()
    dirty = subprocess.run(['git', '-C', repo, 'status', '--porcelain', '--untracked-files=no'], capture_output=True, text=True).stdout.strip()
    prof = os.path.relpath(os.path.abspath(a.profile), repo)
    tbl = ['| File | Bytes | sha256 | Downloaded | URL | Source | Licence |', '|---|---:|---|---|---|---|---|']
    tbl += ['| %s | %s | `%s` | %s | %s | %s | %s |' % (r[0], format(r[1], ','), r[2], r[3], r[4], r[5], r[6]) for r in rows]
    R = ['# KIWI map disc %s: sources and rebuild kit' % a.version, '',
         'The car ignores this folder. It documents how the map on this disc was made from open data, and how to make',
         'it again.', '',
         'Not an official Toyota or Denso product. The map files at the disc root (ALLDATA.KWI, REGION.KWI, INDEXDAT.KWI,',
         'IDX/) were generated from the open data below by the scripts in KIWITOOL.ZIP. The other root files (LOADING.KWI',
         'firmware, voice, graphics, and the Denso support records inside ALLDATA.KWI) come from the factory disc and are',
         'not covered by this kit.', '',
         '## Open data used', '',
         ('Copied onto this disc exactly as downloaded.' if copy else
          'Referenced only: together %.2f GB, too large for the disc. Download each from its URL; the sha256 proves you '
          'have the exact file used. Sites replace old releases, but any copy with the same sha256 is the same data.' % (total / 1e9)),
         ''] + tbl + ['',
         '## Rebuild', '',
         'KIWITOOL.ZIP holds the kiwi-tools repository at commit `%s` (%s)%s.' % (commit[0], commit[1], ' with local changes' if dirty else ''),
         'Unzip it into a work folder next to the files above and your own factory disc image `464210-2900 Aus 24 NZ 13.iso`,',
         'then follow `kiwi-tools/docs/guide/rebuild-a-map.md`. The disc was built with:', '',
         '    %skiwi-tools/pipelines/au/build_all.sh %s' % (a.command_env, prof), '',
         '## Credits', '',
         '© OpenStreetMap contributors (ODbL 1.0); this map is a database under the ODbL. Incorporates or developed using',
         'G-NAF © Geoscape Australia licensed by the Commonwealth of Australia under the Open G-NAF End User Licence',
         'Agreement. ABS Census 2021 data © Commonwealth of Australia (CC BY 4.0).' +
         (' Contains Main Roads Western Australia data (CC BY 4.0).' if a.mrwa else ''), '',
         'KIWI physical storage format: KIWI-W Consortium, https://kiwi-w.org/documents_eng.html (not included).']
    open(os.path.join(a.out, 'README.md'), 'w').write('\n'.join(R) + '\n')
    with open(os.path.join(a.out, 'puts.txt'), 'w') as f:
        f.write('--put\n/ZSOURCE/README.md=%s\n--put\n/ZSOURCE/KIWITOOL.ZIP=%s\n' % (os.path.abspath(os.path.join(a.out, 'README.md')), os.path.abspath(kit)))
        if copy:
            for r in rows: f.write('--put\n/ZSOURCE/%s=%s\n' % (r[0], r[7]))
    print('ZSOURCE: %d sources %s (%.2f GB), KIWITOOL.ZIP %d bytes, commit %s%s' % (
        len(rows), 'copied' if copy else 'referenced', total / 1e9, os.path.getsize(kit), commit[0][:10], ' (dirty)' if dirty else ''))

if __name__ == '__main__':
    main()
