"""The desk: the newsroom run by a Claude Code session instead of the Claude API.

A scheduled Claude Code session does the editor's, researcher's and writer's work itself,
with its own web tools, and uses these commands for everything else:

    python -m ainews desk brief --out .desk/brief.md   # headlines, rules, approved sources
    python -m ainews desk bluesky "query" [--account handle]
    python -m ainews desk skip ID [ID ...]             # story not verified: don't offer it again
    python -m ainews desk publish .desk/draft.json     # check a draft, add a photo, save it
    python -m ainews desk submit --branch claude/...   # commit, push, open the pull request

`publish` refuses drafts that break the rules. The pull request that `submit` opens is
checked again, with master's code, by the Desk gate workflow (ainews/gate.py), which is
the only way a desk article reaches the site. See docs/DESK.md.
"""

from __future__ import annotations

import json
import logging
import re
import subprocess
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse
from zoneinfo import ZoneInfo

import httpx

from . import editor, quotes, researcher, writer
from .bluesky import Bluesky, post_text
from .config import Settings
from .feeds import fetch_all
from .photos import PhotoFinder
from .pipeline import balance, outlet_names
from .researcher import clean_title
from .state import State
from .store import Article, Source, load_all, load_article, make_slug, recent_titles, save_article

log = logging.getLogger(__name__)

MAX_BODY_WORDS = 900
ITEM_ID = re.compile(r"[0-9a-f]{12}")
_BSKY_POST = re.compile(r"^https://bsky\.app/profile/([^/]+)/post/[A-Za-z0-9]+/?$")
# What a desk run may change, and so what `submit` commits and the gate accepts.
SUBMIT_PATHS = ("content/articles/", "content/images/", "data/state.json")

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


def articles_today(settings: Settings, now: datetime | None = None) -> int:
    """Articles published today (Madrid time), plus desk articles waiting for review."""
    tz = ZoneInfo(settings.timezone)
    today = (now or datetime.now(tz)).astimezone(tz).date()
    published = sum(1 for a in load_all(settings.content_dir) if a.date.astimezone(tz).date() == today)
    return published + pending_reviews(settings)


def github_repo(settings: Settings, run=subprocess.run) -> str:
    """owner/name of the repository, from the `origin` remote."""
    remote = run(["git", "remote", "get-url", "origin"], cwd=settings.root, check=True,
                 capture_output=True, text=True).stdout.strip()
    match = re.search(r"[:/]([^/:]+)/([^/]+?)(?:\.git)?/?$", remote)
    if not match:
        raise SubmitError(f"can't tell the GitHub repository from the remote {remote!r}")
    return f"{match.group(1)}/{match.group(2)}"


def pending_reviews(settings: Settings, run=subprocess.run) -> int:
    """Open desk pull requests with articles, waiting for the `publicar` label (review mode).
    They count towards the daily limit, so runs don't pile up articles nobody has approved."""
    try:
        out = run(["gh", "api", f"repos/{github_repo(settings, run)}/pulls?state=open&per_page=100", "--jq",
                   '[.[] | select(.title | startswith("Desk:")) | select(.title != "Desk: titulares descartados")]'
                   ' | length'], cwd=settings.root, check=True, capture_output=True, text=True, timeout=30).stdout
        return int(out.strip() or 0)
    except Exception:  # no gh, no remote, no network: count published articles only
        return 0


