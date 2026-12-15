"""Fetches RSS/Atom feeds and normalises their entries into candidate items."""

from __future__ import annotations

import hashlib
import logging
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from urllib.parse import urlsplit, urlunsplit

import feedparser
import httpx

from .config import Feed
from .textutil import strip_html, truncate

log = logging.getLogger(__name__)

USER_AGENT = "Mozilla/5.0 (compatible; AINewsEspana/0.1; +https://github.com/)"


@dataclass
class Item:
    id: str
    source: str
    category_hint: str
    title: str
    summary: str
    link: str
    published: datetime


def canonical_link(link: str) -> str:
    """Drop query strings and fragments (tracking parameters) for de-duplication."""
    parts = urlsplit(link.strip())
    return urlunsplit((parts.scheme, parts.netloc.lower(), parts.path, "", ""))


def item_id(link: str) -> str:
    return hashlib.sha1(canonical_link(link).encode("utf-8")).hexdigest()[:12]


def _entry_time(entry) -> datetime | None:
    parsed = entry.get("published_parsed") or entry.get("updated_parsed")
    if not parsed:
        return None
    return datetime(*parsed[:6], tzinfo=timezone.utc)


def parse_feed(feed: Feed, content: bytes) -> list[Item]:
    parsed = feedparser.parse(content)
    items: list[Item] = []
    for entry in parsed.entries:
        link = entry.get("link")
        title = strip_html(entry.get("title", ""))
        published = _entry_time(entry)
        if not link or not title or not published:
            continue
        summary = strip_html(entry.get("summary", "") or entry.get("description", ""))
        items.append(
            Item(
                id=item_id(link),
                source=feed.name,
                category_hint=feed.category,
                title=title,
                summary=truncate(summary, 400),
                link=link.strip(),
                published=published,
            )
        )
    return items


def _fetch_one(client: httpx.Client, feed: Feed) -> list[Item]:
    try:
        response = client.get(feed.url)
        response.raise_for_status()
    except httpx.HTTPError as exc:
        log.warning("Feed failed: %s (%s): %s", feed.name, feed.url, exc)
        return []
    items = parse_feed(feed, response.content)
    log.info("Feed %s [%s]: %d items", feed.name, feed.category, len(items))
    return items


def fetch_all(feeds: list[Feed], max_age_hours: int, now: datetime | None = None) -> list[Item]:
    """Fetch every feed concurrently and return recent, unique items, newest first."""
    now = now or datetime.now(timezone.utc)
    cutoff = now - timedelta(hours=max_age_hours)
    with httpx.Client(
        timeout=20, follow_redirects=True, headers={"User-Agent": USER_AGENT}
    ) as client, ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(lambda f: _fetch_one(client, f), feeds))

    unique: dict[str, Item] = {}
    for item in (i for batch in results for i in batch):
        if cutoff <= item.published <= now + timedelta(minutes=10):
            unique.setdefault(item.id, item)
    return sorted(unique.values(), key=lambda i: i.published, reverse=True)
