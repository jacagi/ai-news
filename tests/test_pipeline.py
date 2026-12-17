from datetime import datetime
from types import SimpleNamespace

from ainews import pipeline
from ainews.build import build_site
from ainews.llm import LLM, estimate_cost
from ainews.researcher import WRAP_UP, Dossier, SourceLog, _run_bluesky, clean_title
from ainews.state import State
from ainews.store import Source, load_all
from ainews.writer import clean_body, mentions_outlet, write_article

from .conftest import BODY, FakeBluesky, FakeClient, make_item, response, text_block

INE = "https://www.ine.es/prensa/ipc_prensa.htm"
BSKY = "https://bsky.app/profile/policia.es/post/abc123"
EDITOR = {"stories": [
    {"angle": "El INE publica el IPC de noviembre", "category": "economia", "item_ids": ["id1", "id2", "nope"], "reason": "Afecta a todos"},
]}
DOSSIER = f"""VERIFICADO: sí
HECHOS:
- El IPC subió un 4% interanual en noviembre [{INE}]
- Dato inventado [https://www.ine.es/no-devuelta-por-las-herramientas]
- Dato de prensa [https://elpais.com/economia/ipc.html]
CITAS:
- "Seguimos vigilando" — Policía Nacional [{BSKY}]"""


def research_rounds(dossier=DOSSIER, searches=0):
    search = SimpleNamespace(type="web_search_tool_result", content=[
        SimpleNamespace(url=INE, title="Nota de prensa IPC"),
        SimpleNamespace(url="https://elpais.com/economia/ipc.html", title="Noticia de prensa"),
    ])
    bluesky_call = SimpleNamespace(type="tool_use", id="toolu_1", name="bluesky_search", input={"query": "IPC", "account": ""})
    return [
        response([search, bluesky_call], stop_reason="tool_use", searches=searches),
        response([text_block(dossier)]),
    ]


def writer_reply(**overrides):
    reply = {
        "publish": True, "skip_reason": "", "title": "La inflación baja al 4% en noviembre.",
        "dek": "El INE confirma la moderación.", "location": "Madrid", "tags": ["IPC", " "],
        "body_markdown": BODY + "\n\n# Contexto\n\n[enlace](javascript:alert(1)) <script>x</script>",
        "source_ids": [1, 2, 9],
    }
    reply.update(overrides)
    return reply


def _setup(monkeypatch, items):
    monkeypatch.setattr(pipeline, "fetch_all", lambda feeds, hours: items)


def _bluesky():
    return FakeBluesky([{"account": "@policia.es", "name": "Policía Nacional", "date": "2026-12-15T08:00:00Z",
                         "text": "Seguimos vigilando", "url": BSKY}])


def _run(settings, client, **kwargs):
    return pipeline.run(settings, llm=LLM("claude-opus-5-5", "medium", client=client), bluesky=_bluesky(), **kwargs)


