"""The Desk gate: checks a desk session's pull request and publishes it.

Runs in GitHub Actions on `pull_request_target`, so it uses master's code and workflow,
never the pull request's. Nothing from the pull request is executed: its files are read
from git as data and checked with the same rules as `desk publish`, plus:

- it may only add articles and photos and record used headlines in data/state.json;
- files must be plain files, articles recent and new, photos real WebP images used by them;
- the daily limit (`desk_daily_limit`) is enforced here too.

Used headlines are recorded at once (that publishes nothing). Articles are published when
the repository variable DESK_AUTOPUBLISH is "true" or the pull request has the label
`publicar`; otherwise the gate leaves a comment and waits for the label. Articles a person
approved with the label get `reviewed: true`, so the site says a person reviewed them.

    python -m ainews gate --head refs/remotes/pr/head --pr 12 [--publish]
"""

from __future__ import annotations

import io
import json
import logging
import os
import re
import subprocess
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import quote, urlparse
from zoneinfo import ZoneInfo

import httpx
from PIL import Image

from . import writer
from .config import Settings
from .desk import check_sources, text_problems
from .github import GitHubAPI
from .state import State
from .store import Article, load_all, make_slug, parse_article, split_front_matter

log = logging.getLogger(__name__)

APPROVE_LABEL = "publicar"
ARTICLE_PATH = re.compile(r"content/articles/(\d{4})/(\d{2})/(\d{2})-([a-z0-9]+(?:-[a-z0-9]+)*)\.md")
IMAGE_PATH = re.compile(r"content/images/\d{4}/\d{2}/[0-9a-f]{12}(?:-\d+)?\.webp")
STATE_PATH = "data/state.json"
MAX_ARTICLE_BYTES = 200_000
MAX_IMAGE_BYTES = 3_000_000
MAX_STATE_BYTES = 2_000_000
MAX_NEW_HEADLINES = 300
PHOTO_HOSTS = ("lamoncloa.gob.es", "upload.wikimedia.org")
PHOTO_PAGE_HOSTS = ("lamoncloa.gob.es", "commons.wikimedia.org")
REPEAT_SIMILARITY = 0.7
# Front matter that only the gate, or a later edit on master, may write.
GATE_KEYS = {"reviewed": "the gate records that a person approved it",
             "corrections": "corrections are added to published articles"}
REVIEWED_LINE = b"reviewed: true\n"


@dataclass
class Change:
    status: str  # A, M, D, T…
    mode: str    # mode after the change, e.g. 100644
    path: str


@dataclass
class Review:
    problems: list[str] = field(default_factory=list)
    articles: dict[str, Article] = field(default_factory=dict)   # path -> article
    images: list[str] = field(default_factory=list)
    new_headlines: dict[str, str] = field(default_factory=dict)  # headline id -> when used


class Repo:
    """Read-only access to the pull request's commits, as data."""

    def __init__(self, root: Path):
        self.root = root

    def git(self, *args: str) -> bytes:
        return subprocess.run(["git", *args], cwd=self.root, check=True, capture_output=True).stdout

    def merge_base(self, a: str, b: str) -> str:
        return self.git("merge-base", a, b).decode().strip()

    def changes(self, base: str, head: str) -> list[Change]:
        out = self.git("diff", "--raw", "-z", "--no-renames", "--no-abbrev", base, head).split(b"\0")
        result, i = [], 0
        while i + 1 < len(out):
            meta = out[i].decode()
            if not meta.startswith(":"):
                i += 1
                continue
            _, mode, _, _, status = meta[1:].split(" ")
            result.append(Change(status[0], mode, out[i + 1].decode("utf-8", "replace")))
            i += 2
        return result

    def size(self, rev: str, path: str) -> int:
        return int(self.git("cat-file", "-s", f"{rev}:{path}").decode())

    def read(self, rev: str, path: str) -> bytes:
        return self.git("cat-file", "blob", f"{rev}:{path}")

    def has(self, rev: str, path: str) -> bool:
        return subprocess.run(["git", "cat-file", "-e", f"{rev}:{path}"], cwd=self.root,
                              capture_output=True).returncode == 0


def _words(title: str) -> set[str]:
    return set(make_slug(title).split("-"))


