import json
from datetime import datetime, timedelta, timezone

import httpx

from ainews import social
from ainews.social import Poster, SocialState, XAuth, pick_for_x, x_text
from ainews.store import Article, save_article

NOW = datetime(2026, 12, 16, 12, 0, tzinfo=timezone.utc)


def article(title, minutes_ago, slug=None):
    return Article(title=title, dek="Entradilla.", body="Texto.", category="economia",
                   date=NOW - timedelta(minutes=minutes_ago), slug=slug or title.lower().replace(" ", "-"))


def x_auth(tmp_path, refresh="secret-rt", key="k" * 40):
    return XAuth("cid", "csecret", refresh, key, tmp_path / "x_token.enc")


def token_server(seen, issue_new=True):
    def handler(request):
        form = dict(pair.split("=") for pair in request.content.decode().split("&"))
        seen.append((request.headers["authorization"], form))
        body = {"access_token": "at-" + form["refresh_token"], "token_type": "bearer", "expires_in": 7200}
        if issue_new:
            body["refresh_token"] = "rt" + str(len(seen))
        return httpx.Response(200, json=body)
    return httpx.Client(transport=httpx.MockTransport(handler))


def test_x_refresh_tokens_rotate_and_are_stored_encrypted(tmp_path):
    seen = []
    client = token_server(seen)
    auth = x_auth(tmp_path)
    assert auth.access_token(client) == "at-secret-rt"
    assert seen[0][0].startswith("Basic ") and seen[0][1]["grant_type"] == "refresh_token"
    assert b"rt1" not in auth.store.read_bytes()            # encrypted at rest
    assert x_auth(tmp_path).access_token(client) == "at-rt1"  # the next run uses the rotated token
    # A new X_REFRESH_TOKEN secret (after x-login) wins over the stored token.
    assert x_auth(tmp_path, refresh="new-secret").access_token(client) == "at-new-secret"
    # A changed X_TOKEN_KEY can't decrypt the file: fall back to the secret.
    assert x_auth(tmp_path, refresh="new-secret", key="other").access_token(client) == "at-new-secret"


def test_x_refresh_failure_posts_nothing(settings, monkeypatch):
    set_secrets(monkeypatch)
    save_article(settings.content_dir, article("Principal", 20))

    def handler(request):
        if request.method == "GET" or request.url.host == "graph.facebook.com":
            return httpx.Response(200, json={"id": "1"})
        if request.url.path == "/2/oauth2/token":
            return httpx.Response(400, json={"error": "invalid_request"})
        raise AssertionError("must not post without a token")

    client = httpx.Client(transport=httpx.MockTransport(handler))
    assert Poster(settings, client=client).run(NOW) == {"facebook": 1, "x": 0}
    saved = json.loads(settings.social_state_path.read_text())
    assert saved["x"] == {} and "facebook" not in saved["errors"]
    assert saved["errors"]["x"]["error"] == ("refreshing the token failed (HTTP 400: invalid_request); "
                                             "see docs/SOCIAL.md")


def test_a_failing_network_is_recorded_until_it_posts_again(settings, monkeypatch):
    monkeypatch.setenv("FACEBOOK_PAGE_ID", "123")
    monkeypatch.setenv("FACEBOOK_PAGE_TOKEN", "tok")
    save_article(settings.content_dir, article("Principal", 20))
    expired = {"error": {"message": "Error validating access token: Session has expired", "code": 190}}

    def failing(request):
        return httpx.Response(200) if request.method == "GET" else httpx.Response(400, json=expired)

    for hours in (0, 3):  # the first failure's time is kept
        Poster(settings, client=httpx.Client(transport=httpx.MockTransport(failing))).run(NOW + timedelta(hours=hours))
    error = SocialState(settings.social_state_path).errors["facebook"]
    assert error["since"] == NOW.isoformat() and error["last"] == (NOW + timedelta(hours=3)).isoformat()
    assert error["error"] == "HTTP 400: Error validating access token: Session has expired"

    working = httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(200, json={"id": "1"})))
    assert Poster(settings, client=working).run(NOW + timedelta(hours=4))["facebook"] == 1
    assert SocialState(settings.social_state_path).errors == {}
    assert "errors" not in json.loads(settings.social_state_path.read_text())


def test_x_text_fits_and_is_marked():
    text = x_text(article("Palabra " * 60, 0), "https://example.github.io/ai-news/2026/12/16/x/")
    assert len(text) - len("https://example.github.io/ai-news/2026/12/16/x/") + social.X_URL_CHARS <= 280
    assert text.endswith("(Redactada por IA)")


def test_x_takes_the_top_story_of_the_latest_run_within_limits(tmp_path):
    state = SocialState(tmp_path / "social.json")
    run1 = [article("Primera de la mañana", 300), article("Segunda de la mañana", 295)]
    run2 = [article("Principal", 20), article("Secundaria", 15)]
    pick = lambda: pick_for_x(run1 + run2, state, NOW, 2, timedelta(hours=6), timedelta(hours=8))
    assert pick().title == "Principal"
    state.mark("x", "/elsewhere/", NOW - timedelta(hours=2))
    assert pick() is None                                  # within the minimum gap
    state.posted["x"] = {"/a/": (NOW - timedelta(hours=7)).isoformat(), "/b/": (NOW - timedelta(hours=20)).isoformat()}
    assert pick() is None                                  # daily limit reached
    state.posted["x"] = {}
    assert pick_for_x(run1, state, NOW, 2, timedelta(hours=6), timedelta(hours=1)) is None  # too old


