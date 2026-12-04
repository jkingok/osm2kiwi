#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.13"
# dependencies = ["numpy==2.5.3", "protobuf==7.36.2"]
# ///
"""Extract named POIs from OpenStreetMap for KIWI POI search (all of WA).

Input: the Geofabrik WA extract western-australia-261124.osm.pbf (default),
read with the bundled pure-Python/protobuf reader osm_pbf.py (pyosmium is not
installable on the build VM), or any OSM XML file such as lakelands.osm
(xml.etree.iterparse). Writes <out>/pois.csv plus <out>/osm_poi_extract.log.
in_mandurah_bbox=1 marks the Mandurah test area (--bbox).

* nodes   -> their own coordinate
* ways    -> centroid of the way's node coordinates (vertex mean; closed ways
             drop the duplicated closing node)
* relations (multipolygon/site/...) -> mean of member-way vertices

Only features whose tags hit CATEGORY_TABLE are kept, and only if named.
The exception is ALLOW_UNNAMED: an unnamed fuel station, car park or toilet
gets a generated name (brand/operator if tagged, otherwise e.g. "FUEL"), with
name_generated=1.

Data: (c) OpenStreetMap contributors, ODbL 1.0.
"""
import os, sys, pathlib  # noqa: E401  kiwi-tools path bootstrap: makes every src/<area>/ importable, sets KIWI_WORK
_REPO = next(p for p in pathlib.Path(__file__).resolve().parents if (p / "pyproject.toml").is_file())
sys.path[:0] = [str(d) for d in sorted((_REPO / "src").iterdir()) if d.is_dir() and str(d) not in sys.path]
os.environ.setdefault("KIWI_WORK", str(_REPO.parent))  # work folder: inputs and outputs live outside the repo
import argparse
import collections
import csv
import os
import sys
import time
import xml.etree.ElementTree as ET

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from kiwi_text import latin1_upper  # noqa: E402
from detnum import parse_e7, fmt_e7, rdiv  # noqa: E402

PRADO = os.environ['KIWI_WORK']   # work folder: $KIWI_WORK, default the folder holding the repo
DEF_OSM = os.path.join(PRADO, "western-australia-261124.osm.pbf")
DEF_OUT = os.path.join(PRADO, "idx_build", "opendata")
DEF_BBOX = "115.68,-32.56,115.82,-32.40"

