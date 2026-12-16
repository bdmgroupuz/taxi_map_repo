#!/usr/bin/env python3
"""
O'zbekiston joylar ro'yxatini yasaydi — yo'lovchi ilovasi manzil qidiruvini telefonning
o'zida, internetsiz va bir zumda qilishi uchun (Photon serveri o'rniga).

Kirish:  OpenStreetMap .osm.pbf fayli (masalan Geofabrik uzbekistan-latest.osm.pbf)
         va ixtiyoriy extra_names.json (OSM'da yo'q eski nomlar, pastga qarang)
Chixish: <out>.tsv.gz (ilova yuklab oladigan ro'yxat) va <out>.json (versiya ma'lumoti)

Ro'yxatga kiradi:
  - nomli joylar: do'kon, kafe, bank, maktab, shifoxona, bozor, bekat, nomli bino...
  - ko'chalar (bir ko'chaning bo'laklari bitta yozuvga birlashtiriladi);
  - uy manzillari (addr:street + addr:housenumber, nomsiz binolar);
  - shahar, tuman, qishloq, mahallalar.
Har yozuvga barcha nomlari yoziladi: name, name:uz / name:ru / name:kaa, old_name (eski nom),
alt_name, official_name, short_name, loc_name — odam qaysi birini yozsa ham topiladi.

Fayl formati — UTF-8, har qatorda bitta joy, ustunlar TAB bilan (ilovadagi PlaceIndex bilan
bir xil bo'lishi SHART):
    1. tur: p — nomli joy, b — korxona (do'kon, kafe...), s — ko'cha, h — uy manzili, a — hudud
    2. lat * 1e5 (butun son)
    3. lng * 1e5 (butun son)
    4. nomlar, "|" bilan: birinchisi — asosiy nom; "uz:", "ru:", "kaa:" bilan boshlanganlari —
       shu tildagi ko'rinadigan nom; qolganlari — faqat qidiruv uchun (eski, boshqa nomlar)
    5. izoh: ko'cha, shahar (bo'sh bo'lishi mumkin)
    6. ahamiyat 0..9 (katta — muhimroq: shahar > tuman > bozor > do'kon)

Ishlatish:  python build_places.py uzbekistan-latest.osm.pbf uz_places [extra_names.json]

extra_names.json — OSM'ga hali kiritilmagan eski / xalq nomlari:
    {"aliases": {"<OSM'dagi nom>": ["eski nom", "boshqa nom"]},
     "places":  [{"name": "Joy nomi", "names": ["boshqa nom"], "lat": 42.46, "lng": 59.61,
                  "kind": "p", "note": "izoh"}]}
Eski nomni OSM'ning o'ziga (old_name tegi) kiritish yaxshiroq — u barcha ilovalarga yetadi.
"""
import gzip
import hashlib
import json
import math
import sys
import time
from collections import defaultdict

import osmium

VERSION = 1

NAME_BASES = {"name", "old_name", "alt_name", "official_name", "short_name", "loc_name",
              "int_name", "reg_name", "nat_name"}
# Ko'rinadigan nom tillari (ilova tili) — ilovadagi AppLocale bilan mos
DISPLAY_LANGS = {"uz": "uz", "uz-Latn": "uz", "ru": "ru", "kaa": "kaa", "kaa-Latn": "kaa"}
# Qidiruvga qo'shiladigan boshqa tillar
SEARCH_LANGS = {"uz-Cyrl", "kaa-Cyrl", "en", "tg", "kk", "tr"}

BUSINESS_KEYS = ("amenity", "shop", "tourism", "leisure", "office", "healthcare", "craft")
POI_KEYS = BUSINESS_KEYS + ("historic", "sport", "man_made", "military", "emergency")
BUSINESS_SKIP = {  # amenity'lar ichida korxona emaslari
    "place_of_worship", "school", "kindergarten", "college", "university", "hospital", "clinic",
    "police", "fire_station", "townhall", "courthouse", "post_office", "bus_station",
    "marketplace", "parking", "fuel", "toilets", "bench", "waste_basket", "fountain",
}
STATION = {("railway", "station"), ("railway", "halt"), ("public_transport", "station"),
           ("aeroway", "aerodrome"), ("aeroway", "terminal"), ("highway", "bus_stop"),
           ("amenity", "bus_station")}