def _similarity(a: str, b: str) -> float:
    wa, wb = _words(a), _words(b)
    return len(wa & wb) / len(wa | wb) if wa and wb else 0.0


def review(settings: Settings, repo: Repo, base: str, head: str, now: datetime | None = None,
           client: httpx.Client | None = None, check_links: bool = True) -> Review:
    """Check the changes from `base` (where the branch started) to `head` against the
    working tree, which is master. Collects every problem instead of stopping at the first."""
    now = now or datetime.now(timezone.utc)
    result = Review()
    problems = result.problems
    state_changed = False

    for change in repo.changes(base, head):
        allowed = ((change.status == "A" and (ARTICLE_PATH.fullmatch(change.path) or IMAGE_PATH.fullmatch(change.path)))
                   or (change.status == "M" and change.path == STATE_PATH))
        if not allowed:
            problems.append(f"{change.path}: a desk pull request may only add articles and photos and update "
                            f"{STATE_PATH} (change type {change.status})")
        elif change.mode != "100644":
            problems.append(f"{change.path}: not a plain file (mode {change.mode})")
        elif change.path == STATE_PATH:
            state_changed = True
        elif change.path.startswith("content/images/"):
            result.images.append(change.path)
        else:
            if repo.size(head, change.path) > MAX_ARTICLE_BYTES:
                problems.append(f"{change.path}: too large")
                continue
            try:
                raw = repo.read(head, change.path).decode("utf-8")
                result.articles[change.path] = parse_article(raw)
            except Exception as exc:  # anything malformed in the file
                problems.append(f"{change.path}: can't be read as an article ({exc.__class__.__name__}: {exc})")
                continue
            for key in sorted(GATE_KEYS.keys() & split_front_matter(raw)[0].keys()):
                problems.append(f"{change.path}: a new article can't set `{key}`: {GATE_KEYS[key]}")

    for path, article in result.articles.items():
        problems += [f"{path}: {p}" for p in _article_problems(settings, path, article, result.images, now,
                                                                 client, check_links)]
    problems += _image_problems(repo, head, result)
    if state_changed:
        problems += _state_problems(settings, repo, base, head, now, result)
    problems += _limit_problems(settings, result, now)
    return result


def _type_problems(article: Article) -> list[str]:
    """Front matter of the wrong shape (checked before anything turns values into text)."""
    strings = {"title": article.title, "dek": article.dek, "category": article.category, "slug": article.slug,
               "location": article.location, "model": article.model}
    problems = [f"{k} must be text" for k, v in strings.items() if not isinstance(v, str)]
    if not isinstance(article.tags, list) or not all(isinstance(t, str) for t in article.tags):
        problems.append("tags must be a list of text")
    if not all(isinstance(getattr(s, k), str) for s in article.sources for k in ("name", "title", "url")):
        problems.append("sources must have a text name, title and url")
    if article.aliases:
        problems.append("a new article can't have aliases")
    if article.image is not None and not (isinstance(article.image, dict) and all(
            isinstance(v, (str, int, bool)) for v in article.image.values())):
        problems.append("the photo metadata has the wrong shape")
    return problems


def _article_problems(settings: Settings, path: str, article: Article, new_images: list[str], now: datetime,
                      client: httpx.Client | None, check_links: bool) -> list[str]:
    try:
        problems = _type_problems(article)
        if problems:
            return problems
        problems = text_problems(settings, article.title, article.dek, article.body, article.category, article.tags)
        if writer.clean_body(article.body) != article.body:
            problems.append("the body has links, images, HTML or level-1 headings")
        match = ARTICLE_PATH.fullmatch(path)
        date = article.date if article.date.tzinfo else article.date.replace(tzinfo=timezone.utc)
        if f"{date.astimezone(timezone.utc):%Y/%m/%d}" != "/".join(match.groups()[:3]) or article.slug != match.group(4):
            problems.append("the file name doesn't match the article's date and slug")
        if not now - timedelta(hours=36) <= date <= now + timedelta(minutes=10):
            problems.append(f"the date {date.isoformat()} is not from the last day and a half")
        if (settings.root / path).exists():
            problems.append("an article with this file name is already published")
        for other in load_all(settings.content_dir):
            if other.date >= now - timedelta(days=settings.pipeline.dedupe_window_days) and \
                    _similarity(other.title, article.title) >= REPEAT_SIMILARITY:
                problems.append(f"it repeats a published article: {other.title!r}")
        check = check_sources(settings, [(s.url, s.title) for s in article.sources], client, check_links)
        problems += check.problems + check.quote_problems(article.title, article.dek, article.body)
        approved = {s.url: s.name for s in check.sources}
        for given in article.sources:
            if given.url in approved and given.name != approved[given.url]:
                problems.append(f"source {given.url} is named {given.name!r}; it is {approved[given.url]!r}")
        if not article.model.strip():
            problems.append("no model named")
        if article.image is not None:
            problems += _photo_problems(settings, article.image, new_images)
        return problems
    except Exception as exc:  # wrong types in the front matter
        return [f"invalid article ({exc.__class__.__name__}: {exc})"]


