"""A sample site full of lorem ipsum articles, to look at the design before launch.

    python tools/sample_site.py [--articles 48] [--out _sample]

The articles are written under _sample/content, never into content/, so they can't be
published by accident. The whole site is built from them into _sample/site with relative
links: open _sample/site/index.html in a browser, no web server needed.

Some articles get a placeholder photo, some are marked as reviewed, and two carry a
correction and a rectification, so every part of the layout shows up.
"""

from __future__ import annotations

import argparse
import dataclasses
import hashlib
import os
import random
import re
import shutil
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from ainews.build import SiteBuilder  # noqa: E402
from ainews.cards import font  # noqa: E402
from ainews.config import PublisherSettings, Settings, load_settings  # noqa: E402
from ainews.store import RECTIFICATION, Article, Correction, Source, make_slug, save_article  # noqa: E402

WORDS = ("lorem ipsum dolor sit amet consectetur adipiscing elit sed do eiusmod tempor incididunt ut "
         "labore et dolore magna aliqua enim ad minim veniam quis nostrud exercitation ullamco laboris "
         "nisi aliquip ex ea commodo consequat duis aute irure in reprehenderit voluptate velit esse "
         "cillum fugiat nulla pariatur excepteur sint occaecat cupidatat non proident sunt culpa qui "
         "officia deserunt mollit anim id est laborum").split()
PLACES = ["Madrid", "Barcelona", "Sevilla", "Valencia", "Bilbao", "Zaragoza", "Bruselas", ""]
PHOTO_COLOURS = [(61, 90, 128), (132, 169, 140), (200, 85, 61), (224, 163, 58), (79, 125, 92)]
LINK = re.compile(r'(href|src)="(/[^"]*)"')
MARKER = ".sample-site"  # marks a folder this tool made, the only kind it deletes


def sentence(rng: random.Random, low: int = 8, high: int = 22) -> str:
    words = rng.choices(WORDS, k=rng.randint(low, high))
    return " ".join(words).capitalize() + "."


def paragraph(rng: random.Random) -> str:
    return " ".join(sentence(rng) for _ in range(rng.randint(2, 5)))


def body(rng: random.Random) -> str:
    parts = [paragraph(rng) for _ in range(rng.randint(2, 3))]
    quote = " ".join(rng.choices(WORDS, k=rng.randint(6, 14))).capitalize()
    parts.append(f"{sentence(rng, 6, 10)[:-1]}: «{quote}». {sentence(rng)}")
    parts.append("## " + sentence(rng, 3, 6)[:-1])
    parts += [paragraph(rng) for _ in range(rng.randint(2, 4))]
    if rng.random() < 0.3:
        parts.append("\n".join(f"- {sentence(rng, 5, 12)}" for _ in range(3)))
    parts.append(paragraph(rng))
    return "\n\n".join(parts)


def photo(rng: random.Random, images_dir: Path, date: datetime, slug: str) -> dict:
    """A placeholder photo, stored like a real one (full size and thumbnail WebP)."""
    colour = rng.choice(PHOTO_COLOURS)
    image = Image.new("RGB", (1200, 750), colour)
    draw = ImageDraw.Draw(image)
    for y in range(750):  # a soft vertical gradient
        shade = 1 - 0.35 * y / 750
        draw.line([(0, y), (1200, y)], fill=tuple(int(c * shade) for c in colour))
    label, label_font = "Foto de prueba", font(64, 700)
    draw.text(((1200 - label_font.getlength(label)) / 2, 340), label, font=label_font, fill=(250, 247, 240))
    name = hashlib.sha1(slug.encode()).hexdigest()[:12]
    folder = f"{date:%Y/%m}"
    (images_dir / folder).mkdir(parents=True, exist_ok=True)
    image.save(images_dir / folder / f"{name}.webp", "WEBP", quality=78)
    image.resize((600, 375)).save(images_dir / folder / f"{name}-600.webp", "WEBP", quality=75)
    return {"image_url": "https://example.org/foto.jpg", "page_url": "https://example.org/foto",
            "caption": sentence(rng, 6, 12)[:-1], "credit": "Foto de prueba", "license": "Dominio público",
            "license_url": "", "archive": rng.random() < 0.3, "file": f"{folder}/{name}.webp",
            "thumb": f"{folder}/{name}-600.webp", "width": 1200, "height": 750}


