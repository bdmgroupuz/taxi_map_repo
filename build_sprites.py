#!/usr/bin/env python3
"""
Xarita markerlari (POI ikonkalari) uchun sprite yasaydi — MapLibre uslubi shu nomlar bilan oladi.

Ko'rinish (Yandex uslubiga yaqin): oq belgi rangli doira ichida, doira rangi joy turiga qarab
(uslubdagi POI nomi rangi bilan bir xil — tulpor_taxi_client tool/map_style/build_style.py
POI_GROUPS). Belgilar ikki ochiq to'plamdan:
  * Gravity UI icons (YANDEX LLC, MIT — LICENSE-gravity-ui.txt) — mos belgi bo'lsa;
  * Maki (Mapbox, CC0) — Gravity UI'da yo'qlari (vilka-pichoq, avtobus, yoqilg'i, karavot...).

Nomlar OpenMapTiles `poi` qatlamining `class` qiymatlari bilan bir xil (Planetiler shu sxemada
yozadi), shuning uchun uslubda `"icon-image": ["get", "class"]` yetarli; ro'yxatda yo'q turlar
`dot` ikonkasini oladi (belgisiz kichik doira).

Kirish:  Maki icons papkasi (npm @mapbox/maki → package/icons) va Gravity UI svgs papkasi
         (npm @gravity-ui/icons → package/svgs)
Chiqish: <out>.png, <out>.json (1x) va <out>@2x.png, <out>@2x.json — kunduzgi uslub uchun;
         <out>-dark.* — tungi uslub uchun (doira biroz to'qroq, qorong'i xaritada ko'zni olmasin).

Ishlatish:  python build_sprites.py maki/package/icons gravity/package/svgs sprite
"""
import io
import json
import math
import os
import sys

import cairosvg
from PIL import Image, ImageDraw

# Guruh ranglari — build_style.py POI_GROUPS (kunduzgi matn rangi) bilan bir xil
FOOD = "#d86a2b"
SHOP = "#3473c9"
HEALTH = "#d43f45"
EDUCATION = "#8b6a35"
LEISURE = "#3a8f45"
CULTURE = "#8553cf"
TRANSPORT = "#55606e"
SERVICE = "#4a5361"
MONEY = "#1e8a5f"
RELIGION = "#2f7a55"

G, M = "gravity", "maki"

# OpenMapTiles poi class -> (to'plam, belgi nomi, rang)
ICONS = {
    "cafe": (G, "cup", FOOD),
    "restaurant": (M, "restaurant", FOOD),
    "fast_food": (M, "fast-food", FOOD),
    "bar": (M, "bar", FOOD),
    "beer": (M, "beer", FOOD),
    "ice_cream": (M, "ice-cream", FOOD),
    "bakery": (M, "bakery", FOOD),
    "shop": (G, "shopping-bag", SHOP),
    "grocery": (G, "shopping-basket", SHOP),
    "convenience": (G, "shopping-cart", SHOP),
    "clothing_store": (G, "t-shirt", SHOP),
    "shoes": (M, "shoe", SHOP),
    "jewelry": (G, "gem", SHOP),
    "furniture": (M, "furniture", SHOP),
    "hardware": (G, "wrench", SHOP),
    "mobile_phone": (G, "smartphone", SHOP),
    "garden": (M, "garden-centre", LEISURE),
    "bank": (M, "bank", MONEY),
    "hospital": (M, "hospital", HEALTH),
    "pharmacy": (G, "pill", HEALTH),
    "doctors": (G, "stethoscope", HEALTH),
    "dentist": (M, "dentist", HEALTH),
    "veterinary": (M, "veterinary", HEALTH),
    "school": (G, "graduation-cap", EDUCATION),
    "college": (G, "graduation-cap", EDUCATION),
    "library": (G, "book-open", EDUCATION),
    "museum": (M, "museum", CULTURE),
    "theatre": (M, "theatre", CULTURE),
    "cinema": (G, "filmstrip", CULTURE),
    "attraction": (G, "star", CULTURE),
    "town_hall": (M, "town-hall", SERVICE),
    "police": (G, "shield", SERVICE),
    "post": (G, "envelope", SERVICE),
    "hairdresser": (G, "scissors", SERVICE),
    "laundry": (M, "laundry", SERVICE),
    "lodging": (M, "lodging", SERVICE),
    "fuel": (M, "fuel", TRANSPORT),
    "parking": (M, "parking", TRANSPORT),
    "bus": (M, "bus", TRANSPORT),
    "railway": (M, "rail", TRANSPORT),
    "car": (M, "car-repair", TRANSPORT),
    "car_rental": (G, "car", TRANSPORT),
    "taxi": (M, "taxi", TRANSPORT),
    "park": (M, "park", LEISURE),
    "playground": (M, "playground", LEISURE),
    "stadium": (M, "stadium", LEISURE),
    "fitness": (G, "weight-hanging", LEISURE),
    "swimming": (M, "swimming", LEISURE),
    "place_of_worship": (M, "religious-muslim", RELIGION),
}

