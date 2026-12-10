#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.13"
# dependencies = []
# ///
"""fetch_inputs.py WORK --inputs INPUTS.sha256 [--mrwa] [--mirror URL] [--latest NEW_INPUTS.sha256]

Download the build's public inputs into the work folder: everything except your factory disc image.

Default: the exact originals named in INPUTS.sha256 (and, with --mrwa, the Main Roads WA layers) are preferred: a file
already in the work folder is used; a missing one is downloaded from --mirror or the source's recorded URL. Sources
replace old releases (Geofabrik keeps dated extracts for a limited time, G-NAF reissues files, Main Roads WA layers are
live), so when an original cannot be had the step WARNS, downloads the source's latest version instead and continues.
It writes OUT/fetched.env (file names for the build), OUT/inputs.used.sha256 and OUT/mrwa.used.sha256 (what was used).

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

def latest_url(f):
    """Where the current release of input f comes from: (url, keep the downloaded name)."""
    b = os.path.basename(f)
    if b.endswith('.osm.pbf'): return GEOFABRIK_LATEST, True
    if b.startswith('g-naf_'):
        res = json.load(urllib.request.urlopen(GNAF_API, timeout=60))['result']['resources']
        gn = sorted((r for r in res if 'GDA2020' in (r.get('name') or '') and r['url'].endswith('.zip')),
                    key=lambda r: r.get('created') or '')[-1]
        return gn['url'], True
    if b.startswith('2021_GCP_'): return 'https://www.abs.gov.au/census/find-census-data/datapacks/download/' + b, False
    return None, False

def pinned(a):
    """Prefer the exact originals; when one is missing and cannot be downloaded as recorded, warn and use the source's
    latest version instead. Writes WORK_OUT/fetched.env (file names) and the checksums actually used."""
    meta = {r['file']: r for r in csv.DictReader(open(os.path.join(SRC, 'sources.tsv')), delimiter='\t')}
    mr_urls = dict(mrwa_layers())
    want = []
    for line in open(a.inputs):
        h, f = line.rstrip('\n').split('  ', 1)
        want.append((f, h, None if f.endswith('.iso') else (meta.get(f, {}).get('download') or meta.get(f, {}).get('url')), 'main'))
    if a.mrwa:
        parts = set()
        for line in open(a.mrwa_sha):
            h, f = line.rstrip('\n').split('  ', 1)
            if '.part_' in f: parts.add(f.split('.part_')[0]); want.append((os.path.join('opendata', 'mrwa', f), h, None, 'mrwa')); continue
            want.append((os.path.join('opendata', 'mrwa', f), h, mr_urls.get(f), 'mrwa'))
    used = {'main': [], 'mrwa': []}; env = {}; warned = []; done_parts = set()
    for f, h, url, kind in want:
        p = os.path.join(a.work, f)
        if os.path.exists(p):
            if sha(p) == h: print('original', f); used[kind].append((h, f)); continue
            warned.append('%s: the local file is not the recorded original; using it as it is' % f)
            used[kind].append((sha(p), f)); continue
        if f.endswith('.iso'): sys.exit('your factory disc image is missing: %s' % f)
        if '.part_' in f:                                    # a layer kept in pieces: fetch the whole layer once
            base = f.split('.part_')[0]
            if base in done_parts: continue
            done_parts.add(base); f, p, url = base, os.path.join(a.work, base), mr_urls.get(os.path.basename(base))
        os.makedirs(os.path.dirname(p) or '.', exist_ok=True)
        got = False
        for u in ([a.mirror.rstrip('/') + '/' + os.path.basename(f)] if a.mirror else []) + ([url] if url else []):
            print('download', f, '<-', u)
            if not curl(u, p + '.dl'): continue
            if f.endswith('.geojson.gz') and u == url: gz_deterministic(p + '.dl', p)
            else: os.replace(p + '.dl', p)
            if sha(p) == h: got = True; print('original', f); used[kind].append((h, f)); break
            if kind == 'mrwa':                                 # live layers: the current one is the latest version
                got = True; warned.append('%s: the source now serves a newer version; using it' % f)
                used[kind].append((sha(p), f)); break
            os.remove(p)
        if got: continue
        lu, rename = latest_url(f)
        if not lu: sys.exit('%s: missing and no source to download it from' % f)
        q = os.path.join(os.path.dirname(p), 'latest.download')
        print('download', f, '(latest) <-', lu)
        final = curl(lu, q)
        if not final: sys.exit('%s: the latest version could not be downloaded either' % f)
        name = os.path.basename(final.split('?')[0]) if rename else os.path.basename(f)
        if 'latest' in name: name = os.path.basename(f)
        newp = os.path.join(os.path.dirname(p), name); os.replace(q, newp)
        newf = os.path.relpath(newp, a.work)
        warned.append('%s: not available as recorded; using the latest version %s instead' % (f, newf))
        used[kind].append((sha(newp), newf))
        if newf.endswith('.osm.pbf'): env['PBF_FILE'] = newf
        if os.path.basename(newf).startswith('g-naf_'): env['GNAF_FILE'] = newf
    os.makedirs(a.out, exist_ok=True)
    with open(os.path.join(a.out, 'inputs.used.sha256'), 'w') as o: o.writelines('%s  %s\n' % x for x in used['main'])
    with open(os.path.join(a.out, 'mrwa.used.sha256'), 'w') as o:
        o.writelines('%s  %s\n' % (h, os.path.relpath(f, os.path.join('opendata', 'mrwa'))) for h, f in used['mrwa'])
    with open(os.path.join(a.out, 'fetched.env'), 'w') as o:
        for k, v in env.items(): o.write("%s='%s'\n" % (k, v))
        o.write("INPUTS_USED='%s'\nMRWA_USED='%s'\nFETCH_ORIGINAL=%d\n" % (os.path.join(a.out, 'inputs.used.sha256'),
                os.path.join(a.out, 'mrwa.used.sha256'), 0 if warned else 1))
    if warned:
        print('\nWARNING: this build will not reproduce the published disc exactly:', *warned, sep='\n  ', file=sys.stderr)
        print('The build continues with these files; its checksums will differ from the recorded ones.', file=sys.stderr)
    else:
        print('all inputs are the recorded originals')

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
    ap.add_argument('--mrwa-sha', default=os.path.join(REPO, 'pipelines', 'wa', 'mrwa.sha256'))
    ap.add_argument('--out', help='folder for fetched.env and the checksums used (default: WORK)')
    a = ap.parse_args(); a.out = a.out or a.work
    latest(a) if a.latest else pinned(a)
