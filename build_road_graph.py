#!/usr/bin/env python3
"""
O'zbekiston yo'llar grafini yasaydi — Tulpor Taxi Driver ilovasi telefonning o'zida
yo'l bo'yicha masofa hisoblashi uchun.

Kirish:  OpenStreetMap .osm.pbf fayli (masalan Geofabrik uzbekistan-latest.osm.pbf)
Chiqish: <out>.bin.gz + <out>.json         — version 2 (nomsiz; hozir o'rnatilgan ilovalar uchun)
         <out>_v3.bin.gz + <out>_v3.json   — version 3 (ko'cha nomlari bilan; ilovaning yangi versiyalari)
         .json — versiya ma'lumoti (created_at_ms, sha256, hajm); ikkala graf bir xil created_at_ms oladi.

Masofa uchun keraksiz hamma narsa tashlanadi: faqat avtomobil yo'llari, faqat chorrahalar
va yo'l shaklini saqlaydigan burilish nuqtalari qoladi (ilova nuqtani eng yaqin yo'l bo'lagiga bog'laydi).

Fayl formati road_graph_format.py da (ilovadagi RoadGraphIO.kt bilan bayt-bayt bir xil bo'lishi SHART).
Ko'cha nomi har qirraga o'z yo'lining (OSM way) `name`, `name:uz`, `name:ru`, `name:kaa` teglaridan
beriladi; bir xil nomlar to'plami faylda bir marta saqlanadi, ilova tilga qarab tanlaydi.

Ishlatish:  python build_road_graph.py uzbekistan-latest.osm.pbf uz_roads
"""
import array
import gzip
import hashlib
import json
import math
import sys
import time

import osmium

import road_graph_format as fmt

HIGHWAYS = {
    "motorway", "trunk", "primary", "secondary", "tertiary", "unclassified", "residential",
    "living_street", "service", "road",
    "motorway_link", "trunk_link", "primary_link", "secondary_link", "tertiary_link",
}
SPACING_M = 1000.0       # to'g'ri yo'lda ham shundan uzoq bo'lmagan oraliqda nuqta qoladi (ilova bo'laklarni yaqin tugunlar orqali topadi)
SHAPE_TOLERANCE_M = 5.0  # tashlangan nuqtalar to'g'ri kesmadan shundan uzoqlashmasligi kerak (egri yo'l shakli saqlanadi)
MIN_COMPONENT = 50       # asosiy tarmoqqa ulanmagan mayda bo'laklar tashlanadi
CELL_E6 = 10_000         # 0.01° — RoadGraph.kt dagi CELL_E6 bilan bir xil
COLS = 36_001
EARTH_RADIUS_M = 6_371_000.0
MAX_NAME_CHARS = 200     # undan uzun "nom" — xato teg; qirqiladi

BOTH, FORWARD, REVERSE = 0, 1, -1


def direction(tags):
    """RoadGraphBuilder.direction() bilan bir xil qoida."""
    oneway = tags.get("oneway")
    if oneway in ("yes", "1", "true"):
        return FORWARD
    if oneway in ("-1", "reverse"):
        return REVERSE
    if oneway in ("no", "0", "false"):
        return BOTH
    if tags.get("junction") in ("roundabout", "circular") or tags.get("highway") == "motorway":
        return FORWARD
    return BOTH


def meters(lat1, lng1, lat2, lng2):
    """RoadGraph.metersBetween() bilan bir xil (equirectangular), kirish — gradus * 1e6."""
    a1, o1, a2, o2 = lat1 / 1e6, lng1 / 1e6, lat2 / 1e6, lng2 / 1e6
    x = math.radians(o2 - o1) * math.cos(math.radians((a1 + a2) / 2.0))
    y = math.radians(a2 - a1)
    return math.sqrt(x * x + y * y) * EARTH_RADIUS_M


def deviation(p, a, b):
    """p nuqtadan a-b kesmagacha masofa (metr), kirish — (lat_e6, lng_e6)."""
    k = math.cos(math.radians(p[0] / 1e6))
    ax, ay = (a[1] - p[1]) * k, a[0] - p[0]
    dx, dy = (b[1] - p[1]) * k - ax, b[0] - p[0] - ay
    length_sq = dx * dx + dy * dy
    t = 0.0 if length_sq == 0 else max(0.0, min(1.0, -(ax * dx + ay * dy) / length_sq))
    return math.radians(math.hypot(ax + t * dx, ay + t * dy) / 1e6) * EARTH_RADIUS_M


