from ainews import pipeline
from ainews.build import build_site
from ainews.llm import LLM
from ainews.state import State
from ainews.store import load_all
from ainews.writer import clean_body

from .conftest import BODY, FakeClient, make_item


def _writer_reply(**overrides):
    reply = {
        "publish": True, "skip_reason": "", "title": "El Gobierno aprueba la subida de las pensiones.",
        "dek": "La revalorización será del 3,5 %.", "location": "Madrid", "tags": ["Pensiones", " "],
        "body_markdown": BODY + "\n\n# Contexto\n\n[enlace](javascript:alert(1)) <script>x</script>",
    }
    reply.update(overrides)
    return reply


def _setup(monkeypatch, items):
    monkeypatch.setattr(pipeline, "fetch_all", lambda feeds, hours: items)
    monkeypatch.setattr(pipeline, "source_text", lambda http, item, limit: f"Texto completo de {item.title}")


def test_full_cycle_writes_article_and_builds_site(settings, monkeypatch):
    items = [make_item(1, "El País"), make_item(2, "El Mundo"), make_item(3, "ABC")]
    _setup(monkeypatch, items)
    editor = {"stories": [
        {"angle": "Subida de pensiones", "category": "economia", "item_ids": ["id1", "id2", "nope"], "reason": "Afecta a millones"},
    ]}
    client = FakeClient(editor, _writer_reply())
    published = pipeline.run(settings, llm=LLM("claude-opus-5-5", "medium", client=client))

    assert len(published) == 1
    article = load_all(settings.content_dir)[0]
    assert article.title == "El Gobierno aprueba la subida de las pensiones"
    assert article.category == "economia"
    assert [s.name for s in article.sources] == ["El País", "El Mundo"]
    assert article.tags == ["Pensiones"]
    assert "<script>" not in article.body and "javascript:" not in article.body

    state = State(settings.state_path)
    assert state.is_used("id1") and state.is_used("id2") and not state.is_used("id3")

    # Request shape: structured output, explicit effort, refusal fallback.
    call = client.calls[1]
    assert call["output_config"]["format"]["type"] == "json_schema"
    assert call["output_config"]["effort"] == "medium"
    assert call["fallbacks"] == "default"

    assert build_site(settings) == 1
    html = (settings.output_dir / article.url_path.lstrip("/") / "index.html").read_text()
    assert "El Gobierno aprueba la subida de las pensiones" in html
    assert "<script>" not in html
    assert 'href="/ai-news/static/style.css"' in html
    # An old URL listed in aliases becomes a redirect page to the article.
    article.aliases = ["/2026/01/01/viejo-slug/"]
    from ainews.store import article_path, save_article
    article_path(settings.content_dir, article).unlink()
    save_article(settings.content_dir, article)
    build_site(settings)
    redirect = (settings.output_dir / "2026/01/01/viejo-slug/index.html").read_text()
    assert f'url=/ai-news{article.url_path}' in redirect

    feed = (settings.output_dir / "feed.xml").read_text()
    assert "https://example.github.io/ai-news" + article.url_path in feed


def test_used_items_are_not_offered_again(settings, monkeypatch):
    items = [make_item(1), make_item(2, "El Mundo")]
    _setup(monkeypatch, items)
    s = State(settings.state_path); s.mark_used(["id1"]); s.save()
    client = FakeClient({"stories": []}, _writer_reply())
    pipeline.run(settings, llm=LLM("m", "medium", client=client))
    prompt = client.calls[0]["messages"][0]["content"]
    assert "[id2]" in prompt and "[id1]" not in prompt


def test_writer_skip_marks_items_used_without_publishing(settings, monkeypatch):
    _setup(monkeypatch, [make_item(1)])
    client = FakeClient(
        {"stories": [{"angle": "x", "category": "espana", "item_ids": ["id1"], "reason": "r"}]},
        _writer_reply(publish=False, skip_reason="Es opinión"),
    )
    assert pipeline.run(settings, llm=LLM("m", "medium", client=client)) == []
    assert State(settings.state_path).is_used("id1")


def test_clean_body():
    out = clean_body("# Título\n\n![img](x.png) Ver [aquí](http://a) <b>hola</b>\n\n\n\nFin")
    assert out == "## Título\n\n Ver aquí &lt;b>hola&lt;/b>\n\nFin"
