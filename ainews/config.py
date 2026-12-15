"""Loads site and feed configuration from the config/ directory."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlparse

import yaml

ROOT = Path(__file__).resolve().parent.parent


@dataclass(frozen=True)
class Category:
    slug: str
    name: str


@dataclass(frozen=True)
class Feed:
    name: str
    url: str
    category: str


@dataclass
class PipelineSettings:
    model: str = "claude-opus-5-5"
    effort: str = "medium"
    max_articles_per_run: int = 4
    candidate_max_age_hours: int = 12
    max_candidates: int = 250
    max_sources_per_story: int = 4
    source_text_chars: int = 6000
    dedupe_window_days: int = 3
    state_retention_days: int = 14


@dataclass
class Settings:
    title: str
    tagline: str
    language: str
    locale: str
    timezone: str
    base_url: str
    categories: list[Category]
    feeds: list[Feed]
    pipeline: PipelineSettings
    root: Path = ROOT
    content_dir: Path = field(default=ROOT / "content" / "articles")
    state_path: Path = field(default=ROOT / "data" / "state.json")
    output_dir: Path = field(default=ROOT / "_site")

    @property
    def base_path(self) -> str:
        """Path prefix of the site, e.g. '/ai-news' for a GitHub Pages project site."""
        return urlparse(self.base_url).path.rstrip("/")

    def category(self, slug: str) -> Category | None:
        return next((c for c in self.categories if c.slug == slug), None)


def load_settings(root: Path = ROOT) -> Settings:
    site = yaml.safe_load((root / "config" / "site.yaml").read_text(encoding="utf-8"))
    feeds_cfg = yaml.safe_load((root / "config" / "feeds.yaml").read_text(encoding="utf-8"))

    pipeline = PipelineSettings(**(site.get("pipeline") or {}))
    if os.environ.get("AINEWS_MODEL"):
        pipeline.model = os.environ["AINEWS_MODEL"]
    if os.environ.get("AINEWS_MAX_ARTICLES"):
        pipeline.max_articles_per_run = int(os.environ["AINEWS_MAX_ARTICLES"])

    base_url = os.environ.get("AINEWS_BASE_URL") or site["base_url"]

    return Settings(
        title=site["title"],
        tagline=site.get("tagline", ""),
        language=site.get("language", "es"),
        locale=site.get("locale", "es_ES"),
        timezone=site.get("timezone", "Europe/Madrid"),
        base_url=base_url.rstrip("/"),
        categories=[Category(**c) for c in site["categories"]],
        feeds=[Feed(**f) for f in feeds_cfg["feeds"]],
        pipeline=pipeline,
        root=root,
        content_dir=root / "content" / "articles",
        state_path=root / "data" / "state.json",
        output_dir=root / "_site",
    )
