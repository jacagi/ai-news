"""Reads and writes articles as Markdown files with YAML front matter."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import yaml
from slugify import slugify


@dataclass
class Source:
    name: str
    title: str
    url: str


CORRECTION = "correccion"        # the site fixed a mistake
RECTIFICATION = "rectificacion"  # someone the story refers to used the right of rectification


@dataclass
class Correction:
    """A note shown at the top of an article (docs/OPERATIONS.md#corrections)."""
    date: datetime
    text: str
    kind: str = CORRECTION
    author: str = ""  # rectification: who sent it


@dataclass
class Article:
    title: str
    dek: str
    body: str
    category: str
    date: datetime
    slug: str
    tags: list[str] = field(default_factory=list)
    location: str = ""
    sources: list[Source] = field(default_factory=list)
    model: str = ""
    aliases: list[str] = field(default_factory=list)  # old URL paths that should redirect here
    image: dict | None = None  # photo metadata (see ainews/photos.py Photo), file relative to content/images
    corrections: list[Correction] = field(default_factory=list)
    reviewed: bool = False  # a person approved it before publication (set only by the Desk gate)

    @property
    def url_path(self) -> str:
        return f"/{self.date:%Y/%m/%d}/{self.slug}/"

    @property
    def updated(self) -> datetime:
        """When the article last changed: its date, or its latest correction."""
        return max([self.date, *(c.date for c in self.corrections)])


SLUG_MAX_LENGTH = 80

# Spanish function words dropped from URLs so they carry the meaningful words of the headline.
SLUG_STOPWORDS = frozenset(
    "a al ante con contra de del desde e el en entre la las lo los o para por que se sin sobre su sus tras u un una unas unos y".split()
)


def make_slug(title: str) -> str:
    """Build a URL slug from the whole headline: no function words, never cut mid-word."""
    title = re.sub(r"(\d)[.,](\d)", r"\1-\2", title)  # 3,5% -> 3-5, not 35
    words = slugify(title).split("-")
    words = [w for w in words if w and w not in SLUG_STOPWORDS] or [w for w in words if w]
    slug = ""
    for word in words:
        candidate = f"{slug}-{word}" if slug else word
        if len(candidate) > SLUG_MAX_LENGTH:
            break
        slug = candidate
    return slug or (words[0][:SLUG_MAX_LENGTH] if words else "noticia")


def article_path(content_dir: Path, article: Article) -> Path:
    return content_dir / f"{article.date:%Y}" / f"{article.date:%m}" / f"{article.date:%d}-{article.slug}.md"


def save_article(content_dir: Path, article: Article) -> Path:
    """Write the article, adjusting its slug if another article that day already uses it."""
    base_slug = article.slug
    n = 2
    while article_path(content_dir, article).exists():
        article.slug = f"{base_slug}-{n}"
        n += 1
    path = article_path(content_dir, article)
    path.parent.mkdir(parents=True, exist_ok=True)
    meta = {
        "title": article.title,
        "dek": article.dek,
        "date": article.date.astimezone(timezone.utc).isoformat(timespec="seconds"),
        "category": article.category,
        "slug": article.slug,
        "tags": article.tags,
        "location": article.location,
        "model": article.model,
        "sources": [s.__dict__ for s in article.sources],
    }
    if article.aliases:
        meta["aliases"] = article.aliases
    if article.image:
        meta["image"] = article.image
    if article.reviewed:
        meta["reviewed"] = True
    if article.corrections:
        meta["corrections"] = [
            {"date": c.date.astimezone(timezone.utc).isoformat(timespec="seconds"), "kind": c.kind,
             **({"author": c.author} if c.author else {}), "text": c.text}
            for c in article.corrections]
    front = yaml.safe_dump(meta, allow_unicode=True, sort_keys=False, width=1000)
    path.write_text(f"---\n{front}---\n\n{article.body.strip()}\n", encoding="utf-8")
    return path


def load_article(path: Path) -> Article:
    return parse_article(path.read_text(encoding="utf-8"))


def split_front_matter(raw: str) -> tuple[dict, str]:
    """The front matter and the body of an article file. Raises ValueError if it isn't one."""
    parts = raw.split("---\n", 2)
    if len(parts) != 3 or parts[0]:
        raise ValueError("no YAML front matter")
    _, front, body = parts
    meta = yaml.safe_load(front)
    if not isinstance(meta, dict):
        raise ValueError("front matter is not a mapping")
    return meta, body


def parse_article(raw: str) -> Article:
    """An article from the text of its Markdown file. Raises ValueError if it isn't one."""
    meta, body = split_front_matter(raw)
    return Article(
        title=meta["title"],
        dek=meta.get("dek", ""),
        body=body.strip(),
        category=meta["category"],
        date=to_datetime(meta["date"]),
        slug=meta["slug"],
        tags=meta.get("tags") or [],
        location=meta.get("location") or "",
        sources=[Source(**s) for s in meta.get("sources") or []],
        model=meta.get("model", ""),
        aliases=meta.get("aliases") or [],
        image=meta.get("image") or None,
        corrections=[_correction(c) for c in meta.get("corrections") or []],
        reviewed=meta.get("reviewed") is True,
    )


def to_datetime(value: object) -> datetime:
    """A time from front matter written by hand: text, or what YAML made of it; UTC when no zone is given."""
    if isinstance(value, datetime):
        when = value
    elif isinstance(value, date):
        when = datetime(value.year, value.month, value.day)
    else:
        when = datetime.fromisoformat(str(value))
    return when if when.tzinfo else when.replace(tzinfo=timezone.utc)


def _correction(entry: object) -> Correction:
    if not isinstance(entry, dict) or entry.get("date") is None or not isinstance(entry.get("text"), str) \
            or not entry["text"].strip():
        raise ValueError("a correction needs a date and a text")
    kind = entry.get("kind") or CORRECTION
    if kind not in (CORRECTION, RECTIFICATION):
        raise ValueError(f"a correction's kind is {CORRECTION!r} or {RECTIFICATION!r}, not {kind!r}")
    return Correction(date=to_datetime(entry.get("date")), text=entry["text"].strip(), kind=kind,
                      author=str(entry.get("author") or "").strip())


def load_all(content_dir: Path) -> list[Article]:
    articles = [load_article(p) for p in sorted(content_dir.rglob("*.md"))]
    return sorted(articles, key=lambda a: a.date, reverse=True)


def recent_titles(content_dir: Path, days: int, now: datetime | None = None) -> list[str]:
    cutoff = (now or datetime.now(timezone.utc)) - timedelta(days=days)
    return [a.title for a in load_all(content_dir) if a.date >= cutoff]
