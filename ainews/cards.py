"""Headline cards: a 1200×630 image per article, used as its preview image when shared."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

WIDTH, HEIGHT = 1200, 630
MARGIN = 80
PAPER = (250, 247, 240)
INK = (26, 26, 26)
MUTED = (110, 106, 100)
ACCENT = (179, 38, 30)  # --accent in static/style.css
FONT = Path(__file__).resolve().parent.parent / "assets" / "fonts" / "SourceSerif4-Variable.ttf"
AI_LABEL, AI_BADGE = "Redactada por", "IA"


@lru_cache(maxsize=64)
def font(size: int, weight: int) -> ImageFont.FreeTypeFont:
    f = ImageFont.truetype(str(FONT), size)
    f.set_variation_by_axes([weight, min(60, max(8, size))])  # axes: weight, optical size
    return f


def wrap(text: str, f: ImageFont.FreeTypeFont, width: int) -> list[str]:
    lines: list[str] = []
    line = ""
    for word in text.split():
        candidate = f"{line} {word}".strip()
        if f.getlength(candidate) <= width or not line:
            line = candidate
        else:
            lines.append(line)
            line = word
    if line:
        lines.append(line)
    return lines


def fit_headline(title: str, width: int, height: int) -> tuple[ImageFont.FreeTypeFont, list[str], int]:
    """Largest size at which the headline fits the box; the last resort cuts it with an ellipsis."""
    for size in range(72, 38, -4):
        f = font(size, 700)
        lines = wrap(title, f, width)
        line_height = round(size * 1.18)
        if len(lines) * line_height <= height:
            return f, lines, line_height
    f = font(40, 700)
    line_height = round(40 * 1.18)
    lines = wrap(title, f, width)[: height // line_height]
    lines[-1] = lines[-1].rstrip(" ,.;:") + "…"
    return f, lines, line_height


def render_card(title: str, section: str, brand: tuple[str, str, str] | str, date_text: str, path: Path) -> None:
    """brand: the site name, or (before, highlight, after) with the middle part drawn in red."""
    image = Image.new("RGB", (WIDTH, HEIGHT), PAPER)
    draw = ImageDraw.Draw(image)
    draw.rectangle([0, 0, WIDTH, 14], fill=ACCENT)

    draw.text((MARGIN, 62), section.upper(), font=font(28, 650), fill=ACCENT)
    # The AI label travels with the card wherever the article is shared.
    label_font, badge_font = font(26, 600), font(24, 700)
    badge_width = badge_font.getlength(AI_BADGE) + 18
    x = WIDTH - MARGIN - badge_width
    draw.rounded_rectangle([x, 60, x + badge_width, 96], radius=5, fill=ACCENT)
    draw.text((x + 9, 64), AI_BADGE, font=badge_font, fill=PAPER)
    draw.text((x - 14 - label_font.getlength(AI_LABEL), 64), AI_LABEL, font=label_font, fill=INK)

    top, bottom = 120, 500
    f, lines, line_height = fit_headline(title, WIDTH - 2 * MARGIN, bottom - top)
    y = top + (bottom - top - len(lines) * line_height) // 2
    for line in lines:
        draw.text((MARGIN, y), line, font=f, fill=INK)
        y += line_height

    draw.line([MARGIN, 532, WIDTH - MARGIN, 532], fill=INK, width=2)
    x, brand_font = MARGIN, font(34, 700)
    for i, part in enumerate((brand, "", "") if isinstance(brand, str) else brand):
        draw.text((x, 552), part, font=brand_font, fill=ACCENT if i == 1 else INK)
        x += brand_font.getlength(part)
    date_font = font(28, 400)
    draw.text((WIDTH - MARGIN - date_font.getlength(date_text), 557), date_text, font=date_font, fill=MUTED)

    path.parent.mkdir(parents=True, exist_ok=True)
    image.save(path, "PNG", optimize=True)