# ---------------------------------------------------------------------------
# Category table: (key, value) -> coarse category.  value "*" = any value of
# that key not listed explicitly.  Keys are tried in PRIMARY_KEYS order; the
# first (key,value) or (key,"*") hit wins.  A coarse category of None means
# "deliberately ignored" (e.g. benches, waste baskets).
# ---------------------------------------------------------------------------
CATEGORY_TABLE = {
    # --- fuel / car -------------------------------------------------------
    ("amenity", "fuel"): "fuel",
    ("amenity", "charging_station"): "ev charging",
    ("amenity", "parking"): "parking",
    ("amenity", "parking_space"): None,
    ("amenity", "parking_entrance"): None,
    ("amenity", "car_wash"): "car service",
    ("amenity", "car_rental"): "car service",
    ("amenity", "vehicle_inspection"): "car service",
    ("shop", "car"): "car service",
    ("shop", "car_repair"): "car service",
    ("shop", "car_parts"): "car service",
    ("shop", "tyres"): "car service",
    ("shop", "motorcycle"): "car service",
    ("shop", "caravan"): "car service",
    ("craft", "car_repair"): "car service",
    # --- food -------------------------------------------------------------
    ("amenity", "restaurant"): "food",
    ("amenity", "fast_food"): "food",
    ("amenity", "cafe"): "food",
    ("amenity", "food_court"): "food",
    ("amenity", "ice_cream"): "food",
    ("amenity", "pub"): "food",
    ("amenity", "bar"): "food",
    ("amenity", "biergarten"): "food",
    ("shop", "bakery"): "food",
    # --- health -----------------------------------------------------------
    ("amenity", "hospital"): "hospital",
    ("healthcare", "hospital"): "hospital",
    ("amenity", "clinic"): "medical",
    ("amenity", "doctors"): "medical",
    ("amenity", "dentist"): "medical",
    ("amenity", "pharmacy"): "pharmacy",
    ("shop", "chemist"): "pharmacy",
    ("amenity", "veterinary"): "veterinary",
    ("healthcare", "*"): "medical",
    # --- emergency / government ------------------------------------------
    ("amenity", "police"): "police",
    ("amenity", "fire_station"): "fire station",
    ("emergency", "ambulance_station"): "ambulance",
    ("emergency", "ses_station"): "emergency",
    ("amenity", "townhall"): "government",
    ("amenity", "courthouse"): "government",
    ("amenity", "post_office"): "post office",
    ("amenity", "library"): "library",
    ("amenity", "community_centre"): "community",
    ("amenity", "social_facility"): "community",
    ("office", "government"): "government",
    # --- education --------------------------------------------------------
    ("amenity", "school"): "school",
    ("amenity", "college"): "school",
    ("amenity", "university"): "school",
    ("amenity", "kindergarten"): "childcare",
    ("amenity", "childcare"): "childcare",
    # --- money ------------------------------------------------------------
    ("amenity", "atm"): "ATM/bank",
    ("amenity", "bank"): "ATM/bank",
    ("amenity", "bureau_de_change"): "ATM/bank",
    # --- shopping ---------------------------------------------------------
    ("shop", "supermarket"): "supermarket",
    ("shop", "convenience"): "shopping",
    ("shop", "mall"): "shopping centre",
    ("shop", "department_store"): "shopping centre",
    ("amenity", "marketplace"): "shopping",
    ("shop", "alcohol"): "shopping",
    ("shop", "vacant"): None,
    ("shop", "*"): "shopping",
    # --- accommodation ----------------------------------------------------
    ("tourism", "hotel"): "accommodation",
    ("tourism", "motel"): "accommodation",
    ("tourism", "guest_house"): "accommodation",
    ("tourism", "hostel"): "accommodation",
    ("tourism", "apartment"): "accommodation",
    ("tourism", "chalet"): "accommodation",
    ("tourism", "camp_site"): "caravan/camping",
    ("tourism", "caravan_site"): "caravan/camping",
    # --- attractions / leisure -------------------------------------------
    ("tourism", "attraction"): "attraction",
    ("tourism", "museum"): "attraction",
    ("tourism", "gallery"): "attraction",
    ("tourism", "zoo"): "attraction",
    ("tourism", "theme_park"): "attraction",
    ("tourism", "viewpoint"): "attraction",
    ("tourism", "artwork"): "attraction",
    ("tourism", "information"): "tourist info",
    ("tourism", "picnic_site"): "park",
    ("historic", "*"): "attraction",
    ("amenity", "theatre"): "entertainment",
    ("amenity", "cinema"): "entertainment",
    ("amenity", "arts_centre"): "entertainment",
    ("amenity", "nightclub"): "entertainment",
    ("amenity", "casino"): "entertainment",
    ("leisure", "park"): "park",
    ("leisure", "nature_reserve"): "park",
    ("leisure", "garden"): "park",
    ("leisure", "playground"): "park",
    ("leisure", "dog_park"): "park",
    ("leisure", "golf_course"): "sport",
    ("leisure", "sports_centre"): "sport",
    ("leisure", "stadium"): "sport",
    ("leisure", "pitch"): "sport",
    ("leisure", "track"): "sport",
    ("leisure", "fitness_centre"): "sport",
    ("leisure", "swimming_pool"): "sport",
    ("leisure", "water_park"): "attraction",
    ("leisure", "marina"): "marina/boat ramp",
    ("leisure", "slipway"): "marina/boat ramp",
    ("leisure", "picnic_table"): None,
    ("leisure", "*"): "leisure",
    ("club", "*"): "community",
    # --- worship ----------------------------------------------------------
    ("amenity", "place_of_worship"): "place of worship",
    ("amenity", "grave_yard"): "cemetery",
    ("landuse", "cemetery"): "cemetery",
    # --- transport --------------------------------------------------------
    ("railway", "station"): "transport",
    ("public_transport", "station"): "transport",
    ("amenity", "bus_station"): "transport",
    ("amenity", "ferry_terminal"): "transport",
    ("amenity", "taxi"): "transport",
    ("aeroway", "aerodrome"): "airport",
    ("aeroway", "helipad"): None,
    # --- facilities -------------------------------------------------------
    ("amenity", "toilets"): "toilets",
    ("amenity", "shower"): None,
    ("amenity", "drinking_water"): None,
    ("amenity", "bbq"): None,
    ("amenity", "bench"): None,
    ("amenity", "waste_basket"): None,
    ("amenity", "waste_disposal"): None,
    ("amenity", "recycling"): "recycling",
    ("amenity", "dump_station"): "caravan/camping",
    ("amenity", "boat_rental"): "marina/boat ramp",
    ("amenity", "events_venue"): "entertainment",
    ("amenity", "conference_centre"): "entertainment",
    ("amenity", "nursing_home"): "community",
    ("amenity", "*"): "other amenity",
    # --- places / natural (named landmarks) -------------------------------
    ("place", "suburb"): "place",
    ("place", "neighbourhood"): "place",
    ("place", "locality"): "place",
    ("place", "town"): "place",
    ("place", "village"): "place",
    ("place", "hamlet"): "place",
    ("place", "island"): "place",
    ("natural", "beach"): "beach",
    ("natural", "bay"): None,
    ("natural", "water"): None,
    ("natural", "wetland"): None,
    ("office", "*"): "business",
    ("craft", "*"): "business",
    ("tourism", "*"): "attraction",
}