def test_full_cycle_researches_writes_and_builds(settings, monkeypatch):
    _setup(monkeypatch, [make_item(1, "El País"), make_item(2, "El Mundo"), make_item(3, "ABC")])
    client = FakeClient(EDITOR, research_rounds(), writer_reply())
    published = _run(settings, client)

    assert len(published) == 1
    article = load_all(settings.content_dir)[0]
    assert article.title == "La inflación baja al 4% en noviembre"
    assert article.category == "economia"
    # Only URLs the tools returned AND on approved sources survive; source_id 9 doesn't exist.
    assert [(s.name, s.url) for s in article.sources] == [("INE", INE), ("Policía Nacional (Bluesky)", BSKY)]
    assert article.tags == ["IPC"]
    assert "<script>" not in article.body and "javascript:" not in article.body

    state = State(settings.state_path)
    assert state.is_used("id1") and state.is_used("id2") and not state.is_used("id3")

    # The editor sees headlines only, never summaries.
    editor_prompt = client.calls_for("Eres el editor jefe")[0]["messages"][0]["content"]
    assert "Titular de prueba 1" in editor_prompt

    # Research request: approved domains only, caching on, Bluesky tool result sent back.
    first, second = client.calls_for("Eres documentalista")
    tools = {t["name"]: t for t in first["tools"]}
    assert "ine.es" in tools["web_search"]["allowed_domains"]
    assert not any("elpais" in d for d in tools["web_fetch"]["allowed_domains"])
    assert first["cache_control"] == {"type": "ephemeral"}
    # The static prefix (system + tools) has its own breakpoint, shared by every story in a run.
    assert first["tools"][-1]["cache_control"] == {"type": "ephemeral"}
    assert "como máximo 5 búsquedas" in first["messages"][0]["content"]
    tool_result = second["messages"][-1]["content"][0]
    assert tool_result["tool_use_id"] == "toolu_1" and "Seguimos vigilando" in tool_result["content"]
    # Within budget: no wrap-up note.
    assert len(second["messages"][-1]["content"]) == 1

    writer = client.calls_for("Eres redactor")[0]
    assert writer["output_config"]["format"]["type"] == "json_schema"
    assert writer["fallbacks"] == "default"
    writer_prompt = writer["messages"][0]["content"]
    assert "elpais.com" not in writer_prompt
    assert "Dato inventado" not in writer_prompt and "Dato de prensa" not in writer_prompt
    assert "El IPC subió un 4%" in writer_prompt

    assert build_site(settings) == 1
    html = (settings.output_dir / article.url_path.lstrip("/") / "index.html").read_text()
    assert "La inflación baja al 4% en noviembre" in html
    assert INE in html and "<script>" not in html
    assert 'href="/ai-news/static/style.css"' in html

    # An old URL listed in aliases becomes a redirect page to the article.
    article.aliases = ["/2026/01/01/viejo-slug/"]
    from ainews.store import article_path, save_article
    article_path(settings.content_dir, article).unlink()
    save_article(settings.content_dir, article)
    build_site(settings)
    redirect = (settings.output_dir / "2026/01/01/viejo-slug/index.html").read_text()
    assert f"url=/ai-news{article.url_path}" in redirect


def test_unverified_story_is_skipped_but_marked_used(settings, monkeypatch):
    _setup(monkeypatch, [make_item(1), make_item(2, "El Mundo")])
    client = FakeClient(EDITOR, research_rounds("VERIFICADO: no\nMOTIVO: ninguna fuente oficial lo confirma"), writer_reply())
    assert _run(settings, client) == []
    assert not client.calls_for("Eres redactor")
    assert State(settings.state_path).is_used("id1")


def test_research_over_budget_is_asked_to_wrap_up(settings, monkeypatch):
    _setup(monkeypatch, [make_item(1), make_item(2, "El Mundo")])
    client = FakeClient(EDITOR, research_rounds(searches=7), writer_reply())
    assert len(_run(settings, client)) == 1
    second = client.calls_for("Eres documentalista")[1]
    last = second["messages"][-1]["content"]
    assert last[0]["type"] == "tool_result" and last[-1] == {"type": "text", "text": WRAP_UP}


def test_research_can_use_another_model(settings, monkeypatch):
    _setup(monkeypatch, [make_item(1), make_item(2, "El Mundo")])
    settings.pipeline.research_model = "claude-sonnet-5-5"
    settings.pipeline.research_effort = "high"
    client = FakeClient(EDITOR, research_rounds(), writer_reply())
    assert len(_run(settings, client)) == 1
    assert {c["model"] for c in client.calls_for("Eres documentalista")} == {"claude-sonnet-5-5"}
    assert {c["output_config"]["effort"] for c in client.calls_for("Eres documentalista")} == {"high"}
    assert client.calls_for("Eres redactor")[0]["model"] == "claude-opus-5-5"
    assert client.calls_for("Eres el editor jefe")[0]["model"] == "claude-opus-5-5"


def test_article_gets_photo_and_build_outputs_photo_and_card(settings, monkeypatch):
    from .test_photos import finder

    _setup(monkeypatch, [make_item(1), make_item(2, "El Mundo")])
    client = FakeClient(EDITOR, research_rounds(), writer_reply(photo_subject="Elma Saiz"))
    llm = LLM("claude-opus-5-5", "medium", client=client)
    pipeline.run(settings, llm=llm, bluesky=_bluesky(), photos=finder())

    article = load_all(settings.content_dir)[0]
    assert article.image["archive"] and article.image["credit"] == "Pool Moncloa / Wikimedia Commons"
    assert (settings.images_dir / article.image["file"]).exists()
    assert (settings.images_dir / article.image["thumb"]).exists()

    build_site(settings)
    html = (settings.output_dir / article.url_path.lstrip("/") / "index.html").read_text()
    assert f'src="/ai-news/images/{article.image["file"]}"' in html
    assert "Imagen de archivo. Elma Saiz" in html and "CC BY-SA 4.0" in html
    card = f"/cards/{article.date:%Y/%m/%d}/{article.slug}.png"
    assert f'property="og:image" content="https://example.github.io/ai-news{card}"' in html
    assert (settings.output_dir / card.lstrip("/")).exists()
    assert (settings.output_dir / "images" / article.image["thumb"]).exists()
    index = (settings.output_dir / "index.html").read_text()
    assert f'/ai-news/images/{article.image["file"]}' in index  # lead card uses the full-size photo


