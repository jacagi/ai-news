"""Search posts from approved Bluesky accounts through the public AppView API."""

from __future__ import annotations

import logging
import re
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

import httpx

from .config import ResearchSources
from .feeds import USER_AGENT

log = logging.getLogger(__name__)

API = "https://api.bsky.app/xrpc"


def post_url(handle: str, uri: str) -> str:
    """Public web URL of a post, from its at:// URI."""
    return f"https://bsky.app/profile/{handle}/post/{uri.rsplit('/', 1)[-1]}"


POST_URL = re.compile(r"^https://bsky\.app/profile/([^/]+)/post/([A-Za-z0-9]+)/?$")


def post_text(client: httpx.Client, url: str) -> str | None:
    """The text of a public post, from its bsky.app URL; None if it doesn't exist."""
    match = POST_URL.match(url)
    if not match:
        return None
    handle, key = match.groups()
    response = client.get(f"{API}/app.bsky.feed.getPostThread",
                          params={"uri": f"at://{handle}/app.bsky.feed.post/{key}", "depth": 0, "parentHeight": 0})
    if response.status_code in (400, 404):  # NotFound, or a handle that doesn't resolve
        return None
    response.raise_for_status()
    post = (response.json().get("thread") or {}).get("post") or {}
    if (post.get("author") or {}).get("handle", "").lower() != handle.lower():
        return None
    return (post.get("record") or {}).get("text") or None


class Bluesky:
    def __init__(self, sources: ResearchSources, lookback_days: int, client: httpx.Client | None = None):
        self.sources = sources
        self.lookback_days = lookback_days
        self.client = client or httpx.Client(timeout=20, headers={"User-Agent": USER_AGENT})

    def search(self, query: str, account: str = "", limit: int = 8) -> list[dict]:
        """Recent posts matching `query` from approved accounts only (optionally one account)."""
        account = account.strip().lstrip("@").lower()
        if account and not self.sources.bluesky_name(account):
            raise ValueError(f"@{account} no está en la lista de cuentas aprobadas")
        since = datetime.now(timezone.utc) - timedelta(days=self.lookback_days)
        if account and not query.strip():
            response = self.client.get(
                f"{API}/app.bsky.feed.getAuthorFeed",
                params={"actor": account, "limit": 30, "filter": "posts_no_replies"},
            )
            response.raise_for_status()
            posts = [item["post"] for item in response.json().get("feed", []) if "reason" not in item]
        elif account:
            posts = self._search_posts(query, since, account)
        else:
            # A site-wide search is dominated by ordinary users, so search each approved
            # account directly, plus one site-wide search to catch other approved domain handles.
            authors = [a.handle for a in self.sources.bluesky] + [None]
            with ThreadPoolExecutor(max_workers=8) as pool:
                batches = list(pool.map(lambda a: self._search_posts(query, since, a, quiet=True), authors))
            posts = sorted((p for batch in batches for p in batch),
                           key=lambda p: p.get("record", {}).get("createdAt", ""), reverse=True)

        results: list[dict] = []
        seen_uris: set[str] = set()
        for post in posts:
            if post.get("uri") in seen_uris:
                continue
            seen_uris.add(post.get("uri"))
            handle = post.get("author", {}).get("handle", "").lower()
            name = self.sources.bluesky_name(handle)
            record = post.get("record", {})
            created = record.get("createdAt", "")
            if not name or not record.get("text"):
                continue
            try:
                if datetime.fromisoformat(created.replace("Z", "+00:00")) < since:
                    continue
            except ValueError:
                continue
            results.append({
                "account": f"@{handle}",
                "name": name,
                "date": created,
                "text": record["text"],
                "url": post_url(handle, post["uri"]),
            })
            if len(results) >= limit:
                break
        return results

    def _search_posts(self, query: str, since: datetime, author: str | None, quiet: bool = False) -> list[dict]:
        params = {"q": query, "limit": 100 if author is None else 25, "sort": "latest",
                  "since": since.isoformat(timespec="seconds").replace("+00:00", "Z")}
        if author:
            params["author"] = author
        try:
            response = self.client.get(f"{API}/app.bsky.feed.searchPosts", params=params)
            response.raise_for_status()
        except httpx.HTTPError as exc:
            if not quiet:
                raise
            log.info("Bluesky search failed for %s: %s", author or "all", exc)
            return []
        return response.json().get("posts", [])
