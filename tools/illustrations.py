"""Draws the section illustrations used when an article has no real photo.

Flat, geometric SVG in the site's palette. No people, faces, text, logos or flags:
they are generic images for a section, never a depiction of a news event.

    python tools/illustrations.py      # writes static/illustrations/<section>-<n>.svg
"""

from __future__ import annotations

import math
from pathlib import Path

W, H = 1200, 800
OUT = Path(__file__).resolve().parent.parent / "static" / "illustrations"

INK = "#1f2430"
RED = "#b3261e"
TERRA = "#c8553d"
OCHRE = "#e0a33a"
BLUE = "#3d5a80"
SKY = "#98c1d9"
SAGE = "#84a98c"
GREEN = "#4f7d5c"
CREAM = "#faf7f0"
SAND = "#efe6d5"


def svg(bg: str, body: str) -> str:
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}">'
            f'<rect width="{W}" height="{H}" fill="{bg}"/>{body}</svg>\n')


def circle(x, y, r, fill, extra=""):
    return f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{r:.1f}" fill="{fill}" {extra}/>'


def rect(x, y, w, h, fill, rx=0, extra=""):
    return f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" rx="{rx}" fill="{fill}" {extra}/>'


def line(x1, y1, x2, y2, stroke, width, extra=""):
    return (f'<line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" stroke="{stroke}" '
            f'stroke-width="{width}" stroke-linecap="round" {extra}/>')


def path(d, fill="none", stroke="none", width=0, extra=""):
    return f'<path d="{d}" fill="{fill}" stroke="{stroke}" stroke-width="{width}" stroke-linecap="round" stroke-linejoin="round" {extra}/>'


def poly(points, fill, extra=""):
    pts = " ".join(f"{x:.1f},{y:.1f}" for x, y in points)
    return f'<polygon points="{pts}" fill="{fill}" {extra}/>'


# -- España ---------------------------------------------------------------------------

def espana_1():
    """Hemicycle of seats."""
    cx, cy = 600, 630
    rows = [INK, BLUE, SKY, BLUE, INK, BLUE, SKY]  # coloured by row, not by side: no hint of real parties
    out = [circle(950, 190, 90, OCHRE, 'opacity="0.35"')]
    for row in range(7):
        r = 170 + row * 52
        n = int(math.pi * r / 40)
        for i in range(n + 1):
            a = math.pi - math.pi * i / n
            colour = rows[row]
            out.append(circle(cx + r * math.cos(a), cy - r * math.sin(a), 13, colour))
    out.append(rect(0, 660, W, 140, "#e3d6bd"))
    out.append(rect(520, 580, 160, 80, INK, rx=6))
    out.append(rect(545, 565, 110, 18, OCHRE, rx=4))
    return svg(SAND, "".join(out))


def espana_2():
    """Classical institution building."""
    out = [circle(860, 230, 120, OCHRE, 'opacity="0.5"'), rect(0, 640, W, 160, "#e3d6bd")]
    out.append(poly([(300, 300), (600, 160), (900, 300)], RED))
    out.append(poly([(360, 285), (600, 180), (840, 285)], "#d9493f"))
    out.append(rect(290, 300, 620, 34, INK))
    for i in range(6):
        x = 335 + i * 104
        out.append(rect(x, 334, 46, 250, CREAM))
        out.append(rect(x - 8, 334, 62, 14, "#e8dfcf"))
        out.append(rect(x - 8, 572, 62, 14, "#e8dfcf"))
        for k in range(3):
            out.append(line(x + 11 + k * 12, 352, x + 11 + k * 12, 566, "#e6dccb", 3))
    for i, w in enumerate((660, 700, 740)):
        out.append(rect(600 - w / 2, 586 + i * 18, w, 18, INK if i == 0 else BLUE))
    return svg(SAND, "".join(out))