def _photo_problems(settings: Settings, image: dict, new_images: list[str]) -> list[str]:
    problems = []
    if not isinstance(image, dict):
        return ["the photo metadata is not a mapping"]
    for key in ("file", "thumb", "image_url", "page_url", "credit", "license"):
        if not isinstance(image.get(key), str) or not image[key].strip():
            problems.append(f"the photo has no {key}")
    if problems:
        return problems
    for key in ("file", "thumb"):
        path = f"content/images/{image[key]}"
        if not IMAGE_PATH.fullmatch(path):
            problems.append(f"the photo {key} {image[key]!r} is not a stored photo's name")
        elif path not in new_images and not (settings.root / path).is_file():
            problems.append(f"the photo file {path} is missing")
    if not _on_hosts(image["image_url"], PHOTO_HOSTS):
        problems.append(f"the photo comes from {image['image_url']}, not La Moncloa or Wikimedia Commons")
    if not _on_hosts(image["page_url"], PHOTO_PAGE_HOSTS):
        problems.append(f"the photo page {image['page_url']} is not on La Moncloa or Wikimedia Commons")
    if image.get("license_url") and urlparse(str(image["license_url"])).scheme not in ("http", "https"):
        problems.append("the photo licence link is not a web address")
    if not image.get("archive") and not image["credit"].startswith("Pool Moncloa"):
        problems.append("a La Moncloa photo must be credited to Pool Moncloa")
    return problems


def _on_hosts(url: str, hosts: tuple[str, ...]) -> bool:
    parts = urlparse(url)
    host = (parts.hostname or "").lower()
    return parts.scheme in ("http", "https") and any(host == h or host.endswith("." + h) for h in hosts)


def _image_problems(repo: Repo, head: str, result: Review) -> list[str]:
    used = {f"content/images/{a.image.get(k)}" for a in result.articles.values()
            if isinstance(a.image, dict) for k in ("file", "thumb")}
    problems = []
    for path in result.images:
        if path not in used:
            problems.append(f"{path}: not used by any article in this pull request")
            continue
        if repo.size(head, path) > MAX_IMAGE_BYTES:
            problems.append(f"{path}: too large")
            continue
        try:
            with Image.open(io.BytesIO(repo.read(head, path))) as image:
                image.verify()
                if image.format != "WEBP" or image.width > 1200 or image.height > 2400:
                    problems.append(f"{path}: must be a WebP image at most 1200 px wide")
        except Exception as exc:
            problems.append(f"{path}: not a valid image ({exc.__class__.__name__})")
    return problems


def _used(raw: bytes) -> dict[str, str]:
    data = json.loads(raw)
    used = data.get("used_items") if isinstance(data, dict) else None
    if not isinstance(used, dict) or not all(isinstance(k, str) and isinstance(v, str) for k, v in used.items()):
        raise ValueError("used_items must map headline ids to dates")
    return used