BADGE = 22      # doira diametri, 1x piksel
GLYPH = {G: 12, M: 13}   # belgi o'lchami doira ichida (Gravity chizig'i ingichkaroq — kichikroq maydon)
DOT = 9         # belgisiz "dot" doirasi
DARK_DIM = 0.12  # tungi uslubda doira rangi qora tomonga shuncha yaqinlashadi


def dim(color: str, k: float) -> tuple:
    r, g, b = (int(color[i:i + 2], 16) for i in (1, 3, 5))
    return tuple(round(c * (1 - k)) for c in (r, g, b)) + (255,)


def rgba(color: str) -> tuple:
    return tuple(int(color[i:i + 2], 16) for i in (1, 3, 5)) + (255,)


def glyph_png(kind: str, svg_path: str, px: int) -> Image.Image:
    svg = open(svg_path, encoding="utf-8").read()
    if kind == G:
        # Gravity UI: yo'llar fill="currentColor"
        svg = svg.replace("currentColor", "#ffffff")
    else:
        # Maki: rangsiz (qora) chiziladi — ildizga oq fill
        svg = svg.replace("<svg ", '<svg fill="#ffffff" ', 1)
    png = cairosvg.svg2png(bytestring=svg.encode("utf-8"), output_width=px, output_height=px)
    return Image.open(io.BytesIO(png)).convert("RGBA")


def disc(size: int, scale: int, fill: tuple) -> Image.Image:
    pad = scale  # soya uchun
    img = Image.new("RGBA", (size + pad * 2, size + pad * 2), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.ellipse((pad, pad * 2, pad + size - 1, pad * 2 + size - 1), fill=(0, 0, 0, 55))  # yumshoq soya
    d.ellipse((pad, pad, pad + size - 1, pad + size - 1), fill=fill,
              outline=(255, 255, 255, 230), width=max(1, scale))  # oq hoshiya — har qanday fonda ko'rinsin
    return img


def badge(kind: str, svg_path: str, color: str, scale: int, dark: bool) -> Image.Image:
    size = BADGE * scale
    img = disc(size, scale, dim(color, DARK_DIM) if dark else rgba(color))
    glyph = glyph_png(kind, svg_path, GLYPH[kind] * scale)
    off = scale + (size - glyph.width) // 2
    img.alpha_composite(glyph, (off, off))
    return img


def dot(scale: int, dark: bool) -> Image.Image:
    return disc(DOT * scale, scale, dim(TRANSPORT, DARK_DIM) if dark else rgba("#8a94a3"))


def build(dirs: dict, out: str, scale: int, dark: bool = False) -> None:
    images = {"dot": dot(scale, dark)}
    for name, (kind, icon, color) in ICONS.items():
        path = os.path.join(dirs[kind], f"{icon}.svg")
        if not os.path.exists(path):
            raise SystemExit(f"{kind} belgisi topilmadi: {icon}.svg ({name})")
        images[name] = badge(kind, path, color, scale, dark)

    cols = math.ceil(math.sqrt(len(images)))
    cell_w = max(i.width for i in images.values())
    cell_h = max(i.height for i in images.values())
    rows = math.ceil(len(images) / cols)
    sheet = Image.new("RGBA", (cols * cell_w, rows * cell_h), (0, 0, 0, 0))
    index = {}
    for k, (name, img) in enumerate(sorted(images.items())):
        x, y = (k % cols) * cell_w, (k // cols) * cell_h
        sheet.alpha_composite(img, (x, y))
        index[name] = {"x": x, "y": y, "width": img.width, "height": img.height, "pixelRatio": scale}

    suffix = "" if scale == 1 else f"@{scale}x"
    sheet.save(f"{out}{suffix}.png", optimize=True)
    with open(f"{out}{suffix}.json", "w", encoding="utf-8") as f:
        json.dump(index, f, separators=(",", ":"))
    print(f"{out}{suffix}: {len(index)} ikonka, {sheet.width}x{sheet.height}")


if __name__ == "__main__":
    if len(sys.argv) != 4:
        raise SystemExit(__doc__)
    dirs = {M: sys.argv[1], G: sys.argv[2]}
    for dark, out in ((False, sys.argv[3]), (True, sys.argv[3] + "-dark")):
        build(dirs, out, 1, dark)
        build(dirs, out, 2, dark)
