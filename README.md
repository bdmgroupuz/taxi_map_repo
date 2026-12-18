# Yo'llar xaritasi

Haydovchi ilovasi yo'l bo'yicha masofani telefonning o'zida, internetsiz hisoblaydi. Buning uchun
O'zbekiston yo'llarining tayyor grafi kerak — bu repozitoriy uni yasaydi va tarqatadi.

- `build_road_graph.py` — OpenStreetMap (.osm.pbf) dan graf faylini yasaydi
- `road_graph_format.py` — fayl formati (yozish/o'qish), `test_road_graph_format.py` — uning testi
- `.github/workflows/build.yml` — har yakshanba o'zi ishga tushib, natijani shu repozitoriyning
  Releases'iga (`map` tegi) joylaydi

Ilova ikkita faylni oladi:

- `releases/download/map/uz_roads_v3.json` — versiya (bir necha bayt, haftada bir tekshiriladi)
- `releases/download/map/uz_roads_v3.bin.gz` — xarita ko'cha nomlari bilan (formati 3; faqat
  o'zgargan bo'lsa yuklanadi). Navigatsiya ekrani joriy ko'cha nomini shundan oladi.

`uz_roads.json` / `uz_roads.bin.gz` — o'sha xarita nomlarsiz (formati 2). Faqat v2 ni tushunadigan,
hozir o'rnatilgan eski ilovalar uchun avvalgi nom bilan chiqarilaveradi — o'chirmang. Yangi ilova
v3 topilmasa (404) shunga qaytadi. Ikkala fayl bir yig'ishdan, `created_at_ms` bir xil.

Ko'cha nomi har yo'l bo'lagiga OSM yo'lining `name`, `name:uz`, `name:ru`, `name:kaa` teglaridan
yoziladi (ilova tilga qarab tanlaydi). Bir xil nomlar to'plami faylda bir marta saqlanadi.

Repozitoriy ochiq bo'lishi shart: telefonlar faylni parolsiz yuklab oladi. Bu yerda faqat xarita
skripti turadi — ilova kodi va kalitlar bu repozitoriyga qo'yilmaydi.

## Joylar ro'yxati (yo'lovchi ilovasi qidiruvi)

`build_places.py` shu workflow'da OpenStreetMap'dan joylar ro'yxatini yasaydi — yo'lovchi ilovasi
manzilni telefonning o'zida, internetsiz qidiradi (Photon serveri o'rniga):

- `releases/download/map/uz_places.json` — versiya, `sha256`, hajmi
- `releases/download/map/uz_places.tsv.gz` — ro'yxat (~5 MB): nomli joylar, ko'chalar, uy manzillari,
  shahar va mahallalar. Har joyning barcha nomlari bor: `name`, `name:uz/ru/kaa`, `old_name`
  (eski nom), `alt_name` va boshqalar — odam eski nomni yozsa ham topiladi.

OSM'da yo'q eski / xalq nomlari `extra_names.json` ga yoziladi (format `build_places.py` boshida).
Yaxshisi — eski nomni OpenStreetMap'ning o'ziga `old_name` qilib kiritish.
Fayl formatini o'zgartirsangiz, ilovadagi `PlaceIndex` (`lib/core/geo/place_index.dart`) ham
o'zgarishi va `VERSION` oshishi kerak.

## Xarita plitkalari (MapLibre)

