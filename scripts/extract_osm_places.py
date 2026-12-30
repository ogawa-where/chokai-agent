"""OSM（.osm.pbf）から、鳥海国定公園周辺の目印になる地点（施設・駅・観光地など）を取り出して JSON にする。"""

import json
import sys

import osmium

BBOX = (139.70, 38.80, 140.40, 39.55)  # 鳥海国定公園と周辺の市町（由利本荘・にかほ・遊佐・酒田・象潟・矢島）
KEEP = {
    "amenity": {
        "townhall",
        "university",
        "college",
        "school",
        "hospital",
        "library",
        "community_centre",
        "arts_centre",
        "police",
        "fire_station",
        "post_office",
        "parking",
        "fuel",
        "restaurant",
        "cafe",
        "bus_station",
        "theatre",
        "cinema",
        "clinic",
        "kindergarten",
    },
    "tourism": {
        "attraction",
        "museum",
        "information",
        "viewpoint",
        "hotel",
        "guest_house",
        "camp_site",
        "picnic_site",
        "hostel",
        "gallery",
        "zoo",
        "theme_park",
        "alpine_hut",
        "wilderness_hut",
    },
    "railway": {"station", "halt"},
    "public_transport": {"station"},
    "leisure": {"park", "sports_centre", "stadium", "golf_course", "marina", "beach_resort", "water_park"},
    "shop": {"supermarket", "mall", "department_store", "convenience"},
    "natural": {"peak", "volcano", "waterfall", "beach", "spring", "bay", "cape"},
    "historic": {"monument", "memorial", "shrine", "castle", "archaeological_site"},
    "building": {"university", "college", "civic", "public", "train_station"},
    "highway": {"rest_area", "services", "bus_stop"},
    "place": {"city", "town", "village", "suburb", "neighbourhood", "hamlet", "locality", "quarter", "island"},
    "office": {"government"},
    "religion": set(),
    "amenity_place_of_worship": set(),
}


def kind_of(tags):
    for k, vals in KEEP.items():
        v = tags.get(k)
        if v and (not vals or v in vals):
            return f"{k}={v}"
    if tags.get("amenity") == "place_of_worship":
        return "amenity=place_of_worship"
    return None


out = {}


class H(osmium.SimpleHandler):
    def add(self, otype, oid, tags, lat, lon):
        name = tags.get("name")
        if not name or lat is None:
            return
        if not (BBOX[0] <= lon <= BBOX[2] and BBOX[1] <= lat <= BBOX[3]):
            return
        k = kind_of(tags)
        if not k:
            return
        if k == "highway=bus_stop":
            return
        key = (name, round(lat, 3), round(lon, 3))
        if key in out:
            return
        out[key] = {
            "name": name,
            "name_kana": tags.get("name:ja-Hira") or tags.get("name:ja_kana") or tags.get("name:ja-Kana") or "",
            "name_en": tags.get("name:en") or tags.get("name:ja-Latn") or "",
            "lat": round(lat, 6),
            "lon": round(lon, 6),
            "kind": k,
            "osm": f"{otype}/{oid}",
        }

    def node(self, n):
        if n.location.valid():
            self.add("node", n.id, n.tags, n.location.lat, n.location.lon)

    def way(self, w):
        try:
            nodes = [nd for nd in w.nodes if nd.location.valid()]
            if not nodes:
                return
            lat = sum(nd.lat for nd in nodes) / len(nodes)
            lon = sum(nd.lon for nd in nodes) / len(nodes)
            self.add("way", w.id, w.tags, lat, lon)
        except osmium.InvalidLocationError:
            pass


H().apply_file(sys.argv[1], locations=True)
res = sorted(out.values(), key=lambda r: (r["kind"], r["name"]))
json.dump(
    {"source": "OpenStreetMap contributors (ODbL), extracted from tohoku-latest.osm.pbf", "bbox": BBOX, "places": res},
    open(sys.argv[2], "w", encoding="utf-8"),
    ensure_ascii=False,
    indent=0,
)
print(len(res))