def brief(settings: Settings, now: datetime | None = None) -> str:
    """Everything the session needs for one run, as Markdown."""
    cfg = settings.pipeline
    tz = ZoneInfo(settings.timezone)
    now = now or datetime.now(tz)
    published = articles_today(settings, now)
    room = max(0, min(cfg.desk_articles_per_run, cfg.desk_daily_limit - published))
    state = State(settings.state_path)
    items = fetch_all(settings.feeds, cfg.candidate_max_age_hours) if room else []
    candidates = balance([i for i in items if not state.is_used(i.id)], cfg.max_candidates)
    recent = recent_titles(settings.content_dir, cfg.dedupe_window_days)
    sections = ", ".join(f"`{c.slug}` ({c.name})" for c in settings.categories)
    domains = "```json\n" + json.dumps(settings.research.domains) + "\n```"
    accounts = ", ".join(f"{b.handle} ({b.name})" for b in settings.research.bluesky)

    head = [
        f"# Desk brief — {now:%Y-%m-%d %H:%M} (Madrid)",
        f"Published today (including any waiting for review): {published} of the daily limit of {cfg.desk_daily_limit}. "
        f"Stories to publish this run: at most **{room}**.",
    ]
    if not room:
        return "\n\n".join(head + ["The limit is reached: publish nothing and end the run."]) + "\n"
    parts = head + [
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
        "newspapers' sites, their feed links, or any page outside the approved list: the session's permissions only "
        "let WebFetch open approved domains, and any other page would wait for an approval that never comes.",
        "`desk publish` and the gate check every quotation of three or more words («», “” or \"\") against the text "
        "of the draft's sources, word for word. WebFetch shows you a processed version of a page, so copy quotations "
        "from it only when it gives them literally; otherwise report them without quotation marks. PDFs can't be "
        "checked, so they can't back a quotation.",
        "## Rules: choosing stories (editor)",
        editor.SYSTEM,
        "## Rules: research (documentalista)",
        researcher.SYSTEM,
        "## Rules: writing (redactor)",
        writer.SYSTEM,
        "## Draft format for `python -m ainews desk publish .desk/draft.json`",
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


def _load(client: httpx.Client, settings: Settings, url: str) -> tuple[str | None, str | None]:
    """(text, problem) for a source URL: its readable text, if any, and why it can't be cited, if so."""
    if _BSKY_POST.match(url):
        try:
            text = post_text(client, url)
        except (httpx.HTTPError, ValueError) as exc:  # ValueError: an answer that isn't JSON
            return None, f"{url} could not be loaded ({exc.__class__.__name__})"
        return (text, None) if text else (None, f"{url} is not a post of that account")
    try:
        response = client.get(url)
    except httpx.HTTPError as exc:
        return None, f"{url} could not be loaded ({exc.__class__.__name__})"
    if response.status_code >= 400:
        return None, f"{url} returned HTTP {response.status_code}"
    final = str(response.url)
    if final != url and not _source_for(settings, final, ""):
        return None, f"{url} redirects to {final}, which is not an approved source"
    kind = response.headers.get("content-type", "").lower()
    if "pdf" in kind or urlparse(final).path.lower().endswith(".pdf"):
        return None, None
    if "html" in kind or "xml" in kind:
        return quotes.html_to_text(response.text), None
    return (response.text, None) if kind.startswith("text/") or not kind else (None, None)


def http_client(settings: Settings) -> httpx.Client:
    return httpx.Client(timeout=20, follow_redirects=True,
                        headers={"User-Agent": f"NoticIAsBot/1.0 (+{settings.base_url}/acerca/)"})


def text_problems(settings: Settings, title: str, dek: str, body: str, category: str, tags: list[str]) -> list[str]:
    """The checks on an article's text, shared with the gate."""
    problems = []
    if not settings.category(category):
        problems.append(f"unknown category {category!r}")
    if not title:
        problems.append("missing title")
    if not dek:
        problems.append("missing dek")
    words = len(body.split())
    if words < writer.MIN_BODY_WORDS or words > MAX_BODY_WORDS:
        problems.append(f"body has {words} words; it must have {writer.MIN_BODY_WORDS}-{MAX_BODY_WORDS}")
    outlet = writer.mentions_outlet("\n".join([title, dek, body, *tags]), outlet_names(settings))
    if outlet:
        problems.append(f"the text names a news outlet ({outlet}); attribute facts to the official sources instead")
    return problems


@dataclass
class SourceCheck:
    sources: list[Source]
    problems: list[str]
    checked: bool = False  # the links were loaded
    texts: dict[str, str] = field(default_factory=dict)  # URL -> readable text
    unreadable: list[str] = field(default_factory=list)  # loaded, but not text (PDFs)

    def quote_problems(self, title: str, dek: str, body: str) -> list[str]:
        """Quotations in the article that aren't word for word in any source (only when links were loaded)."""
        if not self.checked:
            return []
        return quotes.problems(quotes.Checker(self.texts).unverified([title, dek, body]), self.unreadable)


def check_sources(settings: Settings, entries: list[tuple[str, str]], client: httpx.Client | None,
                  check_links: bool) -> SourceCheck:
    """Approved Sources for (url, title) pairs, the problems with them and, if loaded, their text."""
    result = SourceCheck([], [], checked=check_links)
    for url, title in entries:
        source = _source_for(settings, url, title)
        if not source:
            result.problems.append(f"{url or '(empty URL)'} is not from an approved source")
        elif source.url not in [s.url for s in result.sources]:
            result.sources.append(source)
    if not result.sources:
        result.problems.append("no approved sources")
    if check_links and result.sources:
        client = client or http_client(settings)
        for source in result.sources:
            text, problem = _load(client, settings, source.url)
            if problem:
                result.problems.append(problem)
            elif text:
                result.texts[source.url] = text
            else:
                result.unreadable.append(source.url)
    return result


def validate(settings: Settings, draft: dict, client: httpx.Client | None = None, check_links: bool = True) -> Article:
    """Turn a draft into an Article, or raise DraftError listing every problem."""
    category = str(draft.get("category", ""))
    title = str(draft.get("title", "")).strip().rstrip(".")
    dek = str(draft.get("dek", "")).strip()
    body = writer.clean_body(str(draft.get("body_markdown", "")))
    tags = [str(t).strip() for t in draft.get("tags") or [] if str(t).strip()][:6]
    problems = text_problems(settings, title, dek, body, category, tags)
    entries = [(str(e.get("url", "")).strip(), str(e.get("title", ""))) for e in draft.get("sources") or []]
    check = check_sources(settings, entries, client, check_links)
    problems += check.problems + check.quote_problems(title, dek, body)
    bad_ids = [str(i) for i in draft.get("item_ids") or [] if not ITEM_ID.fullmatch(str(i))]
    if bad_ids:
        problems.append(f"item_ids must be headline ids from the brief, not {bad_ids}")
    if problems:
        raise DraftError(problems)
    return Article(
        title=title, dek=dek, body=body, category=category, date=datetime.now(timezone.utc),
        slug=make_slug(title), tags=tags, location=str(draft.get("location", "")).strip(),
        sources=check.sources, model=str(draft.get("model", "")).strip() or "Claude Code",
    )


def publish(settings: Settings, draft_path: Path, photos: PhotoFinder | None = None,
            check_links: bool = True, dry_run: bool = False) -> Article:
    draft = json.loads(draft_path.read_text(encoding="utf-8"))
    if articles_today(settings) >= settings.pipeline.desk_daily_limit:
        raise DraftError([f"the daily limit of {settings.pipeline.desk_daily_limit} articles is reached "
                          "(published today plus desk pull requests waiting for review)"])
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
    bad = [i for i in item_ids if not ITEM_ID.fullmatch(i)]
    if bad:
        raise ValueError(f"not headline ids from the brief: {bad}")
    state = State(settings.state_path)
    state.prune(settings.pipeline.state_retention_days)
    state.mark_used(item_ids)
    state.save()


def bluesky_search(settings: Settings, query: str, account: str = "") -> list[dict]:
    return Bluesky(settings.research, settings.pipeline.bluesky_lookback_days).search(query, account)


class SubmitError(RuntimeError):
    pass


def changed_paths(settings: Settings, run=subprocess.run) -> list[str]:
    """Paths changed or added in the working tree (ignored files excluded)."""
    out = run(["git", "status", "--porcelain=v1", "-z", "--untracked-files=all"], cwd=settings.root,
              check=True, capture_output=True, text=True).stdout
    entries = out.split("\0")
    paths, i = [], 0
    while i < len(entries):
        entry = entries[i]
        if len(entry) > 3:
            paths.append(entry[3:])
            if "R" in entry[:2] or "C" in entry[:2]:
                i += 1  # the original path of a rename follows
        i += 1
    return paths


def submit(settings: Settings, branch: str, run=subprocess.run, sleep=time.sleep) -> str:
    """Commit this run's articles, photos and used headlines on `branch`, push it and open the
    pull request that the Desk gate checks and publishes. Returns its URL, or a message."""
    if not re.fullmatch(r"claude/[A-Za-z0-9._/-]+", branch) or ".." in branch:
        raise SubmitError(f"the branch must be this session's claude/… branch, not {branch!r}")

    def git(*args: str, check: bool = True) -> subprocess.CompletedProcess:
        return run(["git", *args], cwd=settings.root, check=check, capture_output=True, text=True)

    paths = changed_paths(settings, run)
    other = [p for p in paths if not p.startswith(SUBMIT_PATHS)]
    if other:
        raise SubmitError("only articles, photos and data/state.json can be submitted; also changed: "
                          + ", ".join(other) + ". Undo those changes first.")
    if not paths:
        return "Nothing to submit."
    articles = [load_article(settings.root / p) for p in paths if p.startswith("content/articles/") and p.endswith(".md")]
    titles = [a.title for a in articles]
    title = ("Desk: " + " · ".join(titles) if titles else "Desk: titulares descartados")[:250]

    if git("rev-parse", "--abbrev-ref", "HEAD").stdout.strip() != branch:
        exists = git("rev-parse", "--verify", "--quiet", f"refs/heads/{branch}", check=False).returncode == 0
        git("switch", branch) if exists else git("switch", "-c", branch)
    git("add", "--", *paths)
    git("commit", "-m", title)
    for attempt in range(4):
        pushed = git("push", "-u", "origin", branch, check=False)
        if pushed.returncode == 0:
            break
        if attempt == 3:
            raise SubmitError(f"git push failed: {pushed.stderr.strip()}")
        sleep(2 ** (attempt + 1))

    repo = github_repo(settings, run)
    lines = [f"- **{a.title}** ({a.category}). Fuentes: {', '.join(s.name for s in a.sources)}" for a in articles]
    body = "\n".join(lines or ["Sin noticias: solo se registran titulares descartados."])
    body += ("\n\nAbierta por una sesión de Claude Code (modo desk). El workflow Desk gate la revisa con el "
             "código de master y la publica; ver docs/DESK.md.")
    created = run(["gh", "api", "-X", "POST", f"repos/{repo}/pulls",
                   "-f", f"title={title}", "-f", f"head={branch}", "-f", "base=master", "-f", f"body={body}",
                   "--jq", ".html_url"], cwd=settings.root, check=False, capture_output=True, text=True)
    if created.returncode != 0:
        raise SubmitError(f"opening the pull request failed: {(created.stderr or created.stdout).strip()}")
    return created.stdout.strip()
