import json

import httpx
import pytest

from ainews import desk
from ainews.state import State
from ainews.store import load_all

from .conftest import BODY, make_item

INE = "https://www.ine.es/prensa/ipc_prensa.htm"
ID1, ID2 = "0123456789ab", "abcdef012345"
BSKY = "https://bsky.app/profile/policia.es/post/3abc123"


def draft(**overrides):
    data = {
        "item_ids": [ID1, ID2], "category": "economia", "title": "La inflación baja al 4% en noviembre.",
        "dek": "El INE confirma la moderación.", "location": "Madrid", "tags": ["IPC", " "],
        "body_markdown": BODY + "\n\n# Contexto\n\n[enlace](javascript:alert(1)) <script>x</script>",
        "sources": [{"url": INE, "title": "Nota de prensa IPC"}, {"url": BSKY, "title": "Policía Nacional"}],
        "photo_subject": "", "model": "claude-opus-5-5",
    }
    data.update(overrides)
    return data


def write(tmp_path, data):
    path = tmp_path / "draft.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


def test_brief_lists_new_headlines_rules_and_sources(settings, monkeypatch):
    state = State(settings.state_path)
    state.mark_used(["id2"])
    state.save()
    monkeypatch.setattr(desk, "fetch_all", lambda feeds, hours: [make_item(1), make_item(2)])
    text = desk.brief(settings)
    assert "[id1]" in text and "[id2]" not in text
    assert "ine.es" in text and "editor jefe" in text and "documentalista" in text and "redactor" in text
    assert "at most **1**" in text
    assert "https://example.es" not in text  # never the newspapers' links


def test_publish_validates_cleans_and_saves(settings, tmp_path):
    settings.pipeline.photos = False
    article = desk.publish(settings, write(tmp_path, draft()), check_links=False)
    assert article.title == "La inflación baja al 4% en noviembre"
    assert "javascript" not in article.body and "<script>" not in article.body and "\n# " not in article.body
    assert [s.name for s in article.sources] == ["INE", "Policía Nacional (Bluesky)"]
    assert article.tags == ["IPC"] and article.model == "claude-opus-5-5"
    assert [a.title for a in load_all(settings.content_dir)] == [article.title]
    state = State(settings.state_path)
    assert state.is_used(ID1) and state.is_used(ID2)


@pytest.mark.parametrize("overrides, problem", [
    ({"category": "opinion"}, "unknown category"),
    ({"body_markdown": "Muy corto."}, "words"),
    ({"body_markdown": BODY + " Lo publicó El País."}, "names a news outlet (El País)"),
    ({"sources": [{"url": "https://elpais.com/economia/ipc.html", "title": "x"}]}, "not from an approved source"),
    ({"sources": [{"url": "https://bsky.app/profile/someone.bsky.social/post/3abc", "title": "x"}]}, "not from an approved source"),
    ({"sources": []}, "no approved sources"),
    ({"item_ids": ["id1"]}, "item_ids"),
])
def test_publish_rejects_bad_drafts(settings, tmp_path, overrides, problem):
    with pytest.raises(desk.DraftError) as error:
        desk.publish(settings, write(tmp_path, draft(**overrides)), check_links=False)
    assert any(problem in p for p in error.value.problems)
    assert not load_all(settings.content_dir)
    assert not State(settings.state_path).is_used(ID1)


def bluesky_post(request, text="La Policía Nacional detiene a 12 personas."):
    handle = request.url.params["uri"].split("/")[2]
    return httpx.Response(200, json={"thread": {"post": {"author": {"handle": handle}, "record": {"text": text}}}})


def test_links_must_load_and_stay_on_approved_sites(settings):
    def handler(request):
        if request.url.host == "api.bsky.app":
            return bluesky_post(request)
        if request.url.path == "/moved":
            return httpx.Response(301, headers={"location": "https://elpais.com/x"})
        if request.url.host == "elpais.com":
            return httpx.Response(200)
        if request.url.path == "/missing":
            return httpx.Response(404)
        return httpx.Response(200)

    client = httpx.Client(transport=httpx.MockTransport(handler), follow_redirects=True)
    desk.validate(settings, draft(), client=client)
    for path, problem in (("/missing", "HTTP 404"), ("/moved", "not an approved source")):
        bad = draft(sources=[{"url": "https://www.ine.es" + path, "title": "x"}])
        with pytest.raises(desk.DraftError) as error:
            desk.validate(settings, bad, client=client)
        assert problem in error.value.problems[0]


def test_skip_marks_headlines_used(settings):
    desk.skip(settings, [ID1])
    assert State(settings.state_path).is_used(ID1)
    with pytest.raises(ValueError):
        desk.skip(settings, ["../../etc"])


def test_daily_limit_stops_brief_and_publish(settings, tmp_path, monkeypatch):
    settings.pipeline.photos = False
    for n in range(settings.pipeline.desk_daily_limit):
        desk.publish(settings, write(tmp_path, draft(title=f"Noticia número {n} sobre la inflación")), check_links=False)
    monkeypatch.setattr(desk, "fetch_all", lambda feeds, hours: pytest.fail("must not fetch feeds"))
    assert "The limit is reached" in desk.brief(settings)
    with pytest.raises(desk.DraftError) as error:
        desk.publish(settings, write(tmp_path, draft(title="Otra más")), check_links=False)
    assert "daily limit" in error.value.problems[0]


def test_cli_publish_reports_problems(settings, tmp_path, monkeypatch, capsys):
    from ainews import cli
    monkeypatch.setattr(cli, "load_settings", lambda: settings)
    assert cli.main(["desk", "publish", str(write(tmp_path, draft(category="x"))), "--no-check-links"]) == 1
    assert "unknown category" in capsys.readouterr().out


def test_quotations_must_be_word_for_word_in_the_sources(settings):
    page = "<html><body><p>El INE confirma que la inflación baja al 4% en noviembre.</p></body></html>"

    def handler(request):
        if request.url.host == "api.bsky.app":
            return bluesky_post(request, "Seguimos vigilando las calles de Madrid")
        if request.url.path.endswith(".pdf"):
            return httpx.Response(200, headers={"content-type": "application/pdf"}, content=b"%PDF-1.4")
        return httpx.Response(200, headers={"content-type": "text/html; charset=utf-8"}, text=page)

    client = httpx.Client(transport=httpx.MockTransport(handler), follow_redirects=True)
    good = draft(body_markdown=BODY + "\n\nLa Policía afirmó: «Seguimos vigilando las calles de Madrid».")
    assert desk.validate(settings, good, client=client)
    bad = draft(body_markdown=BODY + "\n\nLa Policía afirmó: «Seguimos vigilando las calles de Barcelona».",
                sources=[*draft()["sources"], {"url": "https://www.ine.es/nota.pdf", "title": "Nota"}])
    with pytest.raises(desk.DraftError) as error:
        desk.validate(settings, bad, client=client)
    [problem] = error.value.problems
    assert "«Seguimos vigilando las calles de Barcelona»" in problem and "https://www.ine.es/nota.pdf" in problem
