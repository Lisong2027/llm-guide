# 生成 PWA 图标 PNG（icon-192.png / icon-512.png），设计与 assets/icons/icon.svg 一致。
# 用法：python scripts/make-icons.py
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "assets" / "icons"
S = 1024  # 工作分辨率


def vgrad(size, top, bottom):
    w, h = size
    strip = Image.new("RGB", (1, h))
    px = strip.load()
    for y in range(h):
        t = y / max(1, h - 1)
        px[0, y] = tuple(round(top[i] + (bottom[i] - top[i]) * t) for i in range(3))
    return strip.resize((w, h))


def rounded_mask(size, radius):
    m = Image.new("L", size, 0)
    ImageDraw.Draw(m).rounded_rectangle([0, 0, size[0] - 1, size[1] - 1], radius, fill=255)
    return m


def bar(w, h, top, bottom):
    grad = vgrad((w, h), top, bottom)
    mask = Image.new("L", (w, h), 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, w - 1, h - 1], radius=w // 2, fill=255)
    layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    layer.paste(grad, (0, 0), mask)
    return layer


def main():
    k = S / 512
    img = vgrad((S, S), (14, 20, 48), (5, 6, 13)).convert("RGBA")

    # 光斑
    glow = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(glow)
    for cx, cy, r, color in [
        (120, 110, 230, (34, 211, 238, 120)),
        (410, 420, 240, (168, 85, 247, 110)),
    ]:
        d.ellipse(
            [int((cx - r) * k), int((cy - r) * k), int((cx + r) * k), int((cy + r) * k)],
            fill=color,
        )
    glow = glow.filter(ImageFilter.GaussianBlur(110 * k))
    img.alpha_composite(glow)

    # 三根柱
    for x, y, w, h, top, bottom in [
        (146, 300, 56, 120, (14, 165, 233), (34, 211, 238)),
        (228, 236, 56, 184, (79, 124, 255), (129, 140, 248)),
        (310, 160, 56, 260, (168, 85, 247), (232, 121, 249)),
    ]:
        layer = bar(round(w * k), round(h * k), top, bottom)
        img.alpha_composite(layer, (round(x * k), round(y * k)))

    # 基线
    base = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    ImageDraw.Draw(base).rounded_rectangle(
        [round(146 * k), round(438 * k), round(366 * k), round(448 * k)], radius=round(5 * k), fill=(255, 255, 255, 40)
    )
    img.alpha_composite(base)

    # 圆角裁切
    img.putalpha(rounded_mask((S, S), round(112 * k)))

    for size in (512, 192):
        out = img.resize((size, size), Image.LANCZOS)
        out.save(OUT / f"icon-{size}.png", optimize=True)
        print("wrote", OUT / f"icon-{size}.png")


if __name__ == "__main__":
    main()
