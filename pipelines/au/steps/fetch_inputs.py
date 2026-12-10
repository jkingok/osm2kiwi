#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.13"
# dependencies = []
# ///
"""fetch_inputs.py WORK --inputs INPUTS.sha256 [--mrwa] [--mirror URL] [--latest NEW_INPUTS.sha256]

Download the build's public inputs into the work folder: everything except your factory disc image.

Pinned (default): every file named in INPUTS.sha256 (and, with --mrwa, the Main Roads WA layers in
pipelines/wa/mrwa.sha256) is checked; a file already in the work folder is kept if its sha256 matches; a missing one is
downloaded, from --mirror (a folder URL holding exact copies, tried first) or from the source's own URL in
pipelines/au/sources/, and must match its recorded sha256. Sources replace old releases (Geofabrik keeps dated extracts for
a limited time, G-NAF reissues files, Main Roads WA layers are live), so a pinned file can stop being downloadable: the
step then names it and stops. Keep your own copies, or a mirror, to rebuild a published disc later.

--latest NEW: instead download the current release of every source (OpenStreetMap Australia from Geofabrik, the newest
G-NAF GDA2020 release from data.gov.au, ABS 2021, Main Roads WA layers) and write their sha256 to NEW, ready for a new
profile (see docs/guide/make-a-new-map.md). Uses curl. Prints the file names to put in the profile."""
import argparse, csv, gzip, hashlib, json, os, shutil, subprocess, sys, urllib.request

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
SRC = os.path.join(REPO, 'pipelines', 'au', 'sources')
GEOFABRIK_LATEST = 'https://download.geofabrik.de/australia-oceania/australia-latest.osm.pbf'
GNAF_API = 'https://data.gov.au/data/api/3/action/package_show?id=geocoded-national-address-file-g-naf'

def sha(p):
    h = hashlib.sha256()
    with open(p, 'rb') as f:
        for b in iter(lambda: f.read(1 << 24), b''): h.update(b)
    return h.hexdigest()

def curl(url, out):
    """Download url to out (resumable, follows redirects); returns the final URL or None on failure."""
    tmp = out + '.part'
    r = subprocess.run(['curl', '-fL', '--retry', '4', '-C', '-', '-o', tmp, '-w', '%{url_effective}', url],
                       capture_output=True, text=True)
    if r.returncode != 0:
        if os.path.exists(tmp) and os.path.getsize(tmp) == 0: os.remove(tmp)
        print('  download failed (%s): %s' % (r.returncode, url), file=sys.stderr); return None
    os.replace(tmp, out); return r.stdout.strip()

def gz_deterministic(raw, out):
    with open(raw, 'rb') as f, open(out, 'wb') as o, gzip.GzipFile(fileobj=o, mode='wb', compresslevel=9, mtime=0, filename='') as g:
        shutil.copyfileobj(f, g)
    os.remove(raw)

def mrwa_layers():
    rows = []
    for r in csv.DictReader(open(os.path.join(SRC, 'mrwa_manifest.tsv')), delimiter='\t'):
        rows.append((r['local_file'].split(' ')[0], r['download_url']))
    return rows

