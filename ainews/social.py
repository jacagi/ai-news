"""Posts new articles to the site's Facebook Page and X account.

Facebook gets every new article. X charges per post, so it only gets the top stories:
at most `x_daily_limit` posts in 24 hours, `x_min_gap_hours` apart, and from each run
the first article published (the editor's most important story).

A network is used only when its credentials are in the environment:
    FACEBOOK_PAGE_ID, FACEBOOK_PAGE_TOKEN
    X_CLIENT_ID, X_CLIENT_SECRET, X_REFRESH_TOKEN, X_TOKEN_KEY
What has been posted is kept in data/social.json, so an article is never posted twice, and so
is a network's last failure until it posts again: the watchdog reports it (ainews/watchdog.py).

X uses OAuth 2.0 (new X apps can't use OAuth 1.0a). Access tokens last two hours, so each
post first trades the refresh token for a new access token. X may answer with a new refresh
token too; it is kept in data/x_token.enc, encrypted with X_TOKEN_KEY, so the next run can use
it. `python -m ainews social x-login` gets the first refresh token (docs/SOCIAL.md).
"""

from __future__ import annotations

import base64
import hashlib
import json
import logging
import os
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx
from cryptography.fernet import Fernet, InvalidToken

from .config import Settings
from .store import Article, load_all

log = logging.getLogger(__name__)

FACEBOOK_API = "https://graph.facebook.com"
X_API = "https://api.x.com/2/tweets"
X_TOKEN_URL = "https://api.x.com/2/oauth2/token"
X_AUTHORIZE_URL = "https://x.com/i/oauth2/authorize"
X_SCOPES = "tweet.read tweet.write users.read offline.access"
X_MAX_CHARS = 280
X_URL_CHARS = 23  # X counts every link as 23 characters
AI_MARK = "Noticia redactada por IA a partir de fuentes oficiales."


