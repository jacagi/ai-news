"""One full newsroom cycle: fetch feeds, pick stories, write and store articles."""

from __future__ import annotations

import logging
from datetime import datetime, timezone

import anthropic

from .config import Settings
from .editor import Story, select_stories
from .extract import make_client, source_text
from .feeds import Item, fetch_all
from .llm import FATAL_ERRORS, LLM
from .state import State
from .store import Article, Source, make_slug, recent_titles, save_article
from .writer import write_article

log = logging.getLogger(__name__)


def pick_sources(items: list[Item], limit: int) -> list[Item]:
    """Prefer one item per outlet, then fill with the rest, up to `limit`."""
    first: list[Item] = []
    rest: list[Item] = []
    seen_sources: set[str] = set()
    for item in items:
        (rest if item.source in seen_sources else first).append(item)
        seen_sources.add(item.source)
    return (first + rest)[:limit]


def balance(items: list[Item], limit: int) -> list[Item]:
    """Interleave items round-robin by outlet so high-volume feeds don't crowd out the rest."""
    queues: dict[str, list[Item]] = {}
    for item in items:  # items are newest first
        queues.setdefault(item.source, []).append(item)
    out: list[Item] = []
    while len(out) < limit and any(queues.values()):
        for queue in queues.values():
            if queue and len(out) < limit:
                out.append(queue.pop(0))
    return out


def run(settings: Settings, llm: LLM | None = None, dry_run: bool = False) -> list[Article]:
    cfg = settings.pipeline
    state = State(settings.state_path)
    state.prune(cfg.state_retention_days)

    items = fetch_all(settings.feeds, cfg.candidate_max_age_hours)
    candidates = balance([i for i in items if not state.is_used(i.id)], cfg.max_candidates)
    log.info("%d recent items, %d new candidates", len(items), len(candidates))
    if not candidates:
        state.save()
        return []

    llm = llm or LLM(cfg.model, cfg.effort)
    recent = recent_titles(settings.content_dir, cfg.dedupe_window_days)
    stories = select_stories(llm, settings, candidates, recent, cfg.max_articles_per_run)
    log.info("Editor selected %d stories", len(stories))

    if dry_run:
        for story in stories:
            log.info("[%s] %s — %s", story.category, story.angle, ", ".join(f"{i.source}: {i.title}" for i in story.items))
        return []

    published: list[Article] = []
    with make_client() as http:
        for story in stories:
            article = _produce(settings, llm, http, story)
            # Mark items as used even when the writer skips them, so they are not retried forever.
            state.mark_used(i.id for i in story.items)
            if article:
                path = save_article(settings.content_dir, article)
                log.info("Published %s", path.relative_to(settings.root))
                published.append(article)

    state.save()
    return published


def _produce(settings: Settings, llm: LLM, http, story: Story) -> Article | None:
    cfg = settings.pipeline
    story.items = pick_sources(story.items, cfg.max_sources_per_story)
    texts = [source_text(http, item, cfg.source_text_chars) for item in story.items]
    try:
        draft = write_article(llm, story, texts, settings.timezone)
    except FATAL_ERRORS:
        raise
    except anthropic.APIError as exc:
        log.error("Claude API error while writing '%s': %s", story.angle, exc)
        return None
    if not draft:
        return None
    return Article(
        title=draft.title,
        dek=draft.dek,
        body=draft.body,
        category=story.category,
        date=datetime.now(timezone.utc),
        slug=make_slug(draft.title),
        tags=draft.tags,
        location=draft.location,
        sources=[Source(name=i.source, title=i.title, url=i.link) for i in story.items],
        model=llm.model,
    )