def pinned(a):
    meta = {r['file']: r for r in csv.DictReader(open(os.path.join(SRC, 'sources.tsv')), delimiter='\t')}
    want = []
    for line in open(a.inputs):
        h, f = line.rstrip('\n').split('  ', 1)
        if f.endswith('.iso'): continue                     # your factory disc: never downloaded
        want.append((f, h, meta.get(f, {}).get('download') or meta.get(f, {}).get('url')))
    if a.mrwa:
        urls = dict(mrwa_layers())
        for line in open(os.path.join(REPO, 'pipelines', 'wa', 'mrwa.sha256')):
            h, f = line.rstrip('\n').split('  ', 1)
            want.append((os.path.join('opendata', 'mrwa', f), h, urls.get(f)))
    missing = []
    for f, h, url in want:
        p = os.path.join(a.work, f)
        if os.path.exists(p):
            if sha(p) == h: print('ok      ', f); continue
            sys.exit('%s is in the work folder but its sha256 differs from %s: move it aside' % (f, a.inputs))
        os.makedirs(os.path.dirname(p) or '.', exist_ok=True)
        got = False
        for u in ([a.mirror.rstrip('/') + '/' + os.path.basename(f)] if a.mirror else []) + ([url] if url else []):
            print('download', f, '<-', u)
            if not curl(u, p + '.dl'): continue
            if f.endswith('.geojson.gz') and u == url: gz_deterministic(p + '.dl', p + '.dl2'); os.replace(p + '.dl2', p)
            else: os.replace(p + '.dl', p)
            if sha(p) == h: got = True; print('ok      ', f); break
            print('  sha256 differs: the source now serves a different file', file=sys.stderr); os.remove(p)
        if not got: missing.append(f)
    if missing:
        print('\nNot available as recorded (the sources have moved on):', *missing, sep='\n  ', file=sys.stderr)
        sys.exit('Copy these files into the work folder from a saved copy or a mirror (--mirror), or make a new map with --latest.')
    print('all inputs present and verified')

def latest(a):
    w = a.work; lines = []
    final = curl(GEOFABRIK_LATEST, os.path.join(w, 'australia-latest.osm.pbf'))
    if not final: sys.exit('Geofabrik download failed')
    pbf = os.path.basename(final) if final.endswith('.osm.pbf') and 'latest' not in final else 'australia-latest.osm.pbf'
    os.replace(os.path.join(w, 'australia-latest.osm.pbf'), os.path.join(w, pbf)); lines.append(pbf)
    res = json.load(urllib.request.urlopen(GNAF_API, timeout=60))['result']['resources']
    gn = sorted((r for r in res if 'GDA2020' in (r.get('name') or '') and r['url'].endswith('.zip')),
                key=lambda r: r.get('created') or '')[-1]
    gname = os.path.basename(gn['url'])
    if not os.path.exists(os.path.join(w, gname)) and not curl(gn['url'], os.path.join(w, gname)): sys.exit('G-NAF download failed')
    lines.append(gname)
    for z in ('2021_GCP_SAL_for_AUS_short-header.zip', '2021_GCP_LGA_for_AUS_short-header.zip'):
        p = os.path.join(w, 'opendata', 'abs', z); os.makedirs(os.path.dirname(p), exist_ok=True)
        if not os.path.exists(p) and not curl('https://www.abs.gov.au/census/find-census-data/datapacks/download/' + z, p):
            sys.exit('ABS download failed')
        lines.append(os.path.join('opendata', 'abs', z))
    mr = []
    if a.mrwa:
        d = os.path.join(w, 'opendata', 'mrwa'); os.makedirs(d, exist_ok=True)
        for f, url in mrwa_layers():
            p = os.path.join(d, f)
            if not curl(url, p + '.dl'): sys.exit('Main Roads WA download failed: ' + f)
            gz_deterministic(p + '.dl', p); mr.append(f)
    with open(a.latest, 'w') as o:
        o.write('%s  %s\n' % (sha(os.path.join(w, '464210-2900 Aus 24 NZ 13.iso')), '464210-2900 Aus 24 NZ 13.iso')
                if os.path.exists(os.path.join(w, '464210-2900 Aus 24 NZ 13.iso')) else '')
        for f in lines: o.write('%s  %s\n' % (sha(os.path.join(w, f)), f))
    if mr:
        with open(os.path.splitext(a.latest)[0] + '.mrwa.sha256', 'w') as o:
            for f in mr: o.write('%s  %s\n' % (sha(os.path.join(w, 'opendata', 'mrwa', f)), f))
    print('\nwrote', a.latest, '\nprofile: PBF_FILE=%s  GNAF_FILE=%s' % (pbf, gname))

if __name__ == '__main__':
    ap = argparse.ArgumentParser(); ap.add_argument('work'); ap.add_argument('--inputs', required=True)
    ap.add_argument('--mrwa', action='store_true'); ap.add_argument('--mirror'); ap.add_argument('--latest')
    a = ap.parse_args()
    latest(a) if a.latest else pinned(a)