def espana_3():
    """Scales of justice and law books."""
    out = [circle(600, 380, 300, "#e9dcc3")]
    out.append(rect(588, 200, 24, 400, INK, rx=8))
    out.append(rect(500, 590, 200, 34, INK, rx=8))
    out.append(circle(600, 196, 22, OCHRE))
    out.append(path("M 330 270 L 870 250", stroke=INK, width=16))
    for x, y, dy in ((360, 268, 0), (840, 252, -24)):
        out.append(path(f"M {x} {y} L {x - 70} {y + 180 + dy} M {x} {y} L {x + 70} {y + 180 + dy}", stroke=INK, width=4))
        out.append(path(f"M {x - 110} {y + 180 + dy} A 110 46 0 0 0 {x + 110} {y + 180 + dy} Z", fill=RED if x < 600 else OCHRE))
    for i, (c, w) in enumerate(((BLUE, 260), (RED, 230), (SAGE, 250))):
        out.append(rect(200 + (i % 2) * 20, 640 - i * 46, w, 42, c, rx=6))
        out.append(rect(214 + (i % 2) * 20, 650 - i * 46, w - 28, 6, CREAM, rx=3))
    return svg(SAND, "".join(out))


# -- Economía -------------------------------------------------------------------------

def economia_1():
    """Bar chart with a rising line."""
    out = [rect(150, 120, 900, 560, CREAM, rx=18)]
    for i in range(5):
        out.append(line(210, 220 + i * 100, 1000, 220 + i * 100, "#dfe6ee", 3))
    heights = [140, 190, 170, 250, 300, 360]
    for i, h in enumerate(heights):
        out.append(rect(240 + i * 125, 620 - h, 80, h, BLUE if i < 5 else RED, rx=6))
    pts = [(280 + i * 125, 560 - h * 0.9) for i, h in enumerate(heights)]
    out.append(path("M " + " L ".join(f"{x:.0f} {y:.0f}" for x, y in pts), stroke=OCHRE, width=12))
    for x, y in pts:
        out.append(circle(x, y, 14, CREAM, f'stroke="{OCHRE}" stroke-width="8"'))
    out.append(line(210, 620, 1000, 620, INK, 6))
    return svg("#e3ecf2", "".join(out))


def economia_2():
    """Coin stacks in front of a calendar page."""
    out = [rect(560, 130, 460, 470, CREAM, rx=20), rect(560, 130, 460, 90, RED, rx=20), rect(560, 190, 460, 30, RED)]
    for k in range(2):
        out.append(rect(650 + k * 240, 105, 26, 70, INK, rx=12))
    for r in range(4):
        for c in range(6):
            fill = OCHRE if (r, c) == (2, 3) else "#e4e9ef"
            out.append(rect(590 + c * 70, 250 + r * 82, 52, 60, fill, rx=8))
    for sx, n in ((220, 7), (370, 11), (520, 5)):
        for i in range(n):
            y = 660 - i * 34
            out.append(f'<ellipse cx="{sx}" cy="{y + 12}" rx="78" ry="26" fill="#b9832a"/>')
            out.append(f'<ellipse cx="{sx}" cy="{y}" rx="78" ry="26" fill="{OCHRE}"/>')
        top = 660 - (n - 1) * 34
        out.append(f'<ellipse cx="{sx}" cy="{top}" rx="50" ry="16" fill="none" stroke="#b9832a" stroke-width="5"/>')
    return svg("#e3ecf2", "".join(out))


def economia_3():
    """Container ship and crane."""
    out = [circle(980, 170, 80, OCHRE, 'opacity="0.6"'), rect(0, 600, W, 200, BLUE)]
    for i in range(4):
        out.append(path(f"M {80 + i * 280} {660 + (i % 2) * 50} q 40 -16 80 0 t 80 0", stroke=SKY, width=6))
    out.append(path("M 170 470 L 1010 470 L 940 600 L 230 600 Z", fill=INK))
    colours = [RED, OCHRE, SAGE, TERRA, SKY, BLUE]
    for row in range(3):
        for col in range(7):
            c = colours[(row * 3 + col) % len(colours)]
            x, y = 250 + col * 100, 410 - row * 62
            out.append(rect(x, y, 92, 56, c, rx=3))
            for k in range(4):
                out.append(line(x + 18 + k * 19, y + 8, x + 18 + k * 19, y + 48, "#00000022", 4))
    out.append(rect(860, 330, 90, 140, CREAM, rx=6))
    out.append(rect(875, 350, 60, 20, SKY, rx=3))
    out.append(rect(1060, 130, 26, 470, OCHRE))
    out.append(path("M 1073 140 L 700 140 L 700 170 L 1073 170", fill=OCHRE))
    out.append(line(760, 170, 760, 260, INK, 4))
    out.append(rect(735, 260, 50, 22, INK, rx=3))
    return svg("#e3ecf2", "".join(out))


