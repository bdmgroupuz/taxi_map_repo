#!/usr/bin/env python3
"""Internetsiz xarita uchun shahar bo'laklari.

O'zbekiston plitkalaridan (uz.pmtiles) har shaharning kichik nusxasini kesib oladi
(`pmtiles extract`) va ro'yxat yozadi (offline.json). Ilova shahar faylini butunlay
yuklab, internet bo'lmaganda xaritani undan ko'rsatadi.

    python build_offline.py uz.pmtiles offline_cities.json offline pmtiles_cli/pmtiles \\
        https://github.com/<repo>/releases/download/tiles uz-20261207-2200.pmtiles

offline.json:
    {
      "version": "uz-20261207-2200",        # qaysi yig'ishdan kesilgan
      "cities": [
        {"id": "nukus", "name": "Nukus", "bbox": [minLon, minLat, maxLon, maxLat],
         "url": ".../nukus.pmtiles", "size": 1234567, "sha256": "..."}
      ]
    }

Shahar fayli har hafta shu nom bilan almashtiriladi. Ilova uni `version` o'zgarganda qayta
yuklaydi va `size` / `sha256` bilan tekshiradi: yuklash paytida fayl almashsa, nusxa rad
etiladi va keyinroq qayta yuklanadi.
"""

import hashlib
import json
import os
import re
import subprocess
import sys

# Shahar bo'lagi bundan kichik bo'lsa, kesish buzilgan deb hisoblanadi
MIN_CITY_BYTES = 200_000

ID_RE = re.compile(r"^[a-z0-9_-]+$")


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def check_city(city):
    if not ID_RE.match(city.get("id", "")):
        sys.exit(f"Shahar id noto'g'ri: {city!r}")
    bbox = city.get("bbox")
    if not (isinstance(bbox, list) and len(bbox) == 4):
        sys.exit(f"{city['id']}: bbox [minLon, minLat, maxLon, maxLat] bo'lishi kerak")
    min_lon, min_lat, max_lon, max_lat = bbox
    # O'zbekiston chegarasi ichida va to'g'ri tartibda
    if not (55.9 <= min_lon < max_lon <= 73.2 and 37.1 <= min_lat < max_lat <= 45.6):
        sys.exit(f"{city['id']}: bbox O'zbekistondan tashqarida yoki teskari: {bbox}")


def main():
    if len(sys.argv) != 7:
        sys.exit(__doc__)
    source, cities_path, out_dir, pmtiles, base_url, tiles_name = sys.argv[1:]

    with open(cities_path, encoding="utf-8") as f:
        cities = json.load(f)
    if not cities:
        sys.exit("Shaharlar ro'yxati bo'sh")
    ids = [c.get("id") for c in cities]
    if len(set(ids)) != len(ids):
        sys.exit("Shahar id'lari takrorlangan")

    os.makedirs(out_dir, exist_ok=True)
    entries = []
    for city in cities:
        check_city(city)
        out = os.path.join(out_dir, f"{city['id']}.pmtiles")
        bbox = ",".join(str(v) for v in city["bbox"])
        subprocess.run([pmtiles, "extract", source, out, f"--bbox={bbox}"], check=True)
        size = os.path.getsize(out)
        print(f"{city['id']}: {size} bayt")
        if size < MIN_CITY_BYTES:
            sys.exit(f"{city['id']}: bo'lak juda kichik ({size} bayt) — joylanmadi")
        entries.append(
            {
                "id": city["id"],
                "name": city["name"],
                "bbox": city["bbox"],
                "url": f"{base_url}/{city['id']}.pmtiles",
                "size": size,
                "sha256": sha256(out),
            }
        )

    manifest = {"version": tiles_name.removesuffix(".pmtiles"), "cities": entries}
    with open(os.path.join(out_dir, "offline.json"), "w", encoding="utf-8") as f:
        json.dump(manifest, f, ensure_ascii=False, indent=2)
        f.write("\n")


if __name__ == "__main__":
    main()
