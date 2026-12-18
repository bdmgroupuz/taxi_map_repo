#!/usr/bin/env python3
"""
road_graph_format.py round-trip testi (osmium shart emas):  python test_road_graph_format.py

GOLDEN_V3_HEX ilovadagi RoadGraphTest.kt da ham bor — Kotlin yozgan baytlar bilan bir xil
bo'lishi SHART (ikki tomon bir formatni tushunishining kafolati).

Agar osmium o'rnatilgan bo'lsa (GitHub Actions'da bor), build_road_graph.build() ham kichik
sun'iy .osm faylida tekshiriladi: nomlar qirralarga to'g'ri tushishi va takrorlar bir marta saqlanishi.
"""
import array
import gzip
import os
import tempfile
import unittest

import road_graph_format as fmt

# 3 tugun: 0 — 1 nomli ko'cha (ikki tomonlama), 1 — 2 nomsiz yo'l
LAT = array.array("i", [42400000, 42401000, 42402000])
LNG = array.array("i", [59600000, 59600000, 59600000])
EDGE_START = array.array("i", [0, 1, 3, 4])
EDGE_TO = array.array("i", [1, 0, 2, 1])
EDGE_M = array.array("f", [111.25, 111.25, 111.5, 111.5])
RECORDS = [("Amir Temur ko\u2018chasi", "", "\u0443\u043b\u0438\u0446\u0430 \u0410\u043c\u0438\u0440\u0430 \u0422\u0435\u043c\u0443\u0440\u0430", "")]
EDGE_NAME = [1, 1, 0, 0]
CREATED_AT = 1234

GOLDEN_V3_HEX = (
    "54524732" "00000003" "00000000000004d2" "00000003" "00000004"   # sarlavha
    "0286f900" "0286fce8" "028700d0"                                 # lat
    "038d6c80" "038d6c80" "038d6c80"                                 # lng
    "00000000" "00000001" "00000003" "00000004"                      # edge_start
    "00000001" "00000000" "00000002" "00000001"                      # edge_to
    "42de8000" "42de8000" "42df0000" "42df0000"                      # edge_meters
    "00000001"                                                       # yozuvlar soni
    "0015" "416d69722054656d7572206b6fe280986368617369"              # name
    "0000"                                                           # name:uz
    "0022" "d183d0bbd0b8d186d0b020d090d0bcd0b8d180d0b020d0a2d0b5d0bcd183d180d0b0"  # name:ru
    "0000"                                                           # name:kaa
    "00000002"                                                       # nomli qirralar soni
    "00000000" "00000001"                                            # edge_gap: 0, 1 qirralar
    "0001" "0001"                                                    # edge_record
)


class FormatTest(unittest.TestCase):

    def encode_v3(self):
        return fmt.encode(fmt.VERSION_NAMES, CREATED_AT, LAT, LNG, EDGE_START, EDGE_TO, EDGE_M, RECORDS, EDGE_NAME)

    def test_v3_round_trip(self):
        graph = fmt.decode(self.encode_v3())
        self.assertEqual(graph.version, 3)
        self.assertEqual(graph.created_at_ms, CREATED_AT)
        self.assertEqual(list(graph.lat), list(LAT))
        self.assertEqual(list(graph.lng), list(LNG))
        self.assertEqual(list(graph.edge_start), list(EDGE_START))
        self.assertEqual(list(graph.edge_to), list(EDGE_TO))
        self.assertEqual(list(graph.edge_m), list(EDGE_M))
        self.assertEqual(graph.records, RECORDS)
        self.assertEqual(list(graph.edge_name), EDGE_NAME)

    def test_v3_golden_bytes(self):
        self.assertEqual(self.encode_v3().hex(), GOLDEN_V3_HEX)

    def test_v2_unchanged(self):
        data = fmt.encode(fmt.VERSION_PLAIN, CREATED_AT, LAT, LNG, EDGE_START, EDGE_TO, EDGE_M)
        # v2 — v3 ning nomlarsiz boshi, faqat versiya raqami boshqa
        v3 = self.encode_v3()
        self.assertEqual(data[:4], v3[:4])
        self.assertEqual(data[8:], v3[8:len(data)])
        graph = fmt.decode(data)
        self.assertEqual(graph.version, 2)
        self.assertEqual(graph.records, [])
        self.assertIsNone(graph.edge_name)

    def test_wide_index_when_many_records(self):
        records = [(f"ko'cha {i}", "", "", "") for i in range(70_000)]
        edge_name = [70_000, 1, 0, 65_536]
        data = fmt.encode(fmt.VERSION_NAMES, 1, LAT, LNG, EDGE_START, EDGE_TO, EDGE_M, records, edge_name)
        graph = fmt.decode(data)
        self.assertEqual(list(graph.edge_name), edge_name)
        # 3 ta nomli qirra: farqlar 0, 1, 2 va 4 baytli yozuv raqamlari
        self.assertEqual(data[-28:].hex(), "00000003" "00000000" "00000001" "00000002" "00011170" "00000001" "00010000")

    def test_corrupt(self):
        data = self.encode_v3()
        for broken in (data[:-1], data + b"\0", data[:10], b"\0" * 24):
            with self.assertRaises(ValueError):
                fmt.decode(broken)
        # Yozuv raqami yozuvlar sonidan katta yoki 0
        for record in (b"\x00\x02", b"\x00\x00"):
            with self.assertRaises(ValueError):
                fmt.decode(data[:-2] + record)
        # Qirra raqamlari o'smaydi (ikkinchi farq 0) yoki qirralar sonidan oshadi
        for gap in (b"\x00\x00\x00\x00", b"\x00\x00\x00\x04"):
            with self.assertRaises(ValueError):
                fmt.decode(data[:-8] + gap + data[-4:])