# -- Sociedad -------------------------------------------------------------------------

def sociedad_1():
    """Row of houses and trees."""
    out = [circle(180, 160, 70, OCHRE, 'opacity="0.55"'), rect(0, 600, W, 200, "#e6d2c6")]
    houses = [(110, 230, 260, TERRA), (350, 200, 330, BLUE), (560, 240, 240, OCHRE), (810, 210, 300, SAGE)]
    for x, w, h, c in houses:
        top = 600 - h
        out.append(rect(x, top, w, h, c))
        out.append(poly([(x - 14, top), (x + w / 2, top - 90), (x + w + 14, top)], INK))
        for r in range(max(1, (h - 110) // 80)):
            for k in range(2):
                out.append(rect(x + 30 + k * (w - 110), top + 30 + r * 80, 50, 50, CREAM, rx=4))
        out.append(rect(x + w / 2 - 28, 600 - 100, 56, 100, INK, rx=4))
    for tx in (60, 1080):
        out.append(rect(tx - 8, 500, 16, 100, "#6b4f3a"))
        out.append(circle(tx, 470, 60, GREEN))
    return svg("#f1e4dc", "".join(out))


def sociedad_2():
    """Open book, stacked books and pencil."""
    out = [circle(600, 400, 300, "#ead2c4")]
    out.append(path("M 600 330 C 520 280 360 280 260 320 L 260 600 C 360 560 520 560 600 610 Z", fill=CREAM))
    out.append(path("M 600 330 C 680 280 840 280 940 320 L 940 600 C 840 560 680 560 600 610 Z", fill="#f3eee3"))
    out.append(line(600, 330, 600, 610, "#d8cdb9", 4))
    for i in range(6):
        out.append(path(f"M 300 {370 + i * 36} C 380 {350 + i * 36} 500 {350 + i * 36} 560 {375 + i * 36}", stroke="#d8cdb9", width=6))
        out.append(path(f"M 640 {375 + i * 36} C 700 {350 + i * 36} 820 {350 + i * 36} 900 {370 + i * 36}", stroke="#d8cdb9", width=6))
    out.append(path("M 260 600 C 360 560 520 560 600 610 C 680 560 840 560 940 600 L 940 625 C 840 585 680 590 600 640 C 520 590 360 585 260 625 Z", fill=TERRA))
    for i, (c, w) in enumerate(((BLUE, 300), (SAGE, 270), (RED, 320))):
        out.append(rect(780 + i * 6, 690 - i * 40, w, 38, c, rx=6))
    out.append(f'<g transform="rotate(-35 300 690)">{rect(150, 670, 300, 34, OCHRE, rx=4)}'
               f'{poly([(450, 670), (500, 687), (450, 704)], "#f3d9a8")}{poly([(485, 682), (500, 687), (485, 692)], INK)}'
               f'{rect(130, 670, 26, 34, RED, rx=4)}</g>')
    return svg("#f1e4dc", "".join(out))


def sociedad_3():
    """Heart with pulse line and medical cross."""
    out = [rect(0, 0, W, H, "#f1e4dc")]
    out.append(path("M 600 680 C 380 540 260 430 260 320 C 260 220 340 160 420 160 C 500 160 560 210 600 270 "
                    "C 640 210 700 160 780 160 C 860 160 940 220 940 320 C 940 430 820 540 600 680 Z", fill=RED))
    out.append(path("M 120 420 L 400 420 L 450 330 L 520 520 L 590 280 L 650 460 L 700 420 L 1080 420", stroke=CREAM, width=18))
    out.append(path("M 120 420 L 260 420 M 940 420 L 1080 420", stroke=INK, width=18))
    out.append(rect(930, 560, 150, 150, CREAM, rx=24))
    out.append(rect(985, 585, 40, 100, TERRA, rx=6))
    out.append(rect(955, 615, 100, 40, TERRA, rx=6))
    return svg("#f1e4dc", "".join(out))


# -- Internacional ----------------------------------------------------------------------

def internacional_1():
    """Globe with meridians and an orbit of connections."""
    out = [circle(600, 400, 250, BLUE)]
    for k in (60, 130, 200):
        out.append(f'<ellipse cx="600" cy="400" rx="{k}" ry="250" fill="none" stroke="{SKY}" stroke-width="5"/>')
    for dy in (-180, -90, 0, 90, 180):
        half = math.sqrt(max(0, 250 ** 2 - dy ** 2))
        out.append(line(600 - half, 400 + dy, 600 + half, 400 + dy, SKY, 5))
    out.append(circle(600, 400, 250, "none", f'stroke="{INK}" stroke-width="10"'))
    out.append('<ellipse cx="600" cy="400" rx="430" ry="120" fill="none" stroke="#2c3a4f" stroke-width="6" '
               'stroke-dasharray="4 22" transform="rotate(-18 600 400)"/>')
    for a, c in ((200, RED), (300, OCHRE), (20, SAGE), (110, TERRA)):
        t = math.radians(a)
        x, y = 430 * math.cos(t), 120 * math.sin(t)
        r = math.radians(-18)
        out.append(circle(600 + x * math.cos(r) - y * math.sin(r), 400 + x * math.sin(r) + y * math.cos(r), 22, c))
    return svg("#e4ece6", "".join(out))


def internacional_2():
    """Flight paths between points over a dotted map."""
    out = []
    for r in range(13):
        for c in range(23):
            x, y = 60 + c * 50, 90 + r * 52
            if (math.sin(c * 0.55) + math.cos(r * 0.7) + math.sin((c + r) * 0.3)) > 0.2:
                out.append(circle(x, y, 7, "#b8cbbd"))
    points = [(230, 560, RED), (600, 300, OCHRE), (980, 480, BLUE), (820, 190, TERRA)]
    for (x1, y1, _), (x2, y2, _) in ((points[0], points[1]), (points[1], points[2]), (points[1], points[3]), (points[0], points[2])):
        mx, my = (x1 + x2) / 2, min(y1, y2) - 140
        out.append(path(f"M {x1} {y1} Q {mx} {my} {x2} {y2}", stroke=INK, width=5, extra='stroke-dasharray="14 12"'))
    for x, y, c in points:
        out.append(circle(x, y, 26, c))
        out.append(circle(x, y, 10, CREAM))
    out.append(f'<g transform="translate(420 300) rotate(-25)">{poly([(0, 0), (90, 30), (0, 60), (18, 30)], CREAM)}'
               f'{poly([(0, 0), (90, 30), (18, 30)], "#dfe5e0")}</g>')
    return svg("#e4ece6", "".join(out))


def internacional_3():
    """Summit table seen from above."""
    out = [circle(600, 400, 330, "#d3e0d6")]
    for i in range(10):
        a = 2 * math.pi * i / 10
        x, y = 600 + 290 * math.cos(a), 400 + 290 * math.sin(a)
        out.append(f'<g transform="rotate({math.degrees(a) + 90:.1f} {x:.1f} {y:.1f})">{rect(x - 40, y - 26, 80, 52, BLUE, rx=14)}</g>')
    out.append(circle(600, 400, 230, CREAM))
    out.append(circle(600, 400, 230, "none", f'stroke="{INK}" stroke-width="8"'))
    out.append(circle(600, 400, 70, SAGE))
    for i in range(10):
        a = 2 * math.pi * i / 10
        x, y = 600 + 175 * math.cos(a), 400 + 175 * math.sin(a)
        out.append(f'<g transform="rotate({math.degrees(a) + 90:.1f} {x:.1f} {y:.1f})">{rect(x - 24, y - 16, 48, 32, "#e6e1d6", rx=3)}'
                   f'{line(x, y - 16, x, y - 40, INK, 4)}{circle(x, y - 42, 6, RED)}</g>')
    return svg("#e4ece6", "".join(out))


# -- Cultura --------------------------------------------------------------------------

def cultura_1():
    """Theatre stage with curtains and spotlight."""
    out = [rect(0, 0, W, H, "#2b2233")]
    out.append(poly([(470, 0), (730, 0), (900, 640), (300, 640)], OCHRE, 'opacity="0.25"'))
    out.append(f'<ellipse cx="600" cy="640" rx="300" ry="50" fill="{OCHRE}" opacity="0.55"/>')
    out.append(rect(0, 640, W, 160, "#6b3a2a"))
    out.append(rect(0, 630, W, 20, "#8a4b34"))
    for side in (0, 1):
        for i in range(5):
            x = (i * 60) if side == 0 else (W - 60 - i * 60)
            out.append(path(f"M {x} 0 L {x + 60} 0 L {x + 60 + (30 if side == 0 else -30) * (5 - i) / 5} 640 L {x} 640 Z",
                            fill=RED if i % 2 == 0 else "#951f19"))
    out.append(rect(0, 0, W, 90, "#951f19"))
    for i in range(12):
        out.append(path(f"M {i * 100} 90 q 50 50 100 0", fill="#951f19"))
    return svg("#2b2233", "".join(out))


def cultura_2():
    """Film strip and musical notes."""
    out = [f'<g transform="rotate(-12 600 400)">{rect(80, 250, 1040, 260, INK, rx=10)}']
    for i in range(20):
        out.append(rect(100 + i * 52, 266, 30, 22, "#f2e6cf", rx=4))
        out.append(rect(100 + i * 52, 472, 30, 22, "#f2e6cf", rx=4))
    for i, c in enumerate((TERRA, SKY, OCHRE, SAGE)):
        out.append(rect(120 + i * 250, 305, 220, 150, c, rx=6))
    out.append("</g>")
    for x, y, c in ((260, 640, RED), (900, 170, BLUE)):
        out.append(f'<ellipse cx="{x}" cy="{y}" rx="38" ry="28" fill="{c}" transform="rotate(-20 {x} {y})"/>')
        out.append(rect(x + 26, y - 170, 14, 170, c))
        out.append(path(f"M {x + 40} {y - 170} q 70 30 60 110 q -10 -60 -60 -60 Z", fill=c))
    out.append(f'<ellipse cx="1000" cy="690" rx="34" ry="25" fill="{INK}" transform="rotate(-20 1000 690)"/>'
               f'<ellipse cx="1110" cy="660" rx="34" ry="25" fill="{INK}" transform="rotate(-20 1110 660)"/>')
    out.append(rect(1022, 530, 12, 160, INK) + rect(1132, 500, 12, 160, INK))
    out.append(poly([(1022, 530), (1144, 500), (1144, 530), (1022, 560)], INK))
    return svg("#f2e6cf", "".join(out))


def cultura_3():
    """Painter's palette, brush and empty frame."""
    out = [rect(640, 130, 400, 500, "#a0703f", rx=6), rect(670, 160, 340, 440, CREAM),
           poly([(670, 600), (790, 420), (870, 520), (930, 450), (1010, 600)], SAGE), circle(930, 250, 40, OCHRE)]
    out.append(path("M 250 300 C 330 220 520 230 570 330 C 610 420 520 450 540 520 C 560 600 430 660 320 620 "
                    "C 190 580 160 400 250 300 Z", fill="#e7c88f"))
    out.append(circle(350, 560, 34, "#f2e6cf"))
    for x, y, c in ((300, 360, RED), (390, 310, BLUE), (480, 330, OCHRE), (250, 450, SAGE), (500, 420, TERRA)):
        out.append(circle(x, y, 30, c))
    out.append(f'<g transform="rotate(35 460 560)">{rect(300, 545, 300, 26, INK, rx=12)}{rect(590, 541, 50, 34, "#b0b0b0", rx=4)}'
               f'{path("M 640 541 L 700 558 L 640 575 Z", fill=RED)}</g>')
    return svg("#f2e6cf", "".join(out))


# -- Deportes -------------------------------------------------------------------------

def deportes_1():
    """Football pitch from above with ball."""
    out = []
    for i in range(10):
        out.append(rect(i * 120, 0, 120, H, "#5b9a68" if i % 2 else "#4f8c5d"))
    w = 'stroke="#f4f4ee" stroke-width="8" fill="none"'
    out.append(f'<rect x="80" y="80" width="1040" height="640" {w}/>')
    out.append(line(600, 80, 600, 720, "#f4f4ee", 8))
    out.append(f'<circle cx="600" cy="400" r="110" {w}/>')
    for x, d in ((80, 1), (1120, -1)):
        out.append(f'<rect x="{min(x, x + d * 170)}" y="230" width="170" height="340" {w}/>')
        out.append(f'<rect x="{min(x, x + d * 60)}" y="320" width="60" height="160" {w}/>')
    out.append(circle(760, 300, 46, CREAM))
    out.append(poly([(760 + 18 * math.cos(math.radians(a)), 300 + 18 * math.sin(math.radians(a))) for a in range(-90, 270, 72)], INK))
    out.append(f'<ellipse cx="770" cy="352" rx="40" ry="10" fill="#00000033"/>')
    return svg("#4f8c5d", "".join(out))


def deportes_2():
    """Running track curve."""
    out = [rect(0, 0, W, H, "#dfeee2")]
    for i in range(8):
        r = 700 - i * 60
        out.append(f'<circle cx="1200" cy="800" r="{r}" fill="{TERRA if i % 2 == 0 else "#b84a34"}"/>')
    out.append(f'<circle cx="1200" cy="800" r="220" fill="{GREEN}"/>')
    for i in range(9):
        out.append(f'<circle cx="1200" cy="800" r="{700 - i * 60}" fill="none" stroke="#f4f4ee" stroke-width="5"/>')
    for i in range(8):
        r = 670 - i * 60
        a = math.radians(205 + i * 4)
        x, y = 1200 + r * math.cos(a), 800 + r * math.sin(a)
        out.append(rect(x - 18, y - 6, 36, 12, CREAM, rx=3, extra=f'transform="rotate({math.degrees(a) + 90:.0f} {x:.0f} {y:.0f})"'))
    return svg("#dfeee2", "".join(out))


def deportes_3():
    """Basketball hoop and the arc of a shot."""
    out = [rect(0, 620, W, 180, "#d99a5b"), line(0, 700, W, 700, CREAM, 6)]
    out.append(rect(860, 120, 260, 180, CREAM, rx=6, extra=f'stroke="{INK}" stroke-width="8"'))
    out.append(rect(930, 190, 120, 90, "none", extra=f'stroke="{RED}" stroke-width="7"'))
    out.append(rect(1100, 200, 24, 420, INK))
    out.append(f'<ellipse cx="960" cy="300" rx="70" ry="14" fill="none" stroke="{RED}" stroke-width="9"/>')
    for i in range(6):
        out.append(line(896 + i * 26, 304, 906 + i * 20, 390, "#f4f4ee", 4))
    out.append(path("M 220 520 Q 560 -40 940 270", stroke=INK, width=6, extra='stroke-dasharray="6 26"'))
    out.append(circle(220, 520, 62, "#e2762e"))
    out.append(path("M 158 520 L 282 520 M 220 458 L 220 582 M 176 476 Q 210 520 176 564 M 264 476 Q 230 520 264 564",
                    stroke=INK, width=5))
    return svg("#f2e8dc", "".join(out))


# -- Ciencia y tecnología -----------------------------------------------------------------

def ciencia_1():
    """Atom."""
    out = [circle(600, 400, 330, "#26344b")]
    for angle in (0, 60, 120):
        out.append(f'<ellipse cx="600" cy="400" rx="300" ry="100" fill="none" stroke="{SKY}" stroke-width="7" transform="rotate({angle} 600 400)"/>')
    for (dx, dy, c) in ((0, 0, RED), (-26, -18, OCHRE), (24, -20, RED), (-18, 26, OCHRE), (26, 20, TERRA), (0, -40, TERRA)):
        out.append(circle(600 + dx, 400 + dy, 30, c))
    for angle, t, c in ((0, 30, OCHRE), (60, 200, CREAM), (120, 320, SAGE)):
        a, r = math.radians(t), math.radians(angle)
        x, y = 300 * math.cos(a), 100 * math.sin(a)
        out.append(circle(600 + x * math.cos(r) - y * math.sin(r), 400 + x * math.sin(r) + y * math.cos(r), 20, c))
    for x, y in ((120, 120), (1080, 160), (160, 680), (1040, 650), (980, 90), (90, 420)):
        out.append(circle(x, y, 5, CREAM, 'opacity="0.7"'))
    return svg("#1c2638", "".join(out))


def ciencia_2():
    """Circuit board and chip."""
    out = []
    traces = [((600, 330), (600, 120), (300, 120)), ((660, 330), (660, 200), (1000, 200)),
              ((540, 470), (540, 640), (220, 640)), ((660, 470), (660, 600), (950, 600), (950, 700)),
              ((730, 380), (1050, 380)), ((730, 430), (880, 430), (880, 520), (1100, 520)),
              ((470, 380), (150, 380), (150, 260)), ((470, 430), (330, 430), (330, 540))]
    for t in traces:
        out.append(path("M " + " L ".join(f"{x} {y}" for x, y in t), stroke=SAGE, width=8))
        out.append(circle(*t[-1], 14, OCHRE))
        out.append(circle(*t[-1], 6, "#1c2638"))
    out.append(rect(470, 330, 260, 140, INK, rx=12))
    out.append(rect(500, 355, 200, 90, "#2f3b52", rx=8))
    for i in range(6):
        for y in (318, 470):
            out.append(rect(492 + i * 38, y, 16, 12, "#c9ced6"))
    out.append(circle(600, 400, 20, RED))
    return svg("#1c2638", "".join(out))


def ciencia_3():
    """Rocket, ringed planet and satellite."""
    out = []
    for x, y, r in ((120, 100, 4), (300, 220, 3), (520, 90, 5), (1040, 120, 3), (1120, 320, 4), (860, 60, 3),
                    (180, 520, 3), (420, 660, 4), (720, 720, 3), (1080, 620, 5), (60, 300, 3)):
        out.append(circle(x, y, r, CREAM))
    out.append(circle(960, 520, 110, TERRA))
    out.append(f'<ellipse cx="960" cy="520" rx="190" ry="40" fill="none" stroke="{OCHRE}" stroke-width="12" transform="rotate(-15 960 520)"/>')
    out.append('<g transform="rotate(28 470 400)">'
               + path("M 470 140 C 530 200 540 300 530 480 L 410 480 C 400 300 410 200 470 140 Z", fill=CREAM)
               + circle(470, 290, 34, SKY) + circle(470, 290, 34, "none", f'stroke="{INK}" stroke-width="8"')
               + path("M 410 400 L 350 520 L 412 480 Z", fill=RED) + path("M 530 400 L 590 520 L 528 480 Z", fill=RED)
               + path("M 425 480 L 515 480 L 495 520 L 445 520 Z", fill=INK)
               + path("M 440 522 Q 470 640 500 522 Z", fill=OCHRE) + path("M 455 522 Q 470 590 485 522 Z", fill=CREAM)
               + "</g>")
    out.append(f'<g transform="rotate(-20 220 340)">{rect(160, 320, 120, 40, BLUE)}{rect(205, 300, 30, 80, "#c9ced6", rx=4)}'
               f'{line(220, 300, 220, 270, "#c9ced6", 4)}{circle(220, 266, 8, RED)}</g>')
    return svg("#1c2638", "".join(out))


ILLUSTRATIONS = {
    "espana": [espana_1, espana_2, espana_3],
    "economia": [economia_1, economia_2, economia_3],
    "sociedad": [sociedad_1, sociedad_2, sociedad_3],
    "internacional": [internacional_1, internacional_2, internacional_3],
    "cultura": [cultura_1, cultura_2, cultura_3],
    "deportes": [deportes_1, deportes_2, deportes_3],
    "ciencia-tecnologia": [ciencia_1, ciencia_2, ciencia_3],
}


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    for section, drawings in ILLUSTRATIONS.items():
        for n, draw in enumerate(drawings, start=1):
            (OUT / f"{section}-{n}.svg").write_text(draw(), encoding="utf-8")
    print(f"Wrote {sum(len(d) for d in ILLUSTRATIONS.values())} illustrations to {OUT}")


if __name__ == "__main__":
    main()