def _fingerprint(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()[:16]


def error_message(response: httpx.Response) -> str:
    """A short description of an API error (the status and the API's own message, nothing secret)."""
    try:
        data = response.json()
    except ValueError:
        data = None
    detail = ""
    if isinstance(data, dict):
        error = data.get("error")
        detail = (error.get("message", "") if isinstance(error, dict)
                  else data.get("error_description") or data.get("detail") or data.get("title") or error or "")
    return f"HTTP {response.status_code}" + (f": {str(detail)[:200]}" if detail else "")


@dataclass
class XAuth:
    """OAuth 2.0 refresh-token flow for a confidential X client."""
    client_id: str
    client_secret: str
    refresh_token: str   # the one in the X_REFRESH_TOKEN secret
    key: str             # X_TOKEN_KEY: any long random string
    store: Path          # data/x_token.enc

    @classmethod
    def from_env(cls, store: Path) -> XAuth | None:
        names = ("X_CLIENT_ID", "X_CLIENT_SECRET", "X_REFRESH_TOKEN", "X_TOKEN_KEY")
        values = [os.environ.get(k, "") for k in names]
        return cls(*values, store=store) if all(values) else None

    def _fernet(self) -> Fernet:
        return Fernet(base64.urlsafe_b64encode(hashlib.sha256(self.key.encode()).digest()))

    def current_refresh_token(self) -> str:
        """The newest refresh token: the stored one, unless the secret was replaced since it was stored."""
        if self.store.exists():
            try:
                saved = json.loads(self._fernet().decrypt(self.store.read_bytes()))
            except (InvalidToken, ValueError):
                log.warning("X: %s can't be decrypted with X_TOKEN_KEY; using X_REFRESH_TOKEN", self.store.name)
            else:
                if saved.get("from_secret") == _fingerprint(self.refresh_token):
                    return saved["refresh_token"]
        return self.refresh_token

    def save_refresh_token(self, token: str) -> None:
        payload = json.dumps({"refresh_token": token, "from_secret": _fingerprint(self.refresh_token)})
        self.store.parent.mkdir(parents=True, exist_ok=True)
        self.store.write_bytes(self._fernet().encrypt(payload.encode()) + b"\n")

    def access_token(self, client: httpx.Client) -> str | None:
        response = client.post(X_TOKEN_URL, auth=(self.client_id, self.client_secret),
                               data={"grant_type": "refresh_token", "refresh_token": self.current_refresh_token()})
        if response.status_code >= 400:
            log.error("X: refreshing the token failed (%s): %s. Run `python -m ainews social x-login` "
                      "and update the X_REFRESH_TOKEN secret.", response.status_code, response.text[:300])
            self.error = f"refreshing the token failed ({error_message(response)}); see docs/SOCIAL.md"
            return None
        data = response.json()
        if data.get("refresh_token"):
            self.save_refresh_token(data["refresh_token"])  # save before posting: the old one may be spent
        return data["access_token"]


def article_url(settings: Settings, article: Article) -> str:
    return settings.base_url + article.url_path


def facebook_text(article: Article) -> str:
    return f"{article.title}\n\n{article.dek}\n\n{AI_MARK}"


def x_text(article: Article, url: str) -> str:
    suffix = "\n\n(Redactada por IA)"
    room = X_MAX_CHARS - X_URL_CHARS - len(suffix) - 1
    title = article.title if len(article.title) <= room else article.title[: room - 1].rstrip() + "…"
    return f"{title}\n{url}{suffix}"


class SocialState:
    def __init__(self, path: Path):
        self.path = path
        data = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
        self.posted: dict[str, dict[str, str]] = {k: data.get(k, {}) for k in ("facebook", "x")}
        self.errors: dict[str, dict[str, str]] = data.get("errors") or {}  # network -> since, last, error

    def fail(self, network: str, message: str, when: datetime) -> None:
        stamp = when.isoformat(timespec="seconds")
        since = self.errors.get(network, {}).get("since", stamp)
        self.errors[network] = {"since": since, "last": stamp, "error": message}

    def ok(self, network: str) -> None:
        self.errors.pop(network, None)

    def done(self, network: str, key: str) -> bool:
        return key in self.posted[network]

    def mark(self, network: str, key: str, when: datetime) -> None:
        self.posted[network][key] = when.isoformat(timespec="seconds")

    def times(self, network: str) -> list[datetime]:
        return [datetime.fromisoformat(v) for v in self.posted[network].values()]

    def prune(self, keep_days: int, now: datetime) -> None:
        cutoff = now - timedelta(days=keep_days)
        for network, entries in self.posted.items():
            self.posted[network] = {k: v for k, v in entries.items() if datetime.fromisoformat(v) >= cutoff}

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = {k: dict(sorted(v.items())) for k, v in self.posted.items()}
        if self.errors:
            payload["errors"] = dict(sorted(self.errors.items()))
        self.path.write_text(json.dumps(payload, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")


def pick_for_x(articles: list[Article], state: SocialState, now: datetime, daily_limit: int,
               min_gap: timedelta, max_age: timedelta) -> Article | None:
    """The top story to post on X now, if the daily limit and gap allow one."""
    recent = [t for t in state.times("x") if t > now - timedelta(hours=24)]
    if len(recent) >= daily_limit or any(t > now - min_gap for t in recent):
        return None
    fresh = [a for a in articles if a.date >= now - max_age and not state.done("x", a.url_path)]
    if not fresh:
        return None
    # The newest run's first article: runs publish their stories in order of importance,
    # a few minutes apart, so take the latest article and walk back to the start of its run.
    fresh.sort(key=lambda a: a.date)
    top = fresh[-1]
    for article in reversed(fresh[:-1]):
        if top.date - article.date > timedelta(minutes=30):
            break
        top = article
    return top


class Poster:
    def __init__(self, settings: Settings, client: httpx.Client | None = None, dry_run: bool = False,
                 require_live: bool = True):
        self.settings = settings
        self.client = client or httpx.Client(timeout=30)
        self.dry_run = dry_run
        self.require_live = require_live
        self.fb_page = os.environ.get("FACEBOOK_PAGE_ID", "")
        self.fb_token = os.environ.get("FACEBOOK_PAGE_TOKEN", "")
        self.x_auth = XAuth.from_env(settings.root / "data" / "x_token.enc")
        self.error = ""  # why the last post failed

    def is_live(self, url: str) -> bool:
        if not self.require_live:
            return True
        try:
            return self.client.get(url, follow_redirects=True).status_code == 200
        except httpx.HTTPError:
            return False

    def post_facebook(self, article: Article, url: str) -> bool:
        if self.dry_run:
            print(f"[facebook] {facebook_text(article)!r} {url}")
            return True
        response = self.client.post(f"{FACEBOOK_API}/{self.fb_page}/feed",
                                    data={"message": facebook_text(article), "link": url, "access_token": self.fb_token})
        if response.status_code >= 400:
            log.error("Facebook post failed (%s): %s", response.status_code, response.text[:500])
            self.error = error_message(response)
            return False
        log.info("Facebook: posted %s (%s)", url, response.json().get("id"))
        return True

    def post_x(self, article: Article, url: str) -> bool:
        text = x_text(article, url)
        if self.dry_run:
            print(f"[x] {text!r}")
            return True
        token = self.x_auth.access_token(self.client)
        if not token:
            self.error = getattr(self.x_auth, "error", "no access token")
            return False
        response = self.client.post(X_API, json={"text": text}, headers={"Authorization": f"Bearer {token}"})
        if response.status_code >= 400:
            log.error("X post failed (%s): %s", response.status_code, response.text[:500])
            self.error = error_message(response)
            return False
        log.info("X: posted %s (%s)", url, response.json().get("data", {}).get("id"))
        return True

    def run(self, now: datetime | None = None) -> dict[str, int]:
        cfg = self.settings.social
        now = now or datetime.now(timezone.utc)
        if not self.settings.launched and not self.dry_run:
            log.info("Not launched (launched: false in config/site.yaml): posting nothing")
            return {"facebook": 0, "x": 0}
        state = SocialState(self.settings.social_state_path)
        articles = load_all(self.settings.content_dir)
        counts = {"facebook": 0, "x": 0}
        live: dict[str, bool] = {}

        def ready(article: Article) -> bool:
            url = article_url(self.settings, article)
            if url not in live:
                live[url] = self.is_live(url)
                if not live[url]:
                    log.warning("Not posting %s yet: the page is not online", url)
            return live[url]

        if cfg.facebook and self.fb_page and self.fb_token:
            cutoff = now - timedelta(hours=cfg.facebook_max_age_hours)
            for article in sorted((a for a in articles if a.date >= cutoff), key=lambda a: a.date):
                if not state.done("facebook", article.url_path) and ready(article):
                    if self.post_facebook(article, article_url(self.settings, article)):
                        state.mark("facebook", article.url_path, now)
                        state.ok("facebook")
                        counts["facebook"] += 1
                    elif not self.dry_run:
                        state.fail("facebook", self.error, now)
        elif cfg.facebook:
            log.info("Facebook: FACEBOOK_PAGE_ID or FACEBOOK_PAGE_TOKEN not set; skipping")

        if cfg.x and self.x_auth:
            top = pick_for_x(articles, state, now, cfg.x_daily_limit, timedelta(hours=cfg.x_min_gap_hours),
                             timedelta(hours=cfg.x_max_age_hours))
            if top and ready(top):
                if self.post_x(top, article_url(self.settings, top)):
                    state.mark("x", top.url_path, now)
                    state.ok("x")
                    counts["x"] += 1
                elif not self.dry_run:
                    state.fail("x", self.error, now)
        elif cfg.x:
            log.info("X: X_CLIENT_ID, X_CLIENT_SECRET, X_REFRESH_TOKEN or X_TOKEN_KEY not set; skipping")

        if not self.dry_run and (any(counts.values()) or state.path.exists() or state.errors):
            state.prune(30, now)
            state.save()
        return counts


def x_login(client_id: str, client_secret: str, port: int = 8765, client: httpx.Client | None = None) -> str:
    """One-off, on your own computer: authorise the X account and return a refresh token.

    The X app must have "Type of App: Web App (confidential client)", read and write permission,
    and the callback URL http://127.0.0.1:<port>/callback."""
    import http.server
    import secrets
    import webbrowser
    from urllib.parse import parse_qs, urlencode, urlparse

    redirect_uri = f"http://127.0.0.1:{port}/callback"
    verifier = secrets.token_urlsafe(64)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    state = secrets.token_urlsafe(16)
    url = X_AUTHORIZE_URL + "?" + urlencode({
        "response_type": "code", "client_id": client_id, "redirect_uri": redirect_uri, "scope": X_SCOPES,
        "state": state, "code_challenge": challenge, "code_challenge_method": "S256",
    })
    received: dict[str, str] = {}

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802
            query = parse_qs(urlparse(self.path).query)
            received.update({k: v[0] for k, v in query.items()})
            self.send_response(200)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.end_headers()
            self.wfile.write("Listo: vuelve a la terminal.".encode())

        def log_message(self, *args):
            pass

    print(f"Open this address and authorise the app with the X account that will post:\n\n{url}\n")
    webbrowser.open(url)
    with http.server.HTTPServer(("127.0.0.1", port), Handler) as server:
        while "code" not in received and "error" not in received:
            server.handle_request()
    if received.get("state") != state or "code" not in received:
        raise RuntimeError(f"X authorisation failed: {received.get('error', 'state mismatch')}")
    client = client or httpx.Client(timeout=30)
    response = client.post(X_TOKEN_URL, auth=(client_id, client_secret), data={
        "grant_type": "authorization_code", "code": received["code"], "redirect_uri": redirect_uri,
        "code_verifier": verifier, "client_id": client_id,
    })
    response.raise_for_status()
    token = response.json().get("refresh_token")
    if not token:
        raise RuntimeError("X returned no refresh token: is the offline.access scope allowed for the app?")
    return token
