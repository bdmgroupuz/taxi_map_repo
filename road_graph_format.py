"""
Yo'llar grafi fayl formati — yozish va o'qish. osmium'ga bog'liq emas (test_road_graph_format.py).

Ilovadagi service/routing/RoadGraphIO.kt bilan bayt-bayt bir xil bo'lishi SHART. Formatni
o'zgartirsangiz ikkalasini birga o'zgartiring, versiyani oshiring va ikkala tomondagi
GOLDEN_V3_HEX namunasini yangilang.

Hammasi big-endian:
    int32  magic = 0x54524732 ("TRG2")
    int32  version (2 yoki 3)
    int64  created_at_ms
    int32  node_count (n), int32 edge_count (m)
    int32[n]   lat * 1e6        } tugunlar katak kaliti bo'yicha saralangan
    int32[n]   lng * 1e6        } (build_road_graph.cell_key)
    int32[n+1] edge_start (CSR)
    int32[m]   edge_to
    float32[m] edge_meters
  faqat version 3 — ko'cha nomlari:
    int32  record_count (r)
    r marta: NAME_FIELDS tartibida 4 ta satr, har biri uint16 bayt uzunligi + UTF-8 baytlar.
             Bo'sh satr — bu tilda nom yo'q yoki `name` bilan bir xil.
    int32  named_count (k) — nomli qirralar soni (qirralarning ~10% i; nomsizlari yozilmaydi)
    int32[k]  edge_gap: nomli qirralar raqamlari o'sish tartibida, farq ko'rinishida — birinchisi
              qirra raqamining o'zi, keyingilari oldingisidan farqi (> 0). Farq gzip'da yaxshi siqiladi.
    uint16[k] (r <= 65535 bo'lsa) yoki int32[k]  edge_record: shu qirraning yozuvi, 1..r

Eski ilovalar faqat version 2 ni o'qiydi, shuning uchun v3 alohida faylga chiqariladi.
"""
import array
import struct
import sys

MAGIC = 0x54524732
VERSION_PLAIN = 2
VERSION_NAMES = 3
NAME_FIELDS = ("name", "name:uz", "name:ru", "name:kaa")
MAX_NAME_BYTES = 0xFFFF


def _big_endian(arr):
    if sys.byteorder == "little":
        arr = array.array(arr.typecode, arr)
        arr.byteswap()
    return arr.tobytes()


def _from_big_endian(typecode, data):
    arr = array.array(typecode)
    arr.frombytes(data)
    if sys.byteorder == "little":
        arr.byteswap()
    return arr


def encode(version, created_at_ms, lat, lng, edge_start, edge_to, edge_m, records=(), edge_name=None):
    """
    lat/lng/edge_start/edge_to — array('i'), edge_m — array('f').
    records — [(name, name_uz, name_ru, name_kaa), ...] (bo'sh satr — yo'q);
    edge_name — har qirra uchun 0 yoki yozuv raqami + 1 (faqat version 3).
    """
    parts = [
        struct.pack(">iiqii", MAGIC, version, created_at_ms, len(lat), len(edge_to)),
        _big_endian(lat), _big_endian(lng), _big_endian(edge_start), _big_endian(edge_to), _big_endian(edge_m),
    ]
    if version == VERSION_PLAIN:
        return b"".join(parts)
    if version != VERSION_NAMES:
        raise ValueError(f"noma'lum versiya {version}")
    if edge_name is None or len(edge_name) != len(edge_to):
        raise ValueError("edge_name har qirra uchun bo'lishi kerak")
    parts.append(struct.pack(">i", len(records)))
    for record in records:
        if len(record) != len(NAME_FIELDS):
            raise ValueError(f"yozuvda {len(NAME_FIELDS)} ta maydon bo'lishi kerak: {record!r}")
        for text in record:
            raw = text.encode("utf-8")
            if len(raw) > MAX_NAME_BYTES:
                raise ValueError("nom juda uzun")
            parts.append(struct.pack(">H", len(raw)))
            parts.append(raw)
    named = [edge for edge, record in enumerate(edge_name) if record]
    if any(record < 0 or record > len(records) for record in edge_name):
        raise ValueError("qirra nomi indeksi chegaradan tashqarida")
    gaps = array.array("i", (edge - (named[i - 1] if i else 0) for i, edge in enumerate(named)))
    parts.append(struct.pack(">i", len(named)))
    parts.append(_big_endian(gaps))
    parts.append(_big_endian(array.array(_record_type(len(records)), (edge_name[edge] for edge in named))))
    return b"".join(parts)


