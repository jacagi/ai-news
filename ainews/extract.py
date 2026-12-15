"""Downloads a source article page and extracts its main text."""

from __future__ import annotations

import logging

import httpx
import trafilatura

from .feeds import USER_AGENT, Item
from .textutil import truncate

log = logging.getLogger(__name__)


def extract_text(html: str) -> str:
    return trafilatura.extract(html, include_comments=False, include_tables=False) or ""


def source_text(client: httpx.Client, item: Item, limit: int) -> str:
    """Return the article body, falling back to the feed summary on any failure."""
    try:
        response = client.get(item.link)
        response.raise_for_status()
        text = extract_text(response.text)
    except httpx.HTTPError as exc:
        log.info("Could not fetch %s: %s", item.link, exc)
        text = ""
    if len(text) < 200:
        text = item.summary
    return truncate(text, limit)


def make_client() -> httpx.Client:
    return httpx.Client(timeout=20, follow_redirects=True, headers={"User-Agent": USER_AGENT})
