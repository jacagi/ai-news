"""The desk: the newsroom run by a Claude Code session instead of the Claude API.

A scheduled Claude Code session does the editor's, researcher's and writer's work itself,
with its own web tools, and uses these commands for everything else:

    python -m ainews desk brief                  # candidate headlines, rules, approved sources
    python -m ainews desk bluesky "query" [--account handle]
    python -m ainews desk skip ID [ID ...]       # mark a story's headlines as used (not verified)
    python -m ainews desk publish draft.json     # validate a draft, add a photo, save the article

`publish` is the safeguard: it refuses a draft whose sources are not on the approved list,
do not load, or that names a news outlet. See docs/DESK.md for the session's procedure.
"""

from __future__ import annotations

import json
import logging
import re
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse
from zoneinfo import ZoneInfo

import httpx

from . import editor, researcher, writer
from .bluesky import Bluesky
from .config import Settings
from .feeds import fetch_all
from .photos import PhotoFinder
from .pipeline import balance, outlet_names
from .researcher import clean_title
from .state import State
from .store import Article, Source, make_slug, recent_titles, save_article

log = logging.getLogger(__name__)

MAX_BODY_WORDS = 900
_BSKY_POST = re.compile(r"^https://bsky\.app/profile/([^/]+)/post/[A-Za-z0-9]+/?$")

DRAFT_FORMAT = """{
  "item_ids": ["ids of ALL the headlines this story covers, from the candidate list"],
  "category": "one of the section slugs",
  "title": "headline, 8-16 words, no final full stop",
  "dek": "one or two sentences summarising the story",
  "location": "main place, e.g. Madrid, or empty",
  "tags": ["2-5 names or topics"],
  "body_markdown": "the article: 250-600 words, paragraphs separated by a blank line, at most 2-3 '## ' subheadings, no links, images or HTML",
  "sources": [{"url": "exact URL of an approved page or Bluesky post you used", "title": "its title"}],
  "photo_subject": "Spanish Wikipedia title of the story's main person, institution or place, or empty",
  "model": "the model you are running as, e.g. claude-opus-5-5"
}"""


class DraftError(ValueError):
    """A draft that must not be published, with the reasons."""

    def __init__(self, problems: list[str]):
        super().__init__("; ".join(problems))
        self.problems = problems


def brief(settings: Settings, now: datetime | None = None) -> str:
    """Everything the session needs for one run, as Markdown."""
    cfg = settings.pipeline
    tz = ZoneInfo(settings.timezone)
    now = now or datetime.now(tz)
    state = State(settings.state_path)
    items = fetch_all(settings.feeds, cfg.candidate_max_age_hours)
    candidates = balance([i for i in items if not state.is_used(i.id)], cfg.max_candidates)
    recent = recent_titles(settings.content_dir, cfg.dedupe_window_days)
    sections = ", ".join(f"`{c.slug}` ({c.name})" for c in settings.categories)
    domains = "```json\n" + json.dumps(settings.research.domains) + "\n```"
    accounts = ", ".join(f"{b.handle} ({b.name})" for b in settings.research.bluesky)

    parts = [
        f"# Desk brief — {now:%Y-%m-%d %H:%M} (Madrid)",
        f"Stories to publish this run: at most **{cfg.desk_articles_per_run}**. "
        f"Research budget per story: about {cfg.max_searches_per_story} searches and {cfg.max_fetches_per_story} pages.",
        f"Sections: {sections}",
        "## Candidate headlines (tips only: never open these links or the outlets' sites)",
        editor.format_candidates(candidates, tz) if candidates else "(no new headlines)",
        "## Already published recently (do not repeat without a significant new development)",
        "\n".join(f"- {t}" for t in recent) or "(none)",
        "## Approved web domains (subdomains included). Search and read ONLY these: pass this list as WebSearch's `allowed_domains`",
        domains,
        "## Approved Bluesky accounts (search them with `python -m ainews desk bluesky`)",
        accounts or "(none)",
        "## How the rules below map to this session",
        "They were written for the API pipeline. Here you do all three jobs yourself. `web_search` means your WebSearch "
        "tool with `allowed_domains` set to the approved list above; `web_fetch` means WebFetch, only on approved domains; "
        "`bluesky_search` means `python -m ainews desk bluesky`. The dossier is your own notes. Never open the "
        "newspapers' sites, their feed links, or any page outside the approved list.",
        "## Rules: choosing stories (editor)",
        editor.SYSTEM,
        "## Rules: research (documentalista)",
        researcher.SYSTEM,
        "## Rules: writing (redactor)",
        writer.SYSTEM,
        "## Draft format for `python -m ainews desk publish draft.json`",
        "Write the article in Spanish. JSON, UTF-8. The writing rules' `source_ids` correspond to `sources` here; "
        "there is no `publish` or `skip_reason` field: if a story can't be confirmed, run `desk skip` with its ids instead.",
        "```json\n" + DRAFT_FORMAT + "\n```",
    ]
    return "\n\n".join(parts) + "\n"


