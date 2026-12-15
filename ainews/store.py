"""Reads and writes articles as Markdown files with YAML front matter."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path

import yaml
from slugify import slugify


@dataclass
class Source:
    name: str
    title: str
    url: str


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

    @property
    def url_path(self) -> str:
        return f"/{self.date:%Y/%m/%d}/{self.slug}/"


def make_slug(title: str) -> str:
    return slugify(title, max_length=80, word_boundary=True) or "noticia"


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
    front = yaml.safe_dump(meta, allow_unicode=True, sort_keys=False, width=1000)
    path.write_text(f"---\n{front}---\n\n{article.body.strip()}\n", encoding="utf-8")
    return path


def load_article(path: Path) -> Article:
    raw = path.read_text(encoding="utf-8")
    _, front, body = raw.split("---\n", 2)
    meta = yaml.safe_load(front)
    return Article(
        title=meta["title"],
        dek=meta.get("dek", ""),
        body=body.strip(),
        category=meta["category"],
        date=datetime.fromisoformat(meta["date"]),
        slug=meta["slug"],
        tags=meta.get("tags") or [],
        location=meta.get("location") or "",
        sources=[Source(**s) for s in meta.get("sources") or []],
        model=meta.get("model", ""),
    )


def load_all(content_dir: Path) -> list[Article]:
    articles = [load_article(p) for p in sorted(content_dir.rglob("*.md"))]
    return sorted(articles, key=lambda a: a.date, reverse=True)


def recent_titles(content_dir: Path, days: int, now: datetime | None = None) -> list[str]:
    cutoff = (now or datetime.now(timezone.utc)) - timedelta(days=days)
    return [a.title for a in load_all(content_dir) if a.date >= cutoff]
