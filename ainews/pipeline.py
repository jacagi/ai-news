"""One full newsroom cycle: fetch headlines, pick stories, research them, write and store articles."""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

import anthropic

from .bluesky import Bluesky
from .config import Settings
from .editor import Story, select_stories
from .feeds import Item, fetch_all
from .llm import FATAL_ERRORS, LLM
from .photos import PhotoFinder
from .researcher import research
from .state import State
from .store import Article, make_slug, recent_titles, save_article
from .writer import write_article

log = logging.getLogger(__name__)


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


def outlet_names(settings: Settings) -> list[str]:
    """Names of the news outlets we take headlines from, which articles must never mention."""
    official = {s.name for s in settings.research.web}
    return sorted({f.name for f in settings.feeds} - official)


def run(settings: Settings, llm: LLM | None = None, dry_run: bool = False, preview: bool = False,
        bluesky: Bluesky | None = None, photos: PhotoFinder | None = None) -> list[Article]:
    """dry_run: only show the editor's picks. preview: research and write, but save nothing."""
    cfg = settings.pipeline
    state = State(settings.state_path)
    state.prune(cfg.state_retention_days)

    items = fetch_all(settings.feeds, cfg.candidate_max_age_hours)
    candidates = balance([i for i in items if not state.is_used(i.id)], cfg.max_candidates)
    log.info("%d recent items, %d new candidates", len(items), len(candidates))
    if not candidates:
        if not preview:
            state.save()
        return []

    llm = llm or LLM(cfg.model, cfg.effort)
    recent = recent_titles(settings.content_dir, cfg.dedupe_window_days)
    stories = select_stories(llm, settings, candidates, recent, cfg.max_articles_per_run)
    log.info("Editor selected %d stories", len(stories))
    for story in stories:
        log.info("[%s] %s (%d headlines)", story.category, story.angle, len(story.items))
    if dry_run:
        return []

    bluesky = bluesky or Bluesky(settings.research, cfg.bluesky_lookback_days)
    research_model = cfg.research_model or cfg.model
    research_effort = cfg.research_effort or cfg.effort
    if (research_model, research_effort) == (llm.model, llm.effort):
        research_llm = llm
    else:
        research_llm = LLM(research_model, research_effort, client=llm.client)
        log.info("Research on %s (effort %s), writing on %s", research_model, research_effort, llm.model)
    if cfg.photos and photos is None:
        photos = PhotoFinder(user_agent=f"AINewsBot/1.0 (+{settings.base_url}/acerca/)")
    published: list[Article] = []
    for story in stories:
        article = _produce(settings, llm, research_llm, bluesky, story, photos if cfg.photos else None, preview)
        # Mark headlines as used even when the story is skipped, so it is not retried forever.
        state.mark_used(i.id for i in story.items)
        if not article:
            continue
        published.append(article)
        if preview:
            print(f"\n{'=' * 80}\n# {article.title}\n\n{article.dek}\n\n{article.body}\n\nFuentes:")
            for s in article.sources:
                print(f"- {s.name}: {s.title} <{s.url}>")
            if article.image:
                print(f"Foto: {article.image['caption']} | {article.image['credit']} <{article.image['image_url']}>")
        else:
            path = save_article(settings.content_dir, article)
            log.info("Published %s", path.relative_to(settings.root))

    if not preview:
        state.save()
    cost = llm.cost + (research_llm.cost if research_llm is not llm else 0.0)
    log.info("Run: %d of %d stories published, estimated cost $%.2f", len(published), len(stories), cost)
    return published


def _produce(settings: Settings, llm: LLM, research_llm: LLM, bluesky: Bluesky, story: Story,
             photos: PhotoFinder | None = None, preview: bool = False) -> Article | None:
    now = datetime.now(ZoneInfo(settings.timezone))
    try:
        dossier = research(research_llm, settings, story, bluesky, now)
        if not dossier:
            return None
        log.info("Dossier for '%s': %d sources\n%s", story.angle, len(dossier.sources), dossier.text)
        draft = write_article(llm, story, dossier, now, outlet_names(settings))
    except FATAL_ERRORS:
        raise
    except anthropic.APIError as exc:
        log.error("Claude API error on '%s': %s", story.angle, exc)
        return None
    if not draft:
        return None
    article = Article(
        title=draft.title,
        dek=draft.dek,
        body=draft.body,
        category=story.category,
        date=datetime.now(timezone.utc),
        slug=make_slug(draft.title),
        tags=draft.tags,
        location=draft.location,
        sources=draft.sources,
        model=llm.model,
    )
    if photos:
        # Sources the article cites first, then the rest of the dossier's.
        urls = [s.url for s in draft.sources] + [s.url for s in dossier.sources if s not in draft.sources]
        photo = photos.find(urls, draft.photo_subject)
        if photo and (preview or photos.download(photo, settings.images_dir, f"{article.date:%Y/%m}")):
            article.image = photo.to_dict()
            log.info("Photo for '%s': %s (%s)", article.title, photo.image_url, photo.credit)
    return article