PRIMARY_KEYS = ["amenity", "shop", "tourism", "healthcare", "emergency", "leisure", "historic",
                "railway", "public_transport", "aeroway", "office", "craft", "club", "landuse",
                "place", "natural"]

ALLOW_UNNAMED = {("amenity", "fuel"): "FUEL", ("amenity", "parking"): "PARKING",
                 ("amenity", "toilets"): "TOILETS"}

COLS = ["osm_type", "osm_id", "name", "name_raw", "name_generated", "category_key", "category_value",
        "category", "lat", "lon", "brand", "phone", "website", "opening_hours",
        "addr_housenumber", "addr_street", "addr_suburb", "addr_postcode", "in_mandurah_bbox"]


def classify(tags):
    for k in PRIMARY_KEYS:
        v = tags.get(k)
        if v is None:
            continue
        if (k, v) in CATEGORY_TABLE:
            return k, v, CATEGORY_TABLE[(k, v)]
        if (k, "*") in CATEGORY_TABLE:
            return k, v, CATEGORY_TABLE[(k, "*")]
    return None, None, None


KEEP_TAGS = set(PRIMARY_KEYS) | {"name", "official_name", "brand", "phone", "contact:phone", "website",
                                 "contact:website", "opening_hours", "addr:housenumber", "addr:street",
                                 "addr:suburb", "addr:city", "addr:postcode"}


def prefilter(tags, stats):
    """pbf pass A: keep only candidates main() can emit (counting the others in stats exactly
    as main() would) and only the tags main() reads, so memory scales with the output."""
    k, v, cat = classify(tags)
    if k is None:
        return None
    if cat is None:
        stats["ignored by table (%s=%s)" % (k, v)] += 1
        return None
    if not (tags.get("name") or tags.get("official_name")) and (k, v) not in ALLOW_UNNAMED:
        stats["dropped unnamed"] += 1
        return None
    return {t: x for t, x in tags.items() if t in KEEP_TAGS}