def cell_key(lat_e6, lng_e6):
    return ((lat_e6 + 90_000_000) // CELL_E6) * COLS + (lng_e6 + 180_000_000) // CELL_E6


def _clean(text):
    # Yangi qator/ortiqcha bo'shliqlar bir bo'shliqqa (ekranda bir qator bo'lib chiqadi)
    return " ".join(text.split())[:MAX_NAME_CHARS] if text else ""


def name_record(tags):
    """
    Yo'l nomlari fmt.NAME_FIELDS tartibida; nomsiz yo'l — None. `name` bo'lmasa tillardagi birinchi
    nom olinadi (ilova oxirida doim `name` ga qaytadi). `name` bilan bir xil til nomi bo'sh
    qoldiriladi — ma'lumot yo'qolmaydi, takroriy yozuvlar kamayadi.
    """
    values = [_clean(tags.get(key)) for key in fmt.NAME_FIELDS]
    base = next((v for v in values if v), "")
    if not base:
        return None
    return (base,) + tuple("" if v == base else v for v in values[1:])


class Roads(osmium.SimpleHandler):
    def __init__(self):
        super().__init__()
        self.ways = []      # (direction, [node_id...], nom yozuvi raqami — 0 nomsiz)
        self.records = {}   # nom yozuvi -> raqami (1 dan)
        self.coords = {}    # node_id -> (lat_e6, lng_e6)
        self.uses = {}      # node_id -> necha marta yo'llarda uchraydi

    def way(self, w):
        if w.tags.get("highway") not in HIGHWAYS:
            return
        refs = []
        for n in w.nodes:
            if not n.location.valid():
                continue
            refs.append(n.ref)
            if n.ref not in self.coords:
                self.coords[n.ref] = (round(n.location.lat * 1e6), round(n.location.lon * 1e6))
            self.uses[n.ref] = self.uses.get(n.ref, 0) + 1
        if len(refs) >= 2:
            record = name_record(w.tags)
            name_id = 0 if record is None else self.records.setdefault(record, len(self.records) + 1)
            self.ways.append((direction(w.tags), refs, name_id))


def build(pbf_path):
    roads = Roads()
    roads.apply_file(pbf_path, locations=True)
    coords, uses = roads.coords, roads.uses
    print(f"xom: {len(roads.ways)} yo'l, {len(coords)} nuqta", flush=True)

    # Qoladigan tugunlar: yo'l uchlari, chorrahalar (bir necha yo'lda uchraydigan), har SPACING_M da
    # bitta va yo'l burilgan joylar. Burilishlar shart: ilova nuqtani eng yaqin BO'LAKKA bog'laydi,
    # egri yo'l uzun to'g'ri kesma bilan almashtirilsa kesma qo'shni (masalan teskari yo'nalishdagi)
    # qatnov qismi ustidan o'tib, nuqta noto'g'ri yo'lga "yopishadi".
    edges = []  # (from_id, to_id, meters, name_id) — yo'naltirilgan
    kept = set()

    def emit(way_dir, a, b, length):
        kept.add(b)
        if a != b:
            if way_dir != REVERSE:
                edges.append((a, b, length, name_id))
            if way_dir != FORWARD:
                edges.append((b, a, length, name_id))

    for way_dir, refs, name_id in roads.ways:
        last = refs[0]
        kept.add(last)
        acc = 0.0        # last dan hozirgi nuqtagacha yo'l uzunligi
        skipped = []     # last dan keyin tashlab ketilayotgan nuqtalar
        for i in range(1, len(refs)):
            prev, cur = refs[i - 1], refs[i]
            step = meters(*coords[prev], *coords[cur])
            # cur gacha to'g'ri kesma tortilsa tashlangan nuqtalar shakldan chiqib ketadimi?
            if skipped and any(deviation(coords[p], coords[last], coords[cur]) > SHAPE_TOLERANCE_M for p in skipped):
                emit(way_dir, last, prev, acc)
                last, acc, skipped = prev, 0.0, []
            acc += step
            if i == len(refs) - 1 or uses[cur] > 1 or acc >= SPACING_M:
                emit(way_dir, last, cur, acc)
                last, acc, skipped = cur, 0.0, []
            else:
                skipped.append(cur)

    # Bog'langan qismlar (yo'nalishsiz) — mayda uzilgan bo'laklarni tashlash uchun
    parent = {n: n for n in kept}

    def find(x):
        root = x
        while parent[root] != root:
            root = parent[root]
        while parent[x] != root:
            parent[x], x = root, parent[x]
        return root

    for a, b, _, _ in edges:
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[ra] = rb
    size = {}
    for n in kept:
        r = find(n)
        size[r] = size.get(r, 0) + 1
    nodes = [n for n in kept if size[find(n)] >= MIN_COMPONENT]
    print(f"qoldi: {len(nodes)} tugun ({len(kept) - len(nodes)} tasi mayda bo'laklarda tashlandi)", flush=True)

    # Katak kaliti bo'yicha saralash — ilova eng yaqin tugunni qo'shimcha indekssiz topadi
    nodes.sort(key=lambda n: (cell_key(*coords[n]), n))
    index = {n: i for i, n in enumerate(nodes)}
    count = len(nodes)

    degree = [0] * (count + 1)
    directed = []
    for a, b, m, name_id in edges:
        ia, ib = index.get(a), index.get(b)
        if ia is None or ib is None:
            continue
        directed.append((ia, ib, m, name_id))
        degree[ia + 1] += 1
    for i in range(count):
        degree[i + 1] += degree[i]
    edge_to = array.array("i", bytes(4 * len(directed)))
    edge_m = array.array("f", bytes(4 * len(directed)))
    edge_way_name = array.array("i", bytes(4 * len(directed)))
    cursor = degree[:count]
    for ia, ib, m, name_id in directed:
        slot = cursor[ia]
        cursor[ia] = slot + 1
        edge_to[slot] = ib
        edge_m[slot] = m
        edge_way_name[slot] = name_id

    # Faqat qolgan qirralarning nomlari, fayldagi tartibda qayta raqamlanadi
    by_id = [None] * (len(roads.records) + 1)
    for record, name_id in roads.records.items():
        by_id[name_id] = record
    renumber = {}
    records = []
    edge_name = array.array("i", bytes(4 * len(directed)))
    for slot, name_id in enumerate(edge_way_name):
        if name_id:
            new_id = renumber.get(name_id)
            if new_id is None:
                records.append(by_id[name_id])
                new_id = renumber[name_id] = len(records)
            edge_name[slot] = new_id
    named = sum(1 for k in edge_name if k)
    print(f"nomlar: {len(records)} yozuv, {named}/{len(edge_name)} qirra nomli", flush=True)

    lat = array.array("i", (coords[n][0] for n in nodes))
    lng = array.array("i", (coords[n][1] for n in nodes))
    edge_start = array.array("i", degree)
    return lat, lng, edge_start, edge_to, edge_m, records, edge_name


def write(path_prefix, version, created_at_ms, graph):
    """Faylni yozadi, qayta o'qib tekshiradi va json'ni yozadi; json ma'lumotini qaytaradi."""
    lat, lng, edge_start, edge_to, edge_m, records, edge_name = graph
    if version == fmt.VERSION_PLAIN:
        records, edge_name = [], None
    payload = fmt.encode(version, created_at_ms, lat, lng, edge_start, edge_to, edge_m, records, edge_name)
    packed = gzip.compress(payload, compresslevel=9, mtime=0)

    # Round-trip: yozilgan fayl o'qilib, asl ma'lumot bilan solishtiriladi — buzuq faylni tarqatmaslik uchun
    check = fmt.decode(gzip.decompress(packed))
    same = (check.version == version and check.created_at_ms == created_at_ms and check.lat == lat
            and check.lng == lng and check.edge_start == edge_start and check.edge_to == edge_to
            and check.edge_m == edge_m and check.records == list(records)
            and (edge_name is None or list(check.edge_name) == list(edge_name)))
    if not same:
        sys.exit(f"{path_prefix}: qayta o'qilgan fayl asl ma'lumotdan farq qiladi")

    with open(path_prefix + ".bin.gz", "wb") as f:
        f.write(packed)
    meta = {
        "version": version,
        "created_at_ms": created_at_ms,
        "nodes": len(lat),
        "edges": len(edge_to),
        "size": len(packed),
        "raw_size": len(payload),
        "sha256": hashlib.sha256(packed).hexdigest(),
    }
    if version == fmt.VERSION_NAMES:
        meta["names"] = len(records)
    with open(path_prefix + ".json", "w") as f:
        json.dump(meta, f)
    return meta


def main():
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    pbf_path, out = sys.argv[1], sys.argv[2]
    started = time.time()
    graph = build(pbf_path)
    # Ikkala fayl bir xil vaqt oladi: ilova qaysi birini olgan bo'lsa ham bir yig'ish ekanini biladi
    created_at_ms = int(time.time() * 1000)
    # v2 — eski ilovalar uchun, avvalgidek nomi va formati o'zgarmaydi
    print(json.dumps(write(out, fmt.VERSION_PLAIN, created_at_ms, graph)))
    print(json.dumps(write(out + "_v3", fmt.VERSION_NAMES, created_at_ms, graph)), f"({time.time() - started:.0f} s)")


if __name__ == "__main__":
    main()