def _source_for(settings: Settings, url: str, title: str) -> Source | None:
    """An approved Source for `url`, or None if the URL is not from an approved source."""
    if urlparse(url).scheme not in ("http", "https"):
        return None
    match = _BSKY_POST.match(url)
    if match:
        name = settings.research.bluesky_name(match.group(1))
        return Source(name=f"{name} (Bluesky)", title=clean_title(title, url), url=url) if name else None
    web = settings.research.web_source_for(url)
    return Source(name=web.name, title=clean_title(title, url), url=url) if web else None


def _link_problem(client: httpx.Client, settings: Settings, url: str) -> str | None:
    try:
        response = client.get(url)
    except httpx.HTTPError as exc:
        return f"{url} could not be loaded ({exc.__class__.__name__})"
    if response.status_code >= 400:
        return f"{url} returned HTTP {response.status_code}"
    final = str(response.url)
    if final != url and not _source_for(settings, final, ""):
        return f"{url} redirects to {final}, which is not an approved source"
    return None


def validate(settings: Settings, draft: dict, client: httpx.Client | None = None, check_links: bool = True) -> Article:
    """Turn a draft into an Article, or raise DraftError listing every problem."""
    problems: list[str] = []
    category = str(draft.get("category", ""))
    if not settings.category(category):
        problems.append(f"unknown category {category!r}")
    title = str(draft.get("title", "")).strip().rstrip(".")
    dek = str(draft.get("dek", "")).strip()
    body = writer.clean_body(str(draft.get("body_markdown", "")))
    if not title:
        problems.append("missing title")
    if not dek:
        problems.append("missing dek")
    words = len(body.split())
    if words < writer.MIN_BODY_WORDS or words > MAX_BODY_WORDS:
        problems.append(f"body has {words} words; it must have {writer.MIN_BODY_WORDS}-{MAX_BODY_WORDS}")
    outlet = writer.mentions_outlet("\n".join([title, dek, body]), outlet_names(settings))
    if outlet:
        problems.append(f"the text names a news outlet ({outlet}); attribute facts to the official sources instead")

    sources: list[Source] = []
    for entry in draft.get("sources") or []:
        url = str(entry.get("url", "")).strip()
        source = _source_for(settings, url, str(entry.get("title", "")))
        if not source:
            problems.append(f"{url or '(empty URL)'} is not from an approved source")
        elif source not in sources:
            sources.append(source)
    if not sources:
        problems.append("no approved sources")
    if check_links and sources:
        client = client or httpx.Client(timeout=20, follow_redirects=True,
                                        headers={"User-Agent": f"NoticIAsBot/1.0 (+{settings.base_url}/acerca/)"})
        problems += [p for s in sources if (p := _link_problem(client, settings, s.url))]
    if problems:
        raise DraftError(problems)

    tags = [str(t).strip() for t in draft.get("tags") or [] if str(t).strip()][:6]
    return Article(
        title=title, dek=dek, body=body, category=category, date=datetime.now(timezone.utc),
        slug=make_slug(title), tags=tags, location=str(draft.get("location", "")).strip(),
        sources=sources, model=str(draft.get("model", "")).strip() or "Claude Code",
    )


def publish(settings: Settings, draft_path: Path, photos: PhotoFinder | None = None,
            check_links: bool = True, dry_run: bool = False) -> Article:
    draft = json.loads(draft_path.read_text(encoding="utf-8"))
    article = validate(settings, draft, check_links=check_links)
    if photos is None and settings.pipeline.photos:
        photos = PhotoFinder(user_agent=f"NoticIAsBot/1.0 (+{settings.base_url}/acerca/)")
    if photos:
        photo = photos.find([s.url for s in article.sources], str(draft.get("photo_subject", "")).strip())
        if photo and (dry_run or photos.download(photo, settings.images_dir, f"{article.date:%Y/%m}")):
            article.image = photo.to_dict()
    if dry_run:
        return article
    path = save_article(settings.content_dir, article)
    skip(settings, [str(i) for i in draft.get("item_ids") or []])
    log.info("Published %s", path.relative_to(settings.root))
    return article


def skip(settings: Settings, item_ids: list[str]) -> None:
    """Mark headlines as used so later runs don't pick the story again."""
    state = State(settings.state_path)
    state.prune(settings.pipeline.state_retention_days)
    state.mark_used(item_ids)
    state.save()


def bluesky_search(settings: Settings, query: str, account: str = "") -> list[dict]:
    return Bluesky(settings.research, settings.pipeline.bluesky_lookback_days).search(query, account)