def load_xml(path):
    """Return (tagged, coords, way_nodes) from an OSM XML file."""
    coords = {}          # node id -> (lon, lat)
    way_nodes = {}       # way id -> [node ids]
    tagged = []          # (type, id, tags, payload)
    for _ev, el in ET.iterparse(path, events=("end",)):
        tag = el.tag
        if tag == "node":
            nid = int(el.get("id"))
            lon, lat = parse_e7(el.get("lon")), parse_e7(el.get("lat"))
            coords[nid] = (lon, lat)
            tags = {t.get("k"): t.get("v") for t in el.iter("tag")}
            if tags and classify(tags)[0]:
                tagged.append(("node", nid, tags, (lon, lat)))
            el.clear()
        elif tag == "way":
            wid = int(el.get("id"))
            nds = [int(n.get("ref")) for n in el.iter("nd")]
            way_nodes[wid] = nds
            tags = {t.get("k"): t.get("v") for t in el.iter("tag")}
            if tags and classify(tags)[0]:
                tagged.append(("way", wid, tags, nds))
            el.clear()
        elif tag == "relation":
            rid = int(el.get("id"))
            mem = [int(m.get("ref")) for m in el.iter("member") if m.get("type") == "way"]
            tags = {t.get("k"): t.get("v") for t in el.iter("tag")}
            if tags and classify(tags)[0]:
                tagged.append(("relation", rid, tags, mem))
            el.clear()
    return tagged, coords, way_nodes


# ---- PBF (multiprocessing over blocks) ------------------------------------
def _pbf_pass_a(job):
    """Per block: dense node coords (all) + POI candidates."""
    import numpy as np
    import osm_pbf
    path, off, size = job
    pb = osm_pbf.read_block(path, off, size)
    st = osm_pbf.block_strings(pb)
    cand = []
    stats = collections.Counter()
    has_ways = False
    for grp in pb.primitivegroup:
        if len(grp.dense.id):
            ids, lat, lon = osm_pbf.dense_e7(pb, grp)        # exact int 1e-7 deg
            for i, tags in osm_pbf.dense_tags(grp, st):
                tags = prefilter(tags, stats)
                if tags is not None:
                    cand.append(("node", int(ids[i]), tags, (int(lon[i]), int(lat[i]))))
        for n in grp.nodes:
            lat, lon = osm_pbf.node_e7(pb, n)
            tags = prefilter(osm_pbf.obj_tags(n, st), stats)
            if tags is not None:
                cand.append(("node", n.id, tags, (lon, lat)))
        if len(grp.ways):
            has_ways = True
        for w in grp.ways:
            tags = prefilter(osm_pbf.obj_tags(w, st), stats)
            if tags is not None:
                cand.append(("way", w.id, tags, np.cumsum(np.array(w.refs, dtype=np.int64)).tolist()))
        for r in grp.relations:
            tags = prefilter(osm_pbf.obj_tags(r, st), stats)
            if tags is not None:
                mem = np.cumsum(np.array(r.memids, dtype=np.int64))
                cand.append(("relation", r.id, tags, [int(m) for m, t in zip(mem, r.types) if t == 1]))
    return off, cand, has_ways, stats


_NEED = None


def _pbf_pass_c(job):
    """Per block: coordinates (int 1e-7 deg) of the needed node ids (sorted array _NEED)."""
    import numpy as np
    import osm_pbf
    path, off, size = job
    pb = osm_pbf.read_block(path, off, size)
    out = []
    for grp in pb.primitivegroup:
        if len(grp.dense.id):
            ids, lat, lon = osm_pbf.dense_e7(pb, grp)
        elif len(grp.nodes):
            ids = np.array([n.id for n in grp.nodes], dtype=np.int64)
            ll = np.array([osm_pbf.node_e7(pb, n) for n in grp.nodes], dtype=np.int64).reshape(-1, 2)
            lat, lon = ll[:, 0], ll[:, 1]
        else:
            continue
        if not len(_NEED):
            continue
        p = np.searchsorted(_NEED, ids)
        p[p >= len(_NEED)] = 0
        m = _NEED[p] == ids
        if m.any():
            out.append((ids[m], lat[m].astype(np.int64), lon[m].astype(np.int64)))
    return out


def _pbf_pass_b(job):
    """Per way block: node refs of the requested way ids."""
    import numpy as np
    import osm_pbf
    path, off, size, want = job
    pb = osm_pbf.read_block(path, off, size)
    out = {}
    for grp in pb.primitivegroup:
        for w in grp.ways:
            if w.id in want:
                out[w.id] = np.cumsum(np.array(w.refs, dtype=np.int64)).tolist()
    return out