try:
    import osmium  # noqa: F401
    import build_road_graph
except ImportError:
    build_road_graph = None


@unittest.skipIf(build_road_graph is None, "osmium o'rnatilmagan")
class BuildTest(unittest.TestCase):
    """
    To'rtta yo'l bitta tugunda (`a` ning oxirgi tuguni) tutashadi. Zigzag shakli tugunlarni saqlab qoladi (MIN_COMPONENT
    dan katta tarmoq bo'lishi uchun):
      100 — "Amir Temur" (name + name:uz bir xil, name:ru boshqa), 101 — xuddi shu nomlar (takror),
      102 — faqat name:uz, 103 — nomsiz.
    """

    def osm_xml(self):
        nodes, ways = [], []
        node_id = 1000

        def zigzag(count, lat0, lng0, dlat, dlng):
            nonlocal node_id
            ids = []
            for i in range(count):
                node_id += 1
                lat = lat0 + dlat * i + (0.0003 if i % 2 else 0.0)
                lng = lng0 + dlng * i
                nodes.append(f'<node id="{node_id}" version="1" lat="{lat:.7f}" lon="{lng:.7f}"/>')
                ids.append(node_id)
            return ids

        a = zigzag(30, 42.40, 59.60, 0.0, 0.002)
        b = zigzag(30, 42.40, 59.60 + 0.002 * 30, 0.0, 0.002)
        c = zigzag(30, 42.40 + 0.002, 59.60 + 0.002 * 29, 0.002, 0.0)
        d = zigzag(30, 42.30, 59.60 + 0.002 * 29, -0.002, 0.0)
        hub = a[-1]

        def way(wid, refs, tags):
            nd = "".join(f'<nd ref="{r}"/>' for r in refs)
            tg = "".join(f'<tag k="{k}" v="{v}"/>' for k, v in tags.items())
            ways.append(f'<way id="{wid}" version="1">{nd}{tg}</way>')

        way(100, a, {"highway": "residential", "name": "Amir Temur", "name:uz": "Amir Temur", "name:ru": "Амир Темур"})
        way(101, [hub] + b, {"highway": "residential", "name": "Amir Temur", "name:ru": "Амир Темур"})
        way(102, [hub] + c, {"highway": "tertiary", "name:uz": "Navoiy  ko'chasi"})
        way(103, [hub] + d, {"highway": "service"})
        return '<?xml version="1.0"?><osm version="0.6">' + "".join(nodes) + "".join(ways) + "</osm>"

    def test_names(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "t.osm")
            with open(path, "w") as f:
                f.write(self.osm_xml())
            graph = build_road_graph.build(path)
            lat, lng, edge_start, edge_to, edge_m, records, edge_name = graph
            # Takroriy nom bir marta; name:uz = name bo'sh qoldiriladi; faqat name:uz bo'lsa name ga ko'chadi
            self.assertEqual(sorted(records), sorted([
                ("Amir Temur", "", "Амир Темур", ""),
                ("Navoiy ko'chasi", "", "", ""),
            ]))
            self.assertEqual(len(edge_name), len(edge_to))
            self.assertTrue(any(k == 0 for k in edge_name))  # service yo'l nomsiz
            for k in range(1, len(records) + 1):
                self.assertIn(k, edge_name)

            meta = build_road_graph.write(os.path.join(tmp, "out_v3"), 3, 77, graph)
            self.assertEqual(meta["names"], 2)
            with open(os.path.join(tmp, "out_v3.bin.gz"), "rb") as f:
                decoded = fmt.decode(gzip.decompress(f.read()))
            self.assertEqual(decoded.records, records)
            meta2 = build_road_graph.write(os.path.join(tmp, "out"), 2, 77, graph)
            self.assertNotIn("names", meta2)
            self.assertLess(meta2["raw_size"], meta["raw_size"])


if __name__ == "__main__":
    unittest.main()
