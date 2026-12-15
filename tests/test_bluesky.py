from datetime import datetime, timedelta, timezone

import httpx
import pytest

from ainews.bluesky import Bluesky


def _post(handle, text, age_hours=1, rkey="r1"):
    created = (datetime.now(timezone.utc) - timedelta(hours=age_hours)).isoformat().replace("+00:00", "Z")
    return {"uri": f"at://did:plc:x/app.bsky.feed.post/{rkey}", "author": {"handle": handle},
            "record": {"text": text, "createdAt": created}}


def _client(posts, seen):
    def handler(request: httpx.Request):
        seen.append(request)
        return httpx.Response(200, json={"posts": posts, "feed": [{"post": p} for p in posts]})
    return httpx.Client(transport=httpx.MockTransport(handler))


def test_search_keeps_only_approved_recent_posts(settings):
    seen = []
    posts = [
        _post("yolandadiaz.bsky.social", "Listed account", rkey="a"),
        _post("policia.es", "Domain handle of an approved site", rkey="b"),
        _post("elpais.com", "Newspaper", rkey="c"),
        _post("fake-feijoo.bsky.social", "Impostor", rkey="d"),
        _post("aemet.es", "Too old", age_hours=24 * 30, rkey="e"),
    ]
    bsky = Bluesky(settings.research, lookback_days=7, client=_client(posts, seen))
    results = bsky.search("pensiones")
    # The mock returns every post for every request: duplicates must be merged.
    by_account = {r["account"]: r for r in results}
    assert len(results) == 2 and set(by_account) == {"@yolandadiaz.bsky.social", "@policia.es"}
    assert by_account["@policia.es"]["name"] == "Policía Nacional"
    assert by_account["@policia.es"]["url"] == "https://bsky.app/profile/policia.es/post/b"
    # One search per listed account plus one site-wide search.
    authors = {r.url.params.get("author") for r in seen}
    assert len(seen) == len(settings.research.bluesky) + 1
    assert "policia.es" in authors and None in authors


def test_account_feed_and_unapproved_account(settings):
    seen = []
    bsky = Bluesky(settings.research, lookback_days=7, client=_client([_post("aemet.es", "Aviso")], seen))
    assert bsky.search("", "@aemet.es")[0]["text"] == "Aviso"
    assert seen[0].url.path.endswith("getAuthorFeed")
    with pytest.raises(ValueError):
        bsky.search("algo", "elpais.com")


def test_web_source_lookup(settings):
    r = settings.research
    assert r.web_source_for("https://www.ine.es/prensa/x.htm").name == "INE"
    assert r.web_source_for("https://ec.europa.eu/x").name == "Unión Europea"
    assert r.web_source_for("https://elpais.com/x") is None
    assert r.web_source_for("https://notine.es/x") is None