def test_article_without_photo_gets_a_section_illustration(settings, monkeypatch):
    _setup(monkeypatch, [make_item(1), make_item(2, "El Mundo")])
    settings.pipeline.photos = False
    _run(settings, FakeClient(EDITOR, research_rounds(), writer_reply()))
    article = load_all(settings.content_dir)[0]
    assert article.image is None
    build_site(settings)
    html = (settings.output_dir / article.url_path.lstrip("/") / "index.html").read_text()
    assert 'src="/ai-news/static/illustrations/economia-' in html
    assert "Ilustración de la sección Economía, generada por IA. No representa la noticia." in html
    index = (settings.output_dir / "index.html").read_text()
    assert "/ai-news/static/illustrations/economia-" in index


def test_preview_finds_photo_without_downloading(settings, monkeypatch, capsys):
    from .test_photos import finder

    _setup(monkeypatch, [make_item(1), make_item(2, "El Mundo")])
    client = FakeClient(EDITOR, research_rounds(), writer_reply(photo_subject="Elma Saiz"))
    pipeline.run(settings, llm=LLM("claude-opus-5-5", "medium", client=client), bluesky=_bluesky(),
                 photos=finder(), preview=True)
    assert "Foto: Elma Saiz | Pool Moncloa / Wikimedia Commons" in capsys.readouterr().out
    assert not settings.images_dir.exists()


def test_clean_title():
    menu = "Nuevos canales para autónomos " + "Guía para solicitar cita previa " * 20
    cleaned = clean_title(menu, "https://revista.seg-social.es/-/nuevos-canales")
    assert len(cleaned) <= 141 and cleaned.endswith("…") and cleaned.startswith("Nuevos canales")
    assert clean_title("MINISTERIO DE INCLUSIÓN, SEGURIDAD SOCIAL Y MIGRACIONES SECRETARÍA DE ESTADO DE",
                       "https://participacion.inclusion.gob.es/downloadFile?blob=Texto.pdf") == "Documento PDF"
    assert clean_title("  Nota de\n prensa  ", "https://www.ine.es/x") == "Nota de prensa"
    assert clean_title("", "https://www.ine.es/x") == "Página oficial"


def test_cost_estimate():
    usage = SimpleNamespace(input_tokens=1_000_000, cache_creation_input_tokens=1_000_000,
                            cache_read_input_tokens=1_000_000, output_tokens=1_000_000,
                            server_tool_use=SimpleNamespace(web_search_requests=100, web_fetch_requests=3))
    assert estimate_cost("claude-opus-5-5", usage) == 4 + 5 + 0.2 + 20 + 1
    assert estimate_cost("claude-sonnet-5-5", usage) == 2 + 2.5 + 0.1 + 10 + 1
    assert estimate_cost("some-other-model", usage) is None
    # Haiku: short prompts at the low tier, long ones at the high tier.
    short = SimpleNamespace(input_tokens=50_000, cache_creation_input_tokens=0, cache_read_input_tokens=0,
                            output_tokens=1_000_000, server_tool_use=None)
    assert abs(estimate_cost("claude-haiku-5-5", short) - (0.005 + 0.5)) < 1e-9
    assert abs(estimate_cost("claude-haiku-5-5", usage) - (0.5 + 0.625 + 0.05 + 2.5 + 1)) < 1e-9


def test_draft_naming_a_newspaper_is_rejected(settings, monkeypatch):
    _setup(monkeypatch, [make_item(1), make_item(2, "El Mundo")])
    body = BODY + " Así lo ha publicado El País este martes."
    client = FakeClient(EDITOR, research_rounds(), writer_reply(body_markdown=body))
    assert _run(settings, client) == []
    assert not load_all(settings.content_dir)


def test_preview_saves_nothing(settings, monkeypatch, capsys):
    _setup(monkeypatch, [make_item(1), make_item(2, "El Mundo")])
    client = FakeClient(EDITOR, research_rounds(), writer_reply())
    assert len(_run(settings, client, preview=True)) == 1
    assert not load_all(settings.content_dir)
    assert not settings.state_path.exists()
    assert "La inflación baja al 4% en noviembre" in capsys.readouterr().out