def _record_type(record_count):
    return "H" if record_count <= 0xFFFF else "i"


class Graph:
    def __init__(self, version, created_at_ms, lat, lng, edge_start, edge_to, edge_m, records, edge_name):
        self.version = version
        self.created_at_ms = created_at_ms
        self.lat, self.lng = lat, lng
        self.edge_start, self.edge_to, self.edge_m = edge_start, edge_to, edge_m
        self.records = records      # [] — v2 faylda
        self.edge_name = edge_name  # har qirra uchun 0 yoki yozuv raqami (zich); None — v2 faylda


def decode(data):
    """encode() teskarisi; fayl buzilgan yoki nomuvofiq bo'lsa ValueError."""
    pos = 0

    def take(size):
        nonlocal pos
        if pos + size > len(data):
            raise ValueError("fayl kesilgan")
        chunk = data[pos:pos + size]
        pos += size
        return chunk

    magic, version, created_at_ms, n, m = struct.unpack(">iiqii", take(24))
    if magic != MAGIC or version not in (VERSION_PLAIN, VERSION_NAMES):
        raise ValueError(f"magic/versiya mos emas: {magic:#x} v{version}")
    if n < 2 or m < 0:
        raise ValueError("tugun/qirra soni noto'g'ri")
    lat = _from_big_endian("i", take(4 * n))
    lng = _from_big_endian("i", take(4 * n))
    edge_start = _from_big_endian("i", take(4 * (n + 1)))
    edge_to = _from_big_endian("i", take(4 * m))
    edge_m = _from_big_endian("f", take(4 * m))
    records, edge_name = [], None
    if version == VERSION_NAMES:
        (count,) = struct.unpack(">i", take(4))
        if count < 0:
            raise ValueError("yozuvlar soni noto'g'ri")
        for _ in range(count):
            fields = []
            for _ in NAME_FIELDS:
                (size,) = struct.unpack(">H", take(2))
                fields.append(take(size).decode("utf-8"))
            records.append(tuple(fields))
        (named,) = struct.unpack(">i", take(4))
        if named < 0 or named > m:
            raise ValueError("nomli qirralar soni noto'g'ri")
        gaps = _from_big_endian("i", take(4 * named))
        typecode = _record_type(count)
        values = _from_big_endian(typecode, take(array.array(typecode).itemsize * named))
        edge_name = array.array("i", bytes(4 * m))
        edge = 0
        for i, (gap, record) in enumerate(zip(gaps, values)):
            edge += gap
            if (gap <= 0 and i > 0) or gap < 0 or edge >= m:
                raise ValueError("nomli qirra raqami noto'g'ri")
            if record < 1 or record > count:
                raise ValueError("qirra nomi indeksi chegaradan tashqarida")
            edge_name[edge] = record
    if pos != len(data):
        raise ValueError("fayl oxirida ortiqcha bayt")
    if edge_start[0] != 0 or edge_start[n] != m or any(edge_start[i] > edge_start[i + 1] for i in range(n)):
        raise ValueError("edge_start noto'g'ri")
    if any(t < 0 or t >= n for t in edge_to):
        raise ValueError("edge_to chegaradan tashqarida")
    return Graph(version, created_at_ms, lat, lng, edge_start, edge_to, edge_m, records, edge_name)
