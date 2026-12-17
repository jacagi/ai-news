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


@dataclass(frozen=True)
class WebSource:
    domain: str
    name: str


@dataclass(frozen=True)
class BlueskyAccount:
    handle: str
    name: str


@dataclass
class ResearchSources:
    web: list[WebSource]
    bluesky: list[BlueskyAccount]

    @property
    def domains(self) -> list[str]:
        return [w.domain for w in self.web]

    def web_source_for(self, url_or_host: str) -> WebSource | None:
        """The approved source a URL (or hostname) belongs to, if any."""
        host = urlparse(url_or_host).hostname if "//" in url_or_host else url_or_host
        host = (host or "").lower().rstrip(".")
        for source in self.web:
            if host == source.domain or host.endswith("." + source.domain):
                return source
        return None

    def bluesky_name(self, handle: str) -> str | None:
        """Display name of an approved Bluesky account, or None if it is not approved."""
        handle = handle.lower()
        for account in self.bluesky:
            if account.handle == handle:
                return account.name
        source = self.web_source_for(handle)
        return source.name if source else None


@dataclass
class PipelineSettings:
    model: str = "claude-opus-5-5"
    effort: str = "medium"
    research_model: str = ""   # empty: same as model
    research_effort: str = ""  # empty: same as effort
    max_articles_per_run: int = 4
    candidate_max_age_hours: int = 12
    max_candidates: int = 250
    dedupe_window_days: int = 3
    state_retention_days: int = 14
    max_searches_per_story: int = 5
    max_fetches_per_story: int = 6
    max_research_turns: int = 8
    fetch_max_tokens: int = 6000
    bluesky_lookback_days: int = 7
    photos: bool = True  # add a credited official or Wikimedia Commons photo when one is available
    desk_articles_per_run: int = 1  # stories per Claude Code desk session (docs/DESK.md)
    desk_daily_limit: int = 2       # desk articles a day, enforced by `desk publish` and the Desk gate


@dataclass
class SocialSettings:
    """Posting new articles to social networks; a network without its secrets is skipped."""
    facebook: bool = True
    facebook_max_age_hours: int = 24  # never post articles older than this (no backfill)
    x: bool = True
    x_daily_limit: int = 2            # posts in any 24 hours
    x_min_gap_hours: int = 6
    x_max_age_hours: int = 8


@dataclass
class AlertSettings:
    """When the watchdog opens an alert issue (ainews/watchdog.py)."""
    review_wait_hours: int = 12  # a desk pull request waiting this long for the `publicar` label
    max_quiet_hours: int = 0     # no new article for this long; 0 = off (set it once the engine runs)


@dataclass
class PublisherSettings:
    """Who answers for the site, shown on the legal page (/aviso-legal/). Both are public."""
    name: str = ""   # person or organisation responsible for the site
    email: str = ""  # where readers send corrections, rectification and privacy requests


@dataclass
class AnalyticsSettings:
    """Visit counting, off while empty (docs/OPERATIONS.md#analytics)."""
    goatcounter: str = ""  # GoatCounter site code: "noticias" for noticias.goatcounter.com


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
    research: ResearchSources
    social: SocialSettings = field(default_factory=SocialSettings)
    alerts: AlertSettings = field(default_factory=AlertSettings)
    publisher: PublisherSettings = field(default_factory=PublisherSettings)
    analytics: AnalyticsSettings = field(default_factory=AnalyticsSettings)
    launched: bool = True  # false: the site online is only a holding page and nothing is posted
    root: Path = ROOT
    content_dir: Path = field(default=ROOT / "content" / "articles")
    images_dir: Path = field(default=ROOT / "content" / "images")
    state_path: Path = field(default=ROOT / "data" / "state.json")
    social_state_path: Path = field(default=ROOT / "data" / "social.json")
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
    research_cfg = yaml.safe_load((root / "config" / "research.yaml").read_text(encoding="utf-8"))

    pipeline = PipelineSettings(**(site.get("pipeline") or {}))
    if os.environ.get("AINEWS_MODEL"):
        pipeline.model = os.environ["AINEWS_MODEL"]
    if os.environ.get("AINEWS_RESEARCH_MODEL"):
        pipeline.research_model = os.environ["AINEWS_RESEARCH_MODEL"]
    if os.environ.get("AINEWS_RESEARCH_EFFORT"):
        pipeline.research_effort = os.environ["AINEWS_RESEARCH_EFFORT"]
    if os.environ.get("AINEWS_MAX_ARTICLES"):
        pipeline.max_articles_per_run = int(os.environ["AINEWS_MAX_ARTICLES"])

    base_url = os.environ.get("AINEWS_BASE_URL") or site["base_url"]
    launched = site.get("launched", True)
    if not isinstance(launched, bool):
        raise ValueError(f"launched in config/site.yaml must be true or false, not {launched!r}")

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
        research=ResearchSources(
            web=[WebSource(domain=w["domain"].lower(), name=w["name"]) for w in research_cfg["web"]],
            bluesky=[BlueskyAccount(handle=b["handle"].lower(), name=b["name"]) for b in research_cfg.get("bluesky") or []],
        ),
        social=SocialSettings(**(site.get("social") or {})),
        alerts=AlertSettings(**(site.get("alerts") or {})),
        publisher=PublisherSettings(**{k: str(v or "").strip() for k, v in (site.get("publisher") or {}).items()}),
        analytics=AnalyticsSettings(**{k: str(v or "").strip() for k, v in (site.get("analytics") or {}).items()}),
        launched=launched,
        root=root,
        content_dir=root / "content" / "articles",
        images_dir=root / "content" / "images",
        state_path=root / "data" / "state.json",
        social_state_path=root / "data" / "social.json",
        output_dir=root / "_site",
    )
