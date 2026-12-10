#!/usr/bin/env python3
"""
Xarita markerlari (POI ikonkalari) uchun sprite yasaydi — MapLibre uslubi shu nomlar bilan oladi.

Belgilar: Maki (Mapbox, CC0 — hech qanday shartsiz). Har bir belgi oq yumaloq nishon ichida,
joy turiga qarab o'z rangida chiziladi (Tulpor uslubi).

Nomlar OpenMapTiles `poi` qatlamining `class` qiymatlari bilan bir xil (Planetiler shu sxemada
yozadi), shuning uchun uslubda `"icon-image": ["get", "class"]` yetarli; ro'yxatda yo'q turlar
`dot` ikonkasini oladi.

Kirish:  Maki icons papkasi (npm @mapbox/maki paketidagi package/icons)
Chiqish: <out>.png, <out>.json (1x) va <out>@2x.png, <out>@2x.json — kunduzgi uslub uchun (oq nishon);
         <out>-dark.* — tungi uslub uchun (to'q nishon, belgi rangi yorqinroq: oq doiralar qorong'i
         xaritada ko'zni qamashtiradi).

Ishlatish:  python build_sprites.py package/icons sprite
"""
import io
import json
import math
import os
import sys

import cairosvg
from PIL import Image, ImageDraw

# Ranglar guruhi: ovqat, savdo, moliya, tibbiyot, ta'lim/madaniyat, transport, xizmat, dam olish
FOOD = "#E8833A"
SHOP = "#3F6FD8"
MONEY = "#1E9E6C"
HEALTH = "#E0454F"
CULTURE = "#8A5CD6"
TRANSPORT = "#4A5568"
SERVICE = "#0E8FA8"
LEISURE = "#3FA34D"
RELIGION = "#2F855A"

# OpenMapTiles poi class -> (Maki belgisi, rang)
ICONS = {
    "cafe": ("cafe", FOOD),
    "restaurant": ("restaurant", FOOD),
    "fast_food": ("fast-food", FOOD),
    "bar": ("bar", FOOD),
    "beer": ("beer", FOOD),
    "ice_cream": ("ice-cream", FOOD),
    "bakery": ("bakery", FOOD),
    "shop": ("shop", SHOP),
    "grocery": ("grocery", SHOP),
    "convenience": ("convenience", SHOP),
    "clothing_store": ("clothing-store", SHOP),
    "shoes": ("shoe", SHOP),
    "jewelry": ("jewelry-store", SHOP),
    "furniture": ("furniture", SHOP),
    "hardware": ("hardware", SHOP),
    "mobile_phone": ("mobile-phone", SHOP),
    "garden": ("garden-centre", SHOP),
    "bank": ("bank", MONEY),
    "hospital": ("hospital", HEALTH),
    "pharmacy": ("pharmacy", HEALTH),
    "doctors": ("doctor", HEALTH),
    "dentist": ("dentist", HEALTH),
    "veterinary": ("veterinary", HEALTH),
    "school": ("school", CULTURE),
    "college": ("college", CULTURE),
    "library": ("library", CULTURE),
    "museum": ("museum", CULTURE),
    "theatre": ("theatre", CULTURE),
    "cinema": ("cinema", CULTURE),
    "attraction": ("attraction", CULTURE),
    "town_hall": ("town-hall", SERVICE),
    "police": ("police", SERVICE),
    "post": ("post", SERVICE),
    "hairdresser": ("hairdresser", SERVICE),
    "laundry": ("laundry", SERVICE),
    "lodging": ("lodging", SERVICE),
    "fuel": ("fuel", TRANSPORT),
    "parking": ("parking", TRANSPORT),
    "bus": ("bus", TRANSPORT),
    "railway": ("rail", TRANSPORT),
    "car": ("car-repair", TRANSPORT),
    "car_rental": ("car-rental", TRANSPORT),
    "taxi": ("taxi", TRANSPORT),
    "park": ("park", LEISURE),
    "playground": ("playground", LEISURE),
    "stadium": ("stadium", LEISURE),
    "fitness": ("fitness-centre", LEISURE),
    "swimming": ("swimming", LEISURE),
    "place_of_worship": ("religious-muslim", RELIGION),
    "dot": ("marker", TRANSPORT),
}

BADGE = 22      # nishon diametri, 1x piksel
GLYPH = 17      # belgi o'lchami nishon ichida
SHADOW = "#33000000"
DARK_BADGE = (38, 45, 58, 255)   # tungi nishon foni (#262d3a)
DARK_LIGHTEN = 0.3               # tungi uslubda belgi rangi oqqa shuncha yaqinlashadi


def lighten(color: str, k: float) -> str:
    r, g, b = (int(color[i:i + 2], 16) for i in (1, 3, 5))
    return "#%02x%02x%02x" % tuple(round(c + (255 - c) * k) for c in (r, g, b))


def badge(svg_path: str, color: str, scale: int, dark: bool = False) -> Image.Image:
    size = BADGE * scale
    pad = scale  # soya uchun
    img = Image.new("RGBA", (size + pad * 2, size + pad * 2), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.ellipse((pad, pad * 2, pad + size - 1, pad * 2 + size - 1), fill=(0, 0, 0, 60))  # yumshoq soya
    if dark:
        d.ellipse((pad, pad, pad + size - 1, pad + size - 1), fill=DARK_BADGE, outline=(255, 255, 255, 36), width=max(1, scale // 2))
        color = lighten(color, DARK_LIGHTEN)
    else:
        d.ellipse((pad, pad, pad + size - 1, pad + size - 1), fill=(255, 255, 255, 255), outline=(0, 0, 0, 40), width=max(1, scale // 2))
    svg = open(svg_path, encoding="utf-8").read()
    # Maki belgilari qora chiziladi — fill rangini guruh rangiga almashtiramiz
    svg = svg.replace("<svg ", f'<svg fill="{color}" ', 1)
    glyph_px = GLYPH * scale
    png = cairosvg.svg2png(bytestring=svg.encode("utf-8"), output_width=glyph_px, output_height=glyph_px)
    glyph = Image.open(io.BytesIO(png)).convert("RGBA")
    off = pad + (size - glyph_px) // 2
    img.alpha_composite(glyph, (off, off))
    return img


def build(icons_dir: str, out: str, scale: int, dark: bool = False) -> None:
    images = {}
    for name, (maki, color) in ICONS.items():
        path = os.path.join(icons_dir, f"{maki}.svg")
        if not os.path.exists(path):
            raise SystemExit(f"Maki belgisi topilmadi: {maki}.svg ({name})")
        images[name] = badge(path, color, scale, dark)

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
    if len(sys.argv) != 3:
        raise SystemExit(__doc__)
    for dark, out in ((False, sys.argv[2]), (True, sys.argv[2] + "-dark")):
        build(sys.argv[1], out, 1, dark)
        build(sys.argv[1], out, 2, dark)