def _state_problems(settings: Settings, repo: Repo, base: str, head: str, now: datetime, result: Review) -> list[str]:
    if repo.size(head, STATE_PATH) > MAX_STATE_BYTES:
        return [f"{STATE_PATH}: too large"]
    try:
        before = _used(repo.read(base, STATE_PATH)) if repo.has(base, STATE_PATH) else {}
        after = _used(repo.read(head, STATE_PATH))
    except ValueError as exc:
        return [f"{STATE_PATH}: {exc}"]
    problems = []
    keep_until = now - timedelta(days=settings.pipeline.state_retention_days + 1)
    for key in before.keys() - after.keys():
        try:
            if datetime.fromisoformat(before[key]) >= keep_until:
                problems.append(f"{STATE_PATH}: removes the recent headline {key}")
        except ValueError:
            pass  # an unreadable old date: dropping it is harmless
    new = {k: after[k] for k in after.keys() - before.keys()}
    if len(new) > MAX_NEW_HEADLINES:
        problems.append(f"{STATE_PATH}: marks {len(new)} headlines as used at once")
    for key, when in new.items():
        try:
            datetime.fromisoformat(when)
        except ValueError:
            problems.append(f"{STATE_PATH}: {key} has no valid date")
            continue
        if not re.fullmatch(r"[0-9a-f]{12}", key):
            problems.append(f"{STATE_PATH}: {key!r} is not a headline id")
    result.new_headlines = new
    return problems


def _limit_problems(settings: Settings, result: Review, now: datetime) -> list[str]:
    tz = ZoneInfo(settings.timezone)
    today = now.astimezone(tz).date()
    published = sum(1 for a in load_all(settings.content_dir) if a.date.astimezone(tz).date() == today)
    try:
        new = sum(1 for a in result.articles.values() if a.date.astimezone(tz).date() == today)
    except Exception:
        return []
    limit = settings.pipeline.desk_daily_limit
    return [f"publishing would exceed the daily limit of {limit} articles"] if new and published + new > limit else []


def apply(settings: Settings, repo: Repo, head: str, result: Review, articles: bool,
          reviewed: bool = False) -> list[str]:
    """Write the checked changes into the working tree (master). Returns the paths written.
    `reviewed`: a person approved the articles, which then say so."""
    written = []
    if result.new_headlines:
        state = State(settings.state_path)
        for key, when in result.new_headlines.items():
            state.used.setdefault(key, when)
        state.save()
        written.append(STATE_PATH)
    if articles:
        for path in [*result.images, *result.articles]:
            data = repo.read(head, path)
            if reviewed and path in result.articles:
                data = mark_reviewed(data)
            target = settings.root / path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
            written.append(path)
    return written


def mark_reviewed(data: bytes) -> bytes:
    """The article file with `reviewed: true` added to its front matter (which the review made sure
    doesn't have that key already)."""
    opening = b"---\n"
    if not data.startswith(opening):
        raise ValueError("an article file starts with its front matter")
    return opening + REVIEWED_LINE + data[len(opening):]


class GitHub(GitHubAPI):
    """What the gate does on GitHub."""

    def close(self, pr: int) -> None:
        self._call("PATCH", f"/pulls/{pr}", json={"state": "closed"})

    def delete_branch(self, ref: str) -> None:
        self._call("DELETE", f"/git/refs/heads/{quote(ref, safe='/')}")

    def is_open(self, pr: int) -> bool:
        """False once the pull request is closed. When GitHub can't say, the gate goes on."""
        response = self._call("GET", f"/pulls/{pr}")
        return response.status_code != 200 or response.json().get("state") == "open"

    def remove_label(self, pr: int) -> None:
        """Take the approval off: new commits need a new approval. Fine if it isn't there."""
        self.client.request("DELETE", self.base + f"/issues/{pr}/labels/{APPROVE_LABEL}")

    def ensure_label(self) -> None:
        self.create_label(APPROVE_LABEL, "b3261e", "Desk gate: publish this pull request")

    def publish_site(self) -> None:
        self._call("POST", "/actions/workflows/newsroom.yml/dispatches",
                   json={"ref": "master", "inputs": {"publish_only": "true"}})


def _commit_and_push(settings: Settings, paths: list[str], message: str) -> None:
    def git(*args: str) -> subprocess.CompletedProcess:
        return subprocess.run(["git", *args], cwd=settings.root, check=False, capture_output=True, text=True)

    git("add", "--", *paths)
    if git("diff", "--cached", "--quiet").returncode == 0:
        return
    if git("-c", "user.name=ai-news-bot", "-c", "user.email=41898282+github-actions[bot]@users.noreply.github.com",
           "commit", "-m", message).returncode != 0:
        raise RuntimeError("git commit failed")
    pushed = git("push", "origin", "HEAD:master")
    if pushed.returncode != 0:
        raise RuntimeError(f"git push failed: {pushed.stderr.strip()}")


