#!/usr/bin/env python3
"""Rasterise the Lakelands road network into every COVERAGE bitmap at its exact
dimensions, watermarked with its relative path. Burned, the car displays one pair
-> the watermark reveals which path loaded -> confirms the SB_TUR/VGA firmware theory."""
import os, sys, pathlib  # noqa: E401  kiwi-tools path bootstrap: makes every src/<area>/ importable, sets KIWI_WORK
_REPO = next(p for p in pathlib.Path(__file__).resolve().parents if (p / "pyproject.toml").is_file())
sys.path[:0] = [str(d) for d in sorted((_REPO / "src").iterdir()) if d.is_dir() and str(d) not in sys.path]
os.environ.setdefault("KIWI_WORK", str(_REPO.parent))  # work folder: inputs and outputs live outside the repo
import os, glob, struct, xml.etree.ElementTree as ET
from PIL import Image, ImageDraw, ImageFont

OSM="lakelands.osm"; SRC_ROOT="COVERAGE"; OUT_ROOT="lakelands/COVERAGE"
FONT="/usr/share/fonts/truetype/lato/Lato-Medium.ttf"

# --- 1. load highway polylines (lat,lon) ---
nodes={}; ways=[]
cur=None; is_hw=False
for ev,el in ET.iterparse(OSM, events=("start","end")):
    if ev=="start" and el.tag=="node": nodes[el.get("id")]=(float(el.get("lat")),float(el.get("lon")))
    elif ev=="start" and el.tag=="way": cur=[]; is_hw=False
    elif ev=="end" and el.tag=="nd": 
        if cur is not None: cur.append(el.get("ref"))
    elif ev=="end" and el.tag=="tag":
        if el.get("k")=="highway": is_hw=True
    elif ev=="end" and el.tag=="way":
        if is_hw and cur and len(cur)>=2: ways.append(cur)
        cur=None; el.clear()
pts=[nodes[n] for w in ways for n in w if n in nodes]
minlat=min(p[0] for p in pts); maxlat=max(p[0] for p in pts)
minlon=min(p[1] for p in pts); maxlon=max(p[1] for p in pts)
print(f"{len(ways)} highways, bbox lat[{minlat:.3f},{maxlat:.3f}] lon[{minlon:.3f},{maxlon:.3f}]")

def render(w,h,label):
    img=Image.new("RGB",(w,h),(245,245,240))
    dr=ImageDraw.Draw(img)
    m=int(min(w,h)*0.04)
    def proj(lat,lon):
        x=m+(lon-minlon)/(maxlon-minlon)*(w-2*m)
        y=m+(maxlat-lat)/(maxlat-minlat)*(h-2*m)   # flip: north up
        return (x,y)
    for way in ways:
        line=[proj(*nodes[n]) for n in way if n in nodes]
        if len(line)>=2: dr.line(line,fill=(70,90,120),width=1)
    # watermark banner with relative path
    bh=max(26,int(h*0.16))
    dr.rectangle([0,h-bh,w,h],fill=(0,0,0))
    fs=max(12,int(bh*0.42))
    try: font=ImageFont.truetype(FONT,fs); font2=ImageFont.truetype(FONT,max(10,int(fs*0.7)))
    except: font=font2=ImageFont.load_default()
    dr.text((6,h-bh+4),label,fill=(255,230,0),font=font)
    dr.text((6,h-bh+6+fs),f"{w}x{h}  Lakelands test  ver.R24_V13",fill=(180,220,255),font=font2)
    # corner crosshair to make day/night & page obvious
    dr.rectangle([0,0,w-1,h-1],outline=(200,40,40),width=2)
    return img.convert("P",palette=Image.ADAPTIVE,colors=256)

bmps=sorted(glob.glob(f"{SRC_ROOT}/**/*.BMP",recursive=True)+glob.glob(f"{SRC_ROOT}/*.BMP"))
seen=set(); done=0
for src in bmps:
    if src in seen: continue
    seen.add(src)
    rel=os.path.relpath(src,SRC_ROOT)
    try: ow,oh=Image.open(src).size
    except Exception as e: print("skip",src,e); continue
    label=rel.replace(os.sep,"/").replace(".BMP","")
    out=os.path.join(OUT_ROOT,rel); os.makedirs(os.path.dirname(out),exist_ok=True)
    render(ow,oh,label).save(out,format="BMP")
    done+=1
print(f"generated {done} watermarked BMPs under {OUT_ROOT}/")