LANDUSE_NAMED = {"retail", "commercial", "industrial", "cemetery", "recreation_ground"}
STREET_HIGHWAYS = {
    "motorway", "trunk", "primary", "secondary", "tertiary", "unclassified", "residential",
    "living_street", "service", "road", "pedestrian", "motorway_link", "trunk_link",
    "primary_link", "secondary_link", "tertiary_link",
}
PLACE_RANK = {"city": 9, "town": 8, "suburb": 7, "village": 6, "borough": 7, "quarter": 6,
              "neighbourhood": 5, "hamlet": 4, "isolated_dwelling": 2, "locality": 3,
              "allotments": 2, "square": 4}
CITY_PLACES = {"city", "town", "village"}
STREET_CELL = 0.03       # bir xil nomli ko'cha bo'laklari shu katakda bitta yozuv bo'ladi (~3 km)
CITY_RADIUS_KM = {"city": 25.0, "town": 12.0, "village": 5.0}


def clean(v):
    return " ".join(v.replace("\t", " ").replace("|", "/").split()) if v else ""


def names_of(tags):
    """(asosiy nom, [til:nom], [qidiruv nomlari])"""
    main = clean(tags.get("name"))
    display, extra = [], []
    for k, v in tags:
        base, _, lang = k.partition(":")
        if base not in NAME_BASES or ":" in lang:
            continue
        for part in v.split(";"):
            n = clean(part)
            if not n:
                continue
            if base == "name" and lang in DISPLAY_LANGS:
                display.append(f"{DISPLAY_LANGS[lang]}:{n}")
            elif base == "name" and not lang:
                continue
            elif not lang or lang in DISPLAY_LANGS or lang in SEARCH_LANGS:
                extra.append(n)
    if not main and display:
        main = display[0].split(":", 1)[1]
    return main, display, extra


def poi_kind(tags):
    """Nomli joy turi va ahamiyati, joy bo'lmasa None."""
    for k, v in STATION:
        if tags.get(k) == v:
            return "p", 5
    if tags.get("amenity") == "marketplace" or tags.get("shop") == "mall":
        return "p", 5
    for k in POI_KEYS:
        v = tags.get(k)
        if v and v != "no":
            business = k in BUSINESS_KEYS and not (k == "amenity" and v in BUSINESS_SKIP)
            rank = 2 if business else 3
            if v in ("hospital", "university", "college", "townhall", "stadium", "theatre"):
                rank = 4
            return ("b" if business else "p"), rank
    if tags.get("landuse") in LANDUSE_NAMED:
        return "p", 3
    if "building" in tags or "historic" in tags or "natural" in tags or "waterway" in tags:
        return "p", 1
    return None