def run_gate(settings: Settings, head: str, pr: int, head_ref: str, publish: bool, github: GitHub,
             now: datetime | None = None, client: httpx.Client | None = None, check_links: bool = True,
             reviewed: bool = False) -> int:
    """Check pull request `pr` at commit `head` and act on it. Returns the exit code (1 when rejected).
    `reviewed`: publishing because a person added the label, not automatically."""
    if not github.is_open(pr):
        log.info("Pull request %s is closed: nothing to do", pr)
        return 0
    repo = Repo(settings.root)
    for attempt in range(3):
        if attempt:  # master moved while the gate ran: check again against the latest master
            subprocess.run(["git", "fetch", "origin", "master"], cwd=settings.root, check=True, capture_output=True)
            subprocess.run(["git", "reset", "--hard", "origin/master"], cwd=settings.root, check=True,
                           capture_output=True)
            subprocess.run(["git", "clean", "-fdq", "--", "content"], cwd=settings.root, check=True,
                           capture_output=True)
        result = review(settings, repo, repo.merge_base("HEAD", head), head, now, client, check_links)
        if result.problems:
            github.comment(pr, "**Desk gate: rechazada.** No se publica nada.\n\n"
                           + "\n".join(f"- {p}" for p in result.problems))
            github.close(pr)
            log.error("Rejected:\n%s", "\n".join(result.problems))
            return 1
        publishing = publish and bool(result.articles)
        written = apply(settings, repo, head, result, articles=publishing, reviewed=reviewed)
        titles = [a.title for a in result.articles.values()]
        message = ("Publicar noticias (desk): " + "; ".join(titles))[:200] if publishing \
            else "Registrar titulares usados (desk)"
        try:
            _commit_and_push(settings, written, message)
            break
        except RuntimeError as exc:
            log.warning("Attempt %d: %s", attempt + 1, exc)
    else:
        raise RuntimeError("could not push to master")

    if publishing:
        links = "\n".join(f"- {a.title}: {settings.base_url}{a.url_path}" for a in result.articles.values())
        how = "aprobada por una persona" if reviewed else "publicación automática"
        github.comment(pr, f"**Desk gate: publicada** ({how}).\n\n{links}")
        github.close(pr)
        github.delete_branch(head_ref)
        github.publish_site()
    elif result.articles:
        github.remove_label(pr)  # an approval given before these commits doesn't cover them
        github.ensure_label()
        github.comment(pr, f"**Desk gate: revisada, sin problemas.** Los titulares usados ya están registrados. "
                       f"Para publicar, añade la etiqueta `{APPROVE_LABEL}`; para descartarla, cierra la pull request.")
    else:
        github.comment(pr, "**Desk gate:** sin noticias; titulares descartados registrados.")
        github.close(pr)
        github.delete_branch(head_ref)
    return 0


def from_event(event: dict, head: str, publish: bool) -> tuple[str, bool]:
    """The commit to check and whether publishing is approved, from the GitHub event that started
    the run. The workflow allows publishing when automatic publishing is on or the pull request has
    the `publicar` label; but a label approves only the commit it was added to, so after any later
    commit the pull request needs it again."""
    pull = event.get("pull_request") or {}
    head = (pull.get("head") or {}).get("sha") or head  # the event's commit, not whatever is newest now
    labels = {label.get("name") for label in pull.get("labels") or []}
    if publish and APPROVE_LABEL in labels and not approved_now(event):
        log.info("The %s label was added before the latest commits: review again", APPROVE_LABEL)
        publish = False
    return head, publish


def approved_now(event: dict) -> bool:
    """The run was started by a person adding the `publicar` label."""
    return event.get("action") == "labeled" and (event.get("label") or {}).get("name") == APPROVE_LABEL


def main(settings: Settings, head: str, pr: int, publish: bool) -> int:
    head_ref = os.environ.get("HEAD_REF", "")
    if not head_ref.startswith("claude/"):
        raise SystemExit(f"not a desk branch: {head_ref!r}")
    event_path = os.environ.get("GITHUB_EVENT_PATH")
    reviewed = False
    if event_path:
        event = json.loads(Path(event_path).read_text())
        head, publish = from_event(event, head, publish)
        reviewed = publish and approved_now(event)
    github = GitHub.from_env()
    return run_gate(settings, head, pr, head_ref, publish, github, reviewed=reviewed)
