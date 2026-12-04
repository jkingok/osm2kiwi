import os, sys, pathlib  # noqa: E401  kiwi-tools path bootstrap: makes every src/<area>/ importable, sets KIWI_WORK
_REPO = next(p for p in pathlib.Path(__file__).resolve().parents if (p / "pyproject.toml").is_file())
sys.path[:0] = [str(d) for d in sorted((_REPO / "src").iterdir()) if d.is_dir() and str(d) not in sys.path]
os.environ.setdefault("KIWI_WORK", str(_REPO.parent))  # work folder: inputs and outputs live outside the repo
import os; W=os.environ['KIWI_WORK']  # work folder (factory ISO, build/, release/)
import json,re
H=json.load(open('hash.json')); SM=json.load(open('small.json')); IH=json.load(open('idxhdr.json')); SEG=json.load(open('seg.json'))
man=json.load(open(W+'/build/au/AU_R26_V04_disc5b.iso.manifest.json'))
def full(p): return p.replace('TOYOTA~1','TOYOTA_EGA').replace('TOYOTA~2','TOYOTA_VGA')
msrc={f['path']:f['src'] for f in man['files']}
rows=[]
for p,v in H.items():
    fp=full(p); src=msrc[fp]
    src_s='factory ISO (copied by iso_build.py)' if 'ref' in src else src['path'].replace(W+'/','')
    same=v['fac_sha']==v['our_sha']
    nz=re.match(r'/IDX/\w{5}00[89]\.IDX$',p)
    if same:
        cls='FACTORY'; act='keep (not shipped)'; emb='entire file (factory, unchanged)'
        if p=='/IDX/ARGSR001.IDX': why='Denso 44-genre POI menu; copied by build_idx.py (own-genre-menu option exists, not used)'
        elif p.startswith('/IDX/Z'): why='zone menu/list; parsed and rebuilt by zones.py, byte-identical to factory'
        else: why='head unit firmware, voice, pictographs, format/spec manifests; carried from factory ISO'
    elif p=='/ALLDATA.KWI':
        cls='MODIFIED'; act='assemble: our bytes + your factory head/frame/tail'; emb='head 0-6143 (patched), frame 6144-30879 (patched), PMI structure, Denso tail 549,973,152 B verbatim'
        why='see report section ALLDATA: factory head/frame/tail around our OSM parcels'
    elif p=='/INDEXDAT.KWI':
        cls='MODIFIED'; act='patch 5 bytes'; emb='all but bytes 13-17'
        why='index manifest rebuilt from factory template; only the INDEXDAT stamp differs (bytes 13-17)'
    elif p.startswith('/COVERAGE/'):
        cls='MODIFIED'; s=SM[p]['info']; po=int(re.search(r'pixoff (\d+)',s).group(1))
        n=int(re.search(r'pix_same \d+/(\d+)',s).group(1))
        act='patch pixel array (or keep factory)'; emb=f'header+palette 0-{po-1} and trailer kept from factory'
        why=f'gen_coverage: factory BMP, pixel rows from offset {po} redrawn ({re.search(r"wh (\S+)",s).group(1)}, {re.search(r"bpp (\d+)",s).group(1)} bpp); header+palette [0,{po}) and trailing bytes kept'
    elif nz:
        cls='MODIFIED'; act='regenerate from own definitions (or patch)'; emb=f'~{IH[p]["shared_bytes"]} of {v["our_size"]} B shared with factory (header/detail/definition frames)'
        why='NZ zone: dctr.empty_frame_file(factory file) keeps factory header/detail/definition frames, data emptied'
    elif p=='/REGION.KWI':
        cls='OURS'; act='ship'; emb='none found (0 of 17,960 blocks match; osm_region.py reads only the PBF)'; why='route-planning data built from OSM (osm_region.py)'
    elif p=='/VERSION.TXT':
        cls='OURS'; act='ship'; emb='none (text from build profile; same COMMENT=ver.X; format as factory)'; why='version string COMMENT=ver.R26_V04;'
    else:
        cls='OURS'; act='ship'
        emb='DCTR 2.30 format descriptors (DCTF definition frames, frame IDs) written by our code to match factory format; no copied data blocks (0 blocks match)'
        why='search index built from G-NAF/OSM/ABS by kiwi-tools'
    if cls=='FACTORY': dist='NON-DISTRIBUTABLE (user supplies from own factory disc)'
    elif p=='/ALLDATA.KWI': dist='PARTIAL: our PMIs+parcels (30,880-591,078,047) and patch values distributable; factory head/frame/Denso tail not; parcel slot layout + rec 21 PENDING JOSHUA'
    elif p=='/INDEXDAT.KWI': dist='PATCH ONLY: 5-byte stamp (13-17) distributable; file itself not'
    elif p.startswith('/COVERAGE/'): dist='DISTRIBUTABLE (the owner 2026-12-02: nothing of concern in the BMPs)'
    elif nz: dist='NOT ON DISC from Disc 6 (the owner 2026-12-02: Australia-only trim, see AU_ONLY_TRIM_PLAN.md); Disc 5b copy is factory-derived, do not ship'
    else: dist='DISTRIBUTABLE'
    rows.append(dict(distributable=dist,path=fp,class_=cls,our_size=v['our_size'],factory_size=v['fac_size'],our_sha256=v['our_sha'],factory_sha256=v['fac_sha'],
        our_lba=v['our_lba'],factory_lba=v['fac_lba'],build_source=src_s,overlay_action=act,factory_derived_bytes=emb,notes=why))
cols=['path','class_','distributable','our_size','factory_size','our_sha256','factory_sha256','our_lba','factory_lba','build_source','overlay_action','factory_derived_bytes','notes']
with open(W+'/release/DISC_FILE_CLASSIFICATION.tsv','w') as f:
    f.write('\t'.join(c.rstrip('_') for c in cols)+'\n')
    for r in rows: f.write('\t'.join(str(r[c]) for c in cols)+'\n')
import collections
c=collections.Counter(r['class_'] for r in rows); print(c)
for k in ('OURS','MODIFIED','FACTORY'):
    print(k, sum(r['our_size'] for r in rows if r['class_']==k))
with open(W+'/release/DISC_FILE_CLASSIFICATION_alldata_frame_ranges.tsv','w') as f:
    f.write('start\tend_excl\tlength\tframe_region\n')
    for s,e,l,k in SEG['frame_rows']: f.write(f'{s}\t{e}\t{l}\t{k}\n')
json.dump(SEG['segs'],open('segs_out.json','w'),indent=1)
print(json.dumps(SEG['segs'],indent=1))