class Collector(osmium.SimpleHandler):
    def __init__(self):
        super().__init__()
        self.rows = []                         # [kind, lat, lng, names, street, rank]
        self.streets = {}                      # (key, cx, cy) -> [n, lat, lng, names...]
        self.cities = []                       # (lat, lng, radius_km, name)

    def add(self, tags, lat, lng):
        place = tags.get("place")
        main, display, extra = names_of(tags)
        street = clean(tags.get("addr:street")) or clean(tags.get("addr:place"))
        number = clean(tags.get("addr:housenumber"))
        if place in PLACE_RANK and main:
            self.rows.append(["a", lat, lng, [main] + display + extra, "", PLACE_RANK[place]])
            if place in CITY_PLACES:
                self.cities.append((lat, lng, CITY_RADIUS_KM[place], main))
            return
        kind = poi_kind(tags) if main else None
        if kind:
            addr = ", ".join(x for x in (street, number) if x)
            self.rows.append([kind[0], lat, lng, [main] + display + extra, addr, kind[1]])
            return
        if number and street and not main:
            self.rows.append(["h", lat, lng, [f"{street}, {number}"], "", 0])

    def node(self, n):
        if n.tags and n.location.valid():
            self.add(n.tags, n.location.lat, n.location.lon)

    def way(self, w):
        tags = w.tags
        if not tags:
            return
        try:
            pts = [(nd.lat, nd.lon) for nd in w.nodes if nd.location.valid()]
        except osmium.InvalidLocationError:
            return
        if not pts:
            return
        hw = tags.get("highway")
        if hw in STREET_HIGHWAYS and "name" in tags:
            main, display, extra = names_of(tags)
            mid = pts[len(pts) // 2]
            key = (main.lower(), int(mid[0] / STREET_CELL), int(mid[1] / STREET_CELL))
            cur = self.streets.get(key)
            rank = 3 if hw in ("primary", "trunk", "secondary") else 2
            if cur is None:
                self.streets[key] = [len(pts), mid[0], mid[1], [main] + display + extra, rank]
            else:
                # Eng uzun bo'lakning o'rtasi — ko'chaning o'rtasiga yaqinroq
                if len(pts) > cur[0]:
                    cur[0], cur[1], cur[2] = len(pts), mid[0], mid[1]
                cur[3] += [n for n in [main] + display + extra if n not in cur[3]]
                cur[4] = max(cur[4], rank)
            return
        if hw:
            return
        # Bino / hudud: markaz nuqtasi
        lat = sum(p[0] for p in pts) / len(pts)
        lng = sum(p[1] for p in pts) / len(pts)
        self.add(tags, lat, lng)


def city_finder(cities):
    grid = defaultdict(list)
    for c in cities:
        grid[(int(c[0] * 4), int(c[1] * 4))].append(c)

    def find(lat, lng):
        best, best_score = None, None
        cx, cy = int(lat * 4), int(lng * 4)
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                for c in grid.get((cx + dx, cy + dy), ()):
                    d = km(lat, lng, c[0], c[1])
                    if d <= c[2]:
                        score = d / c[2]
                        if best_score is None or score < best_score:
                            best, best_score = c[3], score
        return best
    return find


def km(a, b, c, d):
    x = math.radians(d - b) * math.cos(math.radians((a + c) / 2))
    y = math.radians(c - a)
    return 6371.0 * math.hypot(x, y)


def apply_extra(rows, path):
    with open(path, encoding="utf-8") as f:
        extra = json.load(f)
    aliases = {k.lower(): v for k, v in (extra.get("aliases") or {}).items()}
    if aliases:
        for r in rows:
            add = aliases.get(r[3][0].lower())
            if add:
                r[3] += [clean(n) for n in add if clean(n) and clean(n) not in r[3]]
    for p in extra.get("places") or []:
        names = [clean(p["name"])] + [clean(n) for n in p.get("names", []) if clean(n)]
        rows.append([p.get("kind", "p"), float(p["lat"]), float(p["lng"]), names,
                     clean(p.get("note", "")), int(p.get("rank", 4))])


def main():
    if len(sys.argv) < 3:
        sys.exit("Ishlatish: python build_places.py <in.osm.pbf> <out> [extra_names.json]")
    src, out = sys.argv[1], sys.argv[2]
    started = time.time()
    c = Collector()
    c.apply_file(src, locations=True)
    rows = c.rows + [["s", s[1], s[2], s[3], "", s[4]] for s in c.streets.values()]
    if len(sys.argv) > 3:
        apply_extra(rows, sys.argv[3])

    find_city = city_finder(c.cities)
    lines = []
    for kind, lat, lng, names, street, rank in rows:
        uniq = []
        for n in names:
            if n and n not in uniq:
                uniq.append(n)
        city = find_city(lat, lng) if kind != "a" else None
        note = ", ".join(x for x in (street, city) if x and x != uniq[0])
        lines.append(f"{kind}\t{round(lat * 1e5)}\t{round(lng * 1e5)}\t{'|'.join(uniq)}\t{note}\t{rank}")
    lines.sort(key=lambda s: (s.split("\t", 3)[1][:3], s))  # kenglik bo'yicha — siqilish yaxshiroq

    data = gzip.compress(("\n".join(lines) + "\n").encode("utf-8"), compresslevel=9, mtime=0)
    with open(f"{out}.tsv.gz", "wb") as f:
        f.write(data)
    counts = defaultdict(int)
    for line in lines:
        counts[line[0]] += 1
    meta = {
        "version": VERSION,
        "created_at_ms": int(time.time() * 1000),
        "count": len(lines),
        "kinds": dict(sorted(counts.items())),
        "size": len(data),
        "sha256": hashlib.sha256(data).hexdigest(),
    }
    with open(f"{out}.json", "w") as f:
        json.dump(meta, f)
    print(json.dumps(meta), f"{time.time() - started:.0f}s")


if __name__ == "__main__":
    main()
