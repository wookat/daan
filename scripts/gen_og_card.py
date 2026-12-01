"""生成社交分享品牌卡 og-card.png（1200x630，Suzhe UI 克制编辑风）。

用法: python3 scripts/gen_og_card.py
输出:
  - frontend-uni/src/static/og-card.png
  - landing/lp-assets/og-card.png
"""

from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
FONT = ROOT / "backend" / "app" / "fonts" / "NotoSansSC-Bold.ttf"
OUT_APP = ROOT / "frontend-uni" / "src" / "static" / "og-card.png"
OUT_LP = ROOT / "landing" / "lp-assets" / "og-card.png"
MARK_PNG = ROOT / "brand" / "mark-blue.png"

W, H = 1200, 630
PAPER = (0xFA, 0xF9, 0xF5)       # Suzhe UI Editorial warm ivory paper
INK = (0x1D, 0x1D, 0x1F)         # Primary near-black
INK_2 = (0x6E, 0x6E, 0x73)       # Secondary grey
INK_3 = (0x86, 0x86, 0x8B)       # Caption grey
LINE = (0xE5, 0xE5, 0xEA)        # Hairline divider
BRAND = (0x2E, 0x5B, 0xFF)       # Single restrained brand accent


def draw_mark(im: Image.Image, x: float, y: float, size: float) -> None:
    """答岸单色透明「对勾旗上岸」标（无圆角衬底）。"""
    mark = Image.open(MARK_PNG).convert("RGBA")
    scale = size / mark.width
    resized = mark.resize((round(mark.width * scale), round(mark.height * scale)), Image.LANCZOS)
    im.paste(resized, (round(x), round(y)), resized)


def main() -> None:
    im = Image.new("RGB", (W, H), PAPER)
    d = ImageDraw.Draw(im)

    # 顶部品牌行：单色透明标 + 答岸字标 + 极克制英文标识
    draw_mark(im, 96, 84, 72)

    f_brand = ImageFont.truetype(str(FONT), 46)
    f_kicker = ImageFont.truetype(str(FONT), 22)
    f_hero = ImageFont.truetype(str(FONT), 64)
    f_sub = ImageFont.truetype(str(FONT), 30)
    f_meta = ImageFont.truetype(str(FONT), 24)

    d.text((184, 86), "答岸", font=f_brand, fill=INK)
    d.text((292, 104), "D A A N", font=f_kicker, fill=INK_3)

    # 核心两段式主标（墨色 + 灰阶副句）
    d.text((96, 212), "把每一道错题，", font=f_hero, fill=INK)
    d.text((96, 294), "讲成下次不再错。", font=f_hero, fill=BRAND)

    # 多端与规模说明（无花哨气泡堆砌）
    d.text(
        (96, 404),
        "手机 · iPad 平板双栏 · 电脑网页全端免费互通",
        font=f_sub,
        fill=INK,
    )
    d.text(
        (96, 456),
        "16.5万+ 行测申论题库 · 600+ 套真题整卷 · 花生十三六段式 AI 讲解 · 错题本",
        font=f_meta,
        fill=INK_2,
    )

    # 底部细线与域名锚点
    d.line((96, 528, W - 96, 528), fill=LINE, width=2)
    d.text((96, 550), "kaogong.zalize.com", font=f_meta, fill=BRAND)
    d.text((W - 96 - d.textlength("免注册打开即练 · 云端同步", font=f_meta), 550), "免注册打开即练 · 云端同步", font=f_meta, fill=INK_3)

    for out in (OUT_APP, OUT_LP):
        out.parent.mkdir(parents=True, exist_ok=True)
        im.save(out, optimize=True)
        print("written:", out, out.stat().st_size, "bytes")


if __name__ == "__main__":
    main()