def load_pbf(path, procs):
    import multiprocessing as mp
    import numpy as np
    import osm_pbf
    t0 = time.time()
    jobs = [(path, o, sz) for o, sz in osm_pbf.blob_offsets(path)]
    tagged, way_blocks = [], []
    pre = collections.Counter()
    with mp.Pool(procs) as pool:
        for off, cand, has_ways, st_ in pool.imap(_pbf_pass_a, jobs, chunksize=4):
            tagged.extend(cand)
            pre.update(st_)
            if has_ways:
                way_blocks.append(off)
        print("pbf pass A: %d blocks, %d candidates [%.0fs]" % (len(jobs), len(tagged), time.time() - t0),
              flush=True)
        # relation member ways
        want = set()
        for typ, _oid, _tags, payload in tagged:
            if typ == "relation":
                want.update(payload)
        way_nodes = {}
        if want:
            wb = set(way_blocks)
            bjobs = [(p, o, sz, want) for (p, o, sz) in jobs if o in wb]
            for out in pool.imap_unordered(_pbf_pass_b, bjobs, chunksize=8):
                way_nodes.update(out)
        print("pbf pass B: %d relation member ways [%.0fs]" % (len(way_nodes), time.time() - t0), flush=True)
    global _NEED
    need = set()
    for typ, _oid, _tags, payload in tagged:
        if typ == "way":
            need.update(payload)
    for nds in way_nodes.values():
        need.update(nds)
    need = np.unique(np.fromiter(need, dtype=np.int64, count=len(need)))
    # pass C: only the needed node coordinates (memory independent of the extract's node count)
    _NEED = need
    coords = {}
    with mp.get_context("fork").Pool(procs) as pool:
        for res in pool.imap(_pbf_pass_c, jobs, chunksize=4):
            for i, la, lo in res:
                coords.update((int(n), (int(x), int(y))) for n, x, y in zip(i, lo, la))   # int 1e-7 deg
    print("pbf: %d way-node coords resolved (%d missing) [%.0fs]" % (
        len(coords), len(need) - len(coords), time.time() - t0), flush=True)
    return tagged, coords, way_nodes, pre


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--osm", default=DEF_OSM)
    ap.add_argument("--out", default=DEF_OUT)
    ap.add_argument("--bbox", default=DEF_BBOX, help="Mandurah test bbox -> in_mandurah_bbox flag")
    ap.add_argument("--procs", type=int, default=3, help="worker processes for .pbf input")
    a = ap.parse_args()
    t0 = time.time()
    x0, y0, x1, y1 = map(parse_e7, a.bbox.split(","))       # int 1e-7 deg
    os.makedirs(a.out, exist_ok=True)

    if a.osm.endswith(".pbf"):
        tagged, coords, way_nodes, pre = load_pbf(a.osm, a.procs)
    else:
        tagged, coords, way_nodes = load_xml(a.osm)
        pre = collections.Counter()
    print("parsed: %d node coords, %d ways, %d POI candidates [%.0fs]" % (
        len(coords), len(way_nodes), len(tagged), time.time() - t0), flush=True)

    def centroid(ids):
        pts = [coords[i] for i in ids if i in coords]
        partial = len(pts) < len(ids)
        if len(pts) > 1 and pts[0] == pts[-1]:
            pts = pts[:-1]
        if not pts:
            return None
        # exact integer vertex mean in 1e-7 deg, rounded half to even
        return (rdiv(sum(p[0] for p in pts), len(pts)), rdiv(sum(p[1] for p in pts), len(pts))), partial

    stats = collections.Counter(pre)       # candidates already dropped in pbf pass A
    rows = []
    for typ, oid, tags, payload in tagged:
        k, v, cat = classify(tags)
        if k is None:
            continue
        if cat is None:
            stats["ignored by table (%s=%s)" % (k, v)] += 1
            continue
        raw = tags.get("name") or tags.get("official_name") or ""
        gen = "0"
        if not raw:
            if (k, v) not in ALLOW_UNNAMED:
                stats["dropped unnamed"] += 1
                continue
            # fuel: brand is the useful search name; car parks/toilets: operator is
            # usually the council, so use the generic label instead.
            raw = tags.get("brand", "") if (k, v) == ("amenity", "fuel") else ""
            raw = raw or ALLOW_UNNAMED[(k, v)]
            gen = "1"
            stats["generated name (%s)" % ALLOW_UNNAMED[(k, v)]] += 1
        if typ == "node":
            pt, partial = payload, False
        elif typ == "way":
            c = centroid(payload)
            if c is None:
                stats["dropped: way without coords"] += 1
                continue
            pt, partial = c
        else:
            ids = [n for w in payload for n in way_nodes.get(w, [])]
            c = centroid(ids)
            if c is None:
                stats["dropped: relation without member coords"] += 1
                continue
            pt, partial = c
        if partial:
            stats["centroid from partial geometry (clipped)"] += 1
        name = latin1_upper(raw)
        if name != " ".join(raw.upper().split()):
            stats["name transliterated to Latin-1"] += 1
        inb = x0 <= pt[0] <= x1 and y0 <= pt[1] <= y1
        rows.append({
            "osm_type": typ, "osm_id": oid, "name": name, "name_raw": raw, "name_generated": gen,
            "category_key": k, "category_value": v, "category": cat,
            "lat": fmt_e7(pt[1]), "lon": fmt_e7(pt[0]),
            "brand": latin1_upper(tags.get("brand", "")),
            "phone": tags.get("phone") or tags.get("contact:phone", ""),
            "website": tags.get("website") or tags.get("contact:website", ""),
            "opening_hours": tags.get("opening_hours", ""),
            "addr_housenumber": latin1_upper(tags.get("addr:housenumber", "")),
            "addr_street": latin1_upper(tags.get("addr:street", "")),
            "addr_suburb": latin1_upper(tags.get("addr:suburb") or tags.get("addr:city", "")),
            "addr_postcode": tags.get("addr:postcode", ""),
            "in_mandurah_bbox": "1" if inb else "0",
        })

    # de-duplicate: same name+category within ~50 m (e.g. node + building way)
    rows.sort(key=lambda r: (r["category"], r["name"], {"node": 0, "way": 1, "relation": 2}[r["osm_type"]]))
    keep, seen = [], {}
    for r in rows:
        key = (r["category"], r["name"])
        lat, lon = parse_e7(r["lat"]), parse_e7(r["lon"])
        dup = False
        if r["name_generated"] == "0":
            for (la, lo) in seen.get(key, []):
                if abs(la - lat) < 5000 and abs(lo - lon) < 6000:      # 0.0005 / 0.0006 deg
                    dup = True
                    break
        if dup:
            stats["dropped duplicate (same name+category <~50m)"] += 1
            continue
        seen.setdefault(key, []).append((lat, lon))
        keep.append(r)

    with open(os.path.join(a.out, "pois.csv"), "w", newline="", encoding="utf-8") as f:
        # name_raw keeps the original OSM UTF-8 text; every other text column is Latin-1 safe.
        w = csv.DictWriter(f, COLS, lineterminator="\n")
        w.writeheader()
        w.writerows(keep)

    by_cat = collections.Counter(r["category"] for r in keep)
    lines = ["pois: %d (in_mandurah_bbox %d)" % (len(keep), sum(r["in_mandurah_bbox"] == "1" for r in keep)),
             "by category:"] + ["  %-20s %d" % kv for kv in by_cat.most_common()] + \
            ["notes:"] + ["  %-55s %d" % kv for kv in sorted(stats.items()) if not kv[0].startswith("ignored")] + \
            ["  ignored by table total %d" % sum(v for k2, v in stats.items() if k2.startswith("ignored"))] + \
            ["done in %.0fs" % (time.time() - t0)]
    print("\n".join(lines))
    with open(os.path.join(a.out, "osm_poi_extract.log"), "w") as f:
        f.write("\n".join(lines) + "\n")


if __name__ == "__main__":
    main()