def test_used_items_are_not_offered_again(settings, monkeypatch):
    _setup(monkeypatch, [make_item(1), make_item(2, "El Mundo")])
    s = State(settings.state_path); s.mark_used(["id1"]); s.save()
    client = FakeClient({"stories": []}, [], writer_reply())
    _run(settings, client)
    prompt = client.calls[0]["messages"][0]["content"]
    assert "[id2]" in prompt and "[id1]" not in prompt


def test_outlet_names_exclude_official_sources(settings):
    names = pipeline.outlet_names(settings)
    assert "El País" in names and "Europa Press" in names
    assert "La Moncloa" not in names
    assert mentions_outlet("Según ABC, ...", names) == "ABC"
    assert mentions_outlet("La ABCDE dijo", names) is None


def test_clean_body():
    out = clean_body("# Título\n\n![img](x.png) Ver [aquí](http://a) <b>hola</b>\n\n\n\nFin")
    assert out == "## Título\n\n Ver aquí &lt;b>hola&lt;/b>\n\nFin"


def fetched(url, text=None, pdf=False):
    source = SimpleNamespace(type="base64", data="JVBERi0xLjQ=") if pdf else SimpleNamespace(type="text", data=text)
    return SimpleNamespace(type="web_fetch_tool_result", content=SimpleNamespace(
        type="web_fetch_result", url=url, content=SimpleNamespace(type="document", title="Página", source=source)))


def test_research_keeps_the_text_of_pages_read_and_posts_found(settings):
    log = SourceLog(settings)
    log.collect([fetched(INE, "El IPC subió un 4% en noviembre"), fetched("https://www.ine.es/nota.pdf", pdf=True),
                 fetched("https://elpais.com/economia/ipc.html", "Texto de un periódico")])
    _run_bluesky(_bluesky(), log, SimpleNamespace(id="t1", input={"query": "IPC", "account": ""}))
    texts = log.texts_of(list(log.by_url.values()))
    assert texts == {INE: "\nEl IPC subió un 4% en noviembre", BSKY: "\nSeguimos vigilando"}


class ScriptedLLM:
    """Writer replies in order; records the prompts."""

    def __init__(self, *replies):
        self.replies, self.prompts = list(replies), []

    def json_call(self, system, prompt, schema):
        self.prompts.append(prompt)
        return self.replies.pop(0)


def _dossier():
    sources = [Source("INE", "Nota de prensa IPC", INE), Source("Policía Nacional (Bluesky)", "Publicación", BSKY)]
    return Dossier(text=DOSSIER, sources=sources,
                   texts={INE: "El IPC subió un 4% interanual en noviembre.", BSKY: "Seguimos vigilando las calles de Madrid"})


def test_writer_rewrites_quotations_that_are_not_in_the_sources():
    story = SimpleNamespace(angle="IPC", category="economia")
    made_up = writer_reply(body_markdown=BODY + "\n\nLa Policía afirmó: «Seguimos vigilando las calles de Barcelona».",
                           source_ids=[1])
    literal = writer_reply(body_markdown=BODY + "\n\nLa Policía afirmó: «Seguimos vigilando las calles de Madrid».",
                           source_ids=[1])
    llm = ScriptedLLM(made_up, literal)
    draft = write_article(llm, story, _dossier(), datetime(2026, 12, 15, 10, 0), [])
    assert draft and "de Madrid»" in draft.body
    assert "«Seguimos vigilando las calles de Barcelona»" in llm.prompts[1] and "Revisión automática" in llm.prompts[1]
    assert [s.url for s in draft.sources] == [INE, BSKY]  # the quotation's source is listed

    # Still made up after the rewrite: the story is dropped.
    assert write_article(ScriptedLLM(made_up, made_up), story, _dossier(), datetime(2026, 12, 15, 10, 0), []) is None


def test_full_cycle_drops_a_made_up_quotation(settings, monkeypatch):
    _setup(monkeypatch, [make_item(1), make_item(2, "El Mundo")])
    reply = writer_reply(body_markdown=BODY + "\n\nLa Policía afirmó: «Seguimos vigilando cada día y cada noche».")
    client = FakeClient(EDITOR, research_rounds(), reply)
    assert _run(settings, client) == []
    writes = client.calls_for("Eres redactor")
    assert len(writes) == 2 and "Revisión automática" in writes[1]["messages"][0]["content"]