def set_secrets(monkeypatch):
    for k, v in {"FACEBOOK_PAGE_ID": "123", "FACEBOOK_PAGE_TOKEN": "tok", "X_CLIENT_ID": "cid",
                 "X_CLIENT_SECRET": "cs", "X_REFRESH_TOKEN": "rt", "X_TOKEN_KEY": "key" * 10}.items():
        monkeypatch.setenv(k, v)


def test_poster_posts_new_articles_once(settings, monkeypatch):
    set_secrets(monkeypatch)
    for a in (article("Vieja", 60 * 30), article("Principal", 20), article("Secundaria", 15)):
        save_article(settings.content_dir, a)
    sent = []

    def handler(request):
        if request.method == "GET":
            return httpx.Response(200)
        sent.append(request)
        if request.url.host == "graph.facebook.com":
            return httpx.Response(200, json={"id": "1_2"})
        if request.url.path == "/2/oauth2/token":
            return httpx.Response(200, json={"access_token": "at", "refresh_token": "rt2"})
        return httpx.Response(201, json={"data": {"id": "99"}})

    client = httpx.Client(transport=httpx.MockTransport(handler))
    assert Poster(settings, client=client).run(NOW) == {"facebook": 2, "x": 1}
    fb = [r for r in sent if r.url.host == "graph.facebook.com"]
    assert fb[0].url.path == "/123/feed" and b"Principal" in fb[0].content and b"ai-news%2F2026%2F12%2F16" in fb[0].content
    x = [r for r in sent if r.url.path == "/2/tweets"]
    assert len(x) == 1 and x[0].headers["authorization"] == "Bearer at"
    assert json.loads(x[0].content)["text"].startswith("Principal\nhttps://example.github.io/ai-news/2026/12/16/principal/")
    assert (settings.root / "data" / "x_token.enc").exists()
    saved = json.loads(settings.social_state_path.read_text())
    assert set(saved["facebook"]) == {"/2026/12/16/principal/", "/2026/12/16/secundaria/"}

    sent.clear()
    assert Poster(settings, client=client).run(NOW + timedelta(minutes=5)) == {"facebook": 0, "x": 0}
    assert not sent


def test_poster_skips_networks_without_secrets_and_pages_not_online(settings, monkeypatch):
    for k in ("FACEBOOK_PAGE_ID", "FACEBOOK_PAGE_TOKEN", "X_CLIENT_ID", "X_CLIENT_SECRET", "X_REFRESH_TOKEN", "X_TOKEN_KEY"):
        monkeypatch.delenv(k, raising=False)
    save_article(settings.content_dir, article("Principal", 20))
    client = httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(500)))
    assert Poster(settings, client=client).run(NOW) == {"facebook": 0, "x": 0}

    monkeypatch.setenv("FACEBOOK_PAGE_ID", "123")
    monkeypatch.setenv("FACEBOOK_PAGE_TOKEN", "tok")
    gets = httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(404)))
    assert Poster(settings, client=gets).run(NOW) == {"facebook": 0, "x": 0}  # page not deployed yet


def test_x_login_exchanges_the_code_with_pkce(monkeypatch):
    import threading
    import webbrowser
    from urllib.parse import parse_qs, urlparse

    def browser(url):
        q = {k: v[0] for k, v in parse_qs(urlparse(url).query).items()}
        assert q["scope"] == "tweet.read tweet.write users.read offline.access" and q["code_challenge_method"] == "S256"
        callback = f"{q['redirect_uri']}?state={q['state']}&code=abc"
        threading.Timer(0.2, lambda: httpx.get(callback)).start()

    monkeypatch.setattr(webbrowser, "open", browser)
    seen = []

    def handler(request):
        seen.append(dict(p.split("=", 1) for p in request.content.decode().split("&")))
        return httpx.Response(200, json={"access_token": "at", "refresh_token": "first-rt"})

    token = social.x_login("cid", "cs", port=8799, client=httpx.Client(transport=httpx.MockTransport(handler)))
    assert token == "first-rt"
    assert seen[0]["grant_type"] == "authorization_code" and seen[0]["code"] == "abc" and len(seen[0]["code_verifier"]) > 43


def test_nothing_is_posted_before_launch(settings, monkeypatch):
    set_secrets(monkeypatch)
    save_article(settings.content_dir, article("Principal", 20))
    settings.launched = False
    sent = []
    client = httpx.Client(transport=httpx.MockTransport(lambda request: sent.append(request) or httpx.Response(200)))
    assert Poster(settings, client=client).run(NOW) == {"facebook": 0, "x": 0}
    assert not sent and not settings.social_state_path.exists()  # nothing recorded either
