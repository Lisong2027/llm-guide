"""生成站点图标（黑金「模型指南」：三根上升金柱 + 顶部星芒 + 下方「模型指南」四字；三套 SVG 同一构图，图文整体收在 maskable 80% 安全圆内）。

产出：
  icons/icon-v2.svg              rounded 512 矢量（浏览器 favicon，带字）
  icons/icon-512-v2.png          rounded 512（manifest any / og:image，带字）
  icons/icon-192-v2.png          rounded 192（manifest any，带字）
  icons/icon-maskable-512-v2.png 全出血 512（manifest maskable，Android 圆形/圆角方形裁切不切字）
  icons/apple-touch-icon-v2.png  全出血 180 RGB（iOS 主屏，带字）
  favicon.ico                 16/32/48/64/128/256（Windows 快捷方式 / 旧浏览器，带字）

用法：python scripts/make_icons.py（需 playwright + 本机 Chrome + Pillow）
"""
import shutil
from pathlib import Path

from PIL import Image
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
ICONS = ROOT / "icons"

DEFS = """  <defs>
    <linearGradient id="bg" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0" stop-color="#1a1408"/>
      <stop offset=".5" stop-color="#0c0b0d"/>
      <stop offset="1" stop-color="#070709"/>
    </linearGradient>
    <radialGradient id="glow" cx=".5" cy=".44" r=".58">
      <stop offset="0" stop-color="#f5c451" stop-opacity=".32"/>
      <stop offset=".55" stop-color="#f5c451" stop-opacity=".07"/>
      <stop offset="1" stop-color="#f5c451" stop-opacity="0"/>
    </radialGradient>
    <linearGradient id="rim" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0" stop-color="#ffe9a8" stop-opacity=".8"/>
      <stop offset=".45" stop-color="#f5c451" stop-opacity=".18"/>
      <stop offset="1" stop-color="#f5c451" stop-opacity=".55"/>
    </linearGradient>
    <linearGradient id="b1" x1="0" y1="1" x2="0" y2="0">
      <stop offset="0" stop-color="#7d5f1e"/>
      <stop offset="1" stop-color="#d6a940"/>
    </linearGradient>
    <linearGradient id="b2" x1="0" y1="1" x2="0" y2="0">
      <stop offset="0" stop-color="#b0862a"/>
      <stop offset="1" stop-color="#f5c451"/>
    </linearGradient>
    <linearGradient id="b3" x1="0" y1="1" x2="0" y2="0">
      <stop offset="0" stop-color="#f5c451"/>
      <stop offset="1" stop-color="#ffe9a8"/>
    </linearGradient>
    <linearGradient id="base" x1="0" y1="0" x2="1" y2="0">
      <stop offset="0" stop-color="#f5c451" stop-opacity="0"/>
      <stop offset=".5" stop-color="#f5c451" stop-opacity=".55"/>
      <stop offset="1" stop-color="#f5c451" stop-opacity="0"/>
    </linearGradient>
    <linearGradient id="txt" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0" stop-color="#fff3c9"/>
      <stop offset=".5" stop-color="#f5c451"/>
      <stop offset="1" stop-color="#d9a441"/>
    </linearGradient>
  </defs>"""

ART = """  <rect x="144" y="332" width="56" height="108" rx="28" fill="url(#b1)"/>
  <rect x="228" y="268" width="56" height="172" rx="28" fill="url(#b2)"/>
  <rect x="312" y="186" width="56" height="254" rx="28" fill="url(#b3)"/>
  <path d="M340 122 Q345 145 368 150 Q345 155 340 178 Q335 155 312 150 Q335 145 340 122 Z" fill="#fff3c9"/>
  <rect x="132" y="454" width="248" height="10" rx="5" fill="url(#base)"/>"""

TEXT = """  <text x="259" y="371" text-anchor="middle" font-family="'Microsoft YaHei','PingFang SC','Noto Sans CJK SC',sans-serif" font-size="76" font-weight="900" letter-spacing="6" fill="url(#txt)" stroke="#f5c451" stroke-width="1.2" paint-order="stroke">模型指南</text>"""

BG_ROUNDED = """  <rect width="512" height="512" rx="112" fill="url(#bg)"/>
  <rect width="512" height="512" rx="112" fill="url(#glow)"/>
  <rect x="10" y="10" width="492" height="492" rx="104" fill="none" stroke="url(#rim)" stroke-width="2.5"/>
"""

BG_BLEED = """  <rect width="512" height="512" fill="url(#bg)"/>
  <rect width="512" height="512" fill="url(#glow)"/>
"""

# 图文上下排：图形缩到 0.58 放上区，文字 76 号放下区；
# 全部落点在以 (256,256) 为心、r=204.8 的 80% 安全圆内（Android maskable 裁切不切字）
ART_STACK = f"""  <g transform="translate(256 90) scale(0.58) translate(-256 -122)">
{ART}
  </g>
{TEXT}
"""


def doc(bg: str, art: str) -> str:
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 512 512" width="512" height="512">\n'
        f"{DEFS}\n{bg}{art}</svg>\n"
    )


SVG_ROUNDED = doc(BG_ROUNDED, ART_STACK)
SVG_BLEED = doc(BG_BLEED, ART_STACK)


def render(svg: str, size: int, out: Path, transparent: bool) -> None:
    with sync_playwright() as p:
        b = p.chromium.launch(channel="chrome", headless=True)
        pg = b.new_page(viewport={"width": size, "height": size}, device_scale_factor=1)
        body = svg.replace('width="512" height="512"', f'width="{size}" height="{size}"')
        pg.set_content(f"<!doctype html><html><body style='margin:0;background:transparent'>{body}</body></html>")
        pg.query_selector("svg").screenshot(path=str(out), omit_background=transparent)
        b.close()


def main() -> None:
    (ICONS / "icon-v2.svg").write_text(SVG_ROUNDED, encoding="utf-8", newline="\n")
    render(SVG_ROUNDED, 512, ICONS / "icon-512-v2.png", transparent=True)
    render(SVG_ROUNDED, 192, ICONS / "icon-192-v2.png", transparent=True)
    render(SVG_BLEED, 512, ICONS / "icon-maskable-512-v2.png", transparent=False)
    render(SVG_BLEED, 180, ICONS / "apple-touch-icon-v2.png", transparent=False)
    Image.open(ICONS / "apple-touch-icon-v2.png").convert("RGB").save(ICONS / "apple-touch-icon-v2.png", optimize=True)
    tmp = ROOT / ".workbuddy" / "tmp" / "icon-256.png"
    tmp.parent.mkdir(parents=True, exist_ok=True)
    render(SVG_BLEED, 256, tmp, transparent=False)
    Image.open(tmp).convert("RGBA").save(
        ROOT / "favicon.ico", sizes=[(16, 16), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)]
    )
    shutil.copyfile(ROOT / "favicon.ico", ROOT / "favicon-v2.ico")
    for f in ("icon-v2.svg", "icon-192-v2.png", "icon-512-v2.png", "icon-maskable-512-v2.png", "apple-touch-icon-v2.png"):
        print(f"[icon] icons/{f}  {(ICONS / f).stat().st_size} B")
    print(f"[icon] favicon.ico  {(ROOT / 'favicon.ico').stat().st_size} B")


if __name__ == "__main__":
    main()