def articles(settings: Settings, count: int, rng: random.Random, now: datetime) -> list[Article]:
    """`count` lorem ipsum articles across every section, newest first, a few hours apart."""
    result = []
    for i in range(count):
        date = now - timedelta(hours=i * 4.5 + rng.uniform(0, 2))
        title = " ".join(rng.choices(WORDS, k=rng.randint(5, 16))).capitalize()
        slug = make_slug(title)
        article = Article(
            title=title, dek=sentence(rng, 14, 26), body=body(rng),
            category=settings.categories[i % len(settings.categories)].slug, date=date, slug=slug,
            tags=[w.capitalize() for w in rng.sample(WORDS, rng.randint(1, 3))], location=rng.choice(PLACES),
            sources=[Source(f"Fuente de prueba {n}", sentence(rng, 3, 7)[:-1], f"https://example.org/fuente-{n}")
                     for n in range(1, rng.randint(2, 4))],
            model="texto de prueba", reviewed=i % 4 == 3)
        if i % 3 == 0:
            article.image = photo(rng, settings.images_dir, date, slug)
        if i == 1:
            article.corrections = [Correction(date + timedelta(hours=3), sentence(rng))]
        if i == 4:
            article.corrections = [Correction(date + timedelta(hours=5), f"{paragraph(rng)}\n\n{paragraph(rng)}",
                                              RECTIFICATION, "Asociación de Prueba")]
        result.append(article)
    return result


def relativize(site: Path) -> None:
    """Make links between the site's own pages relative, ending in index.html, so the site
    works opened from disk or from any folder."""
    for page in site.rglob("*.html"):
        def fix(match: re.Match) -> str:
            attr, target = match.groups()
            path, hash_, fragment = target.partition("#")
            if path.endswith("/"):
                path += "index.html"
            relative = os.path.relpath(site / path.lstrip("/"), page.parent).replace(os.sep, "/")
            return f'{attr}="{relative}{hash_}{fragment}"'
        page.write_text(LINK.sub(fix, page.read_text(encoding="utf-8")), encoding="utf-8")


def build(out: Path, count: int = 48, seed: int = 7, now: datetime | None = None) -> Path:
    """Write `count` sample articles under `out`/content and build the site into `out`/site."""
    real = load_settings(ROOT)
    out = out.resolve()
    if out == ROOT or (ROOT / "content") == out or (ROOT / "content") in out.parents:
        raise SystemExit("the sample site must not be written into the repository's own folders")
    if out.exists() and any(out.iterdir()):
        if not (out / MARKER).exists():
            raise SystemExit(f"{out} is not empty and wasn't made by this tool: choose another --out")
        shutil.rmtree(out)
    out.mkdir(parents=True, exist_ok=True)
    (out / MARKER).write_text("Made by tools/sample_site.py; deleted and rebuilt on each run.\n", encoding="utf-8")
    settings = dataclasses.replace(
        real, base_url="http://localhost:8000", launched=True,
        publisher=PublisherSettings("Responsable de prueba", "correcciones@example.org"),
        content_dir=out / "content" / "articles", images_dir=out / "content" / "images",
        output_dir=out / "site", state_path=out / "state.json", social_state_path=out / "social.json")
    rng = random.Random(seed)
    for article in articles(settings, count, rng, now or datetime.now(timezone.utc)):
        save_article(settings.content_dir, article)
    SiteBuilder(settings).build(full=True)
    relativize(settings.output_dir)
    return settings.output_dir / "index.html"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--articles", type=int, default=48, help="how many articles (default 48)")
    parser.add_argument("--out", default=str(ROOT / "_sample"), help="folder for the sample (default _sample)")
    parser.add_argument("--seed", type=int, default=7, help="change it for different random text")
    args = parser.parse_args()
    index = build(Path(args.out), args.articles, args.seed)
    print(f"Sample site with {args.articles} lorem ipsum articles: open {index} in a browser")


if __name__ == "__main__":
    main()
