#!/usr/bin/env python3
"""🌍 세계(글로벌클리너) 아이콘 — 앱 패밀리 공통 규격(딥 그라디언트 + 골드 엠블럼).
출력: icons/icon-192.png · icon-512.png · icon-180.png(사과) · icon-maskable-512.png
"""
import os
from PIL import Image, ImageDraw

S = 4
BASE = 512 * S
OUT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "icons")

GOLD_L = (245, 226, 174)
GOLD = (233, 201, 118)
GOLD_D = (176, 139, 53)
NAVY_T = (22, 45, 78)
NAVY_B = (6, 16, 33)
MINT = (124, 232, 176)


def lerp(a, b, t):
    return tuple(int(round(a[i] + (b[i] - a[i]) * t)) for i in range(3))


def vgrad(size, top, bottom):
    img = Image.new("RGB", (size, size), top)
    d = ImageDraw.Draw(img)
    for y in range(size):
        d.line([(0, y), (size, y)], fill=lerp(top, bottom, y / max(1, size - 1)))
    return img


def rounded_mask(size, radius):
    m = Image.new("L", (size, size), 0)
    ImageDraw.Draw(m).rounded_rectangle([0, 0, size - 1, size - 1], radius=radius, fill=255)
    return m


def ring(d, cx, cy, r, w, color):
    d.ellipse([cx - r, cy - r, cx + r, cy + r], outline=color, width=w)


def build(size, maskable=False):
    g = BASE
    img = vgrad(g, NAVY_T, NAVY_B)
    d = ImageDraw.Draw(img)
    cx = cy = g // 2

    # 금색 테두리(둥근 사각) — maskable 은 안전영역 안으로 줄인다
    pad = int(g * (0.14 if maskable else 0.035))
    d.rounded_rectangle([pad, pad, g - pad, g - pad], radius=int(g * 0.22), outline=GOLD, width=int(g * 0.016))

    # 지구 — 골드 링 + 경선/위선
    r = int(g * (0.24 if maskable else 0.29))
    ring(d, cx, cy, r, int(g * 0.020), GOLD)
    d.ellipse([cx - int(r * 0.40), cy - r, cx + int(r * 0.40), cy + r], outline=GOLD_D, width=int(g * 0.009))
    d.ellipse([cx - int(r * 0.78), cy - r, cx + int(r * 0.78), cy + r], outline=GOLD_D, width=int(g * 0.006))
    for k in (-0.45, 0.0, 0.45):
        y = cy + int(r * k)
        half = (r * r - (r * k) ** 2) ** 0.5
        d.line([(cx - half, y), (cx + half, y)], fill=GOLD_D, width=int(g * 0.007))

    # 민트 궤도 — '돌고 있다'는 표시
    d.arc([cx - int(r * 1.42), cy - int(r * 1.42), cx + int(r * 1.42), cy + int(r * 1.42)],
          start=196, end=330, fill=MINT, width=int(g * 0.015))

    # 작은 별(수익 지점)
    def star(sx, sy, sr, color):
        d.polygon([(sx, sy - sr), (sx + sr * 0.24, sy - sr * 0.24), (sx + sr, sy),
                   (sx + sr * 0.24, sy + sr * 0.24), (sx, sy + sr),
                   (sx - sr * 0.24, sy + sr * 0.24), (sx - sr, sy),
                   (sx - sr * 0.24, sy - sr * 0.24)], fill=color)

    star(int(cx + r * 1.18), int(cy - r * 0.95), int(g * 0.030), GOLD_L)
    star(int(cx - r * 1.05), int(cy + r * 1.05), int(g * 0.020), MINT)

    if not maskable:
        img = img.convert("RGBA")
        img.putalpha(rounded_mask(g, int(g * 0.235)))
    else:
        img = img.convert("RGBA")

    return img.resize((size, size), Image.LANCZOS)


def main():
    os.makedirs(OUT, exist_ok=True)
    for name, size, mk in [
        ("icon-192.png", 192, False),
        ("icon-512.png", 512, False),
        ("icon-180.png", 180, False),
        ("icon-maskable-512.png", 512, True),
    ]:
        p = os.path.join(OUT, name)
        build(size, mk).save(p, "PNG", optimize=True)
        print("✅", p, os.path.getsize(p), "bytes")


if __name__ == "__main__":
    main()