`.github/workflows/tiles.yml` ilovadagi xaritani (Google o'rniga, MapLibre) yasaydi va Releases'ning
`tiles` tegiga joylaydi:

- `uz-YYYYMMDD-HHMM.pmtiles` — O'zbekiston vektor plitkalari (Planetiler, OpenMapTiles sxemasi):
  yo'llar, binolar, suv, parklar, ko'cha nomlari, uy raqamlari va POI'lar (kafe, bank, apteka...).
  Ilova faylni HTTP Range bilan qismlab o'qiydi — butunlay yuklanmaydi. Har yig'ish yangi nom oladi
  va `style.json` shu nomni ko'rsatadi: nom bir xil qolsa, MapLibre keshida eski va yangi fayl
  bo'laklari aralashib, xarita bo'sh chiqadi. Oxirgi 3 ta sanali fayl saqlanadi (keshida eski
  `style.json` qolgan telefonlar uchun).
- `uz.pmtiles` — o'sha plitkalar eski nom bilan (yo'lovchi ilovasi uning ETag'ini tekshiradi).
- `<shahar>.pmtiles` va `offline.json` — internetsiz xarita uchun shahar bo'laklari
  (`build_offline.py`, ro'yxat `offline_cities.json` da). Ilova shahar faylini butunlay yuklab
  oladi; `offline.json` da har shaharning manzili, hajmi, `sha256` va yig'ish versiyasi bor.
  Shahar qo'shish uchun `offline_cities.json` ga `id`, `name` va `bbox` (minLon, minLat, maxLon,
  maxLat) yozing.
- `sprite.png/.json`, `sprite@2x.png/.json` — POI ikonkalari: oq belgi joy turi rangidagi doirada
  (Yandex uslubiga yaqin); `sprite-dark.*` — tungi uslub uchun, doira biroz to'qroq
  (`build_sprites.py`). Belgilar: Gravity UI (YANDEX LLC, MIT — `LICENSE-gravity-ui.txt`) va
  Gravity UI'da yo'qlari Maki'dan (Mapbox, CC0). Doira ranglari yo'lovchi ilovasining
  `tool/map_style/build_style.py` dagi POI nomi ranglari bilan bir xil.
- `style.json` — tungi uslub (`style/tulpor-dark.json` dan, manzillar qo'yilgan)
- `style-light.json` — kunduzgi uslub (`style/tulpor-light.json` dan). Qatlamlar tungi bilan bir xil,
  faqat ranglar yorug'; oq ko'chalar fonda ajralib turishi uchun `*-casing` chegara chiziqlari qo'shilgan.
  Ranglar Yandex xaritasiga yaqin (kunduzi krem fon, bej binolar, oq ko'chalar, sariq magistral;
  tunda kulrang-ko'k fon, xira-sariq magistral). Binolar tekis: `building-3d` balandligi 1 m, devor ko'rinmaydi.
  Bir uslubga qatlam qo'shsangiz yoki filtrni o'zgartirsangiz, ikkinchisiga ham kiriting.
  Uy raqamlari 15-zoomdan, POI'lar 13.5 dan (15 dan pastda faqat muhimlari — `rank` ≤ 20, 15 dan
  boshlab hammasi). Uslubda `__BASE__`, `__TILES__` va `__GLYPHS__` workflow'da almashtiriladi

Yozuvlar uchun shriftlar (Noto Sans, OFL) `glyphs` branchida turadi — workflow birinchi ishga
tushganda uni o'zi yaratadi.

Ilova uslubni shu manzillardan oladi:
- tungi: `https://github.com/bdmgroupuz/taxi_map_repo/releases/download/tiles/style.json`
- kunduzgi: `https://github.com/bdmgroupuz/taxi_map_repo/releases/download/tiles/style-light.json`

Ikonkalarni kompyuterda ko'rish:

```bash
pip install cairosvg pillow   # macOS: brew install cairo
mkdir -p maki gravity
curl -L https://registry.npmjs.org/@mapbox/maki/-/maki-8.2.0.tgz | tar -xz -C maki
curl -L https://registry.npmjs.org/@gravity-ui/icons/-/icons-2.24.1.tgz | tar -xz -C gravity
python build_sprites.py maki/package/icons gravity/package/svgs sprite
```

Xaritada markerlar yetishmasa — ularni OpenStreetMap'ning o'ziga qo'shing (openstreetmap.org);
keyingi haftalik yig'ishda ilova xaritasida paydo bo'ladi.

## Qo'lda ishga tushirish

GitHub'da: **Actions → Yo'llar xaritasi → Run workflow**.

Kompyuterda:

```bash
pip install osmium
curl -L -o uzbekistan.osm.pbf https://download.geofabrik.de/asia/uzbekistan-latest.osm.pbf
python build_road_graph.py uzbekistan.osm.pbf uz_roads   # uz_roads.* va uz_roads_v3.*
python test_road_graph_format.py                          # format testi (osmium bo'lsa yig'ish ham)
```

## Format o'zgarsa

Fayl formati `road_graph_format.py` va ilovadagi `service/routing/RoadGraphIO.kt` da bayt-bayt bir
xil bo'lishi shart: ikkala tomonda bir xil `GOLDEN_V3_HEX` testi bor (`test_road_graph_format.py`
va ilovadagi `RoadGraphTest.kt`). Formatni o'zgartirsangiz versiyani oshiring va yangi formatni
**yangi fayl nomi** bilan chiqaring (v3 ni `uz_roads_v3.*` qilib chiqargandek) — eski ilovalar o'z
faylini olishda davom etadi; eskisini o'rnatilgan ilovalar yangilanib bo'lgunicha o'chirmang.

Ma'lumot manbai: © OpenStreetMap contributors, ODbL litsenziyasi. Ikonkalar: Maki (CC0). Shriftlar: Noto Sans (OFL).
