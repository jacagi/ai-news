from datetime import datetime, timezone

from ainews.state import State
from ainews.store import Article, Source, load_all, make_slug, save_article


def _article(title="Título de prueba"):
    return Article(
        title=title, dek="Entradilla", body="Cuerpo **del** artículo.", category="espana",
        date=datetime(2026, 12, 15, 9, 30, tzinfo=timezone.utc), slug=make_slug(title),
        tags=["Madrid"], sources=[Source(name="El País", title="Original", url="https://elpais.com/x")],
    )


def test_round_trip_and_slug_collision(tmp_path):
    first = save_article(tmp_path, _article())
    second = save_article(tmp_path, _article())
    assert first.name == "15-titulo-prueba.md"
    assert second.name == "15-titulo-prueba-2.md"
    loaded = load_all(tmp_path)
    assert len(loaded) == 2
    a = loaded[0]
    assert a.title == "Título de prueba" and a.sources[0].name == "El País"
    assert a.url_path.startswith("/2026/12/15/titulo-prueba")


def test_slug_keeps_whole_headline_without_function_words():
    title = "La inflación se modera al 4% en noviembre por los carburantes y fija en 3,5% la subida de pensiones"
    assert make_slug(title) == "inflacion-modera-4-noviembre-carburantes-fija-3-5-subida-pensiones"


def test_slug_long_headline_stops_at_word_boundary():
    title = ("El Gobierno y la oposición pactan una reforma de la ley de vivienda que limita "
             "los alquileres de temporada en las zonas tensionadas de Madrid y Barcelona")
    slug = make_slug(title)
    assert len(slug) <= 80
    assert slug.endswith("-zonas")
    assert all(w not in slug.split("-") for w in ("de", "la", "y", "en"))


def test_slug_edge_cases():
    assert make_slug("De") == "de"  # only stopwords: keep them rather than return nothing
    assert make_slug("¡!") == "noticia"
    assert len(make_slug("a" * 200)) == 80


def test_aliases_round_trip(tmp_path):
    article = _article()
    article.aliases = ["/2026/12/15/viejo-slug/"]
    save_article(tmp_path, article)
    assert load_all(tmp_path)[0].aliases == ["/2026/12/15/viejo-slug/"]


def test_state_prune(tmp_path):
    state = State(tmp_path / "state.json")
    state.mark_used(["old"], when=datetime(2026, 1, 1, tzinfo=timezone.utc))
    state.mark_used(["new"])
    state.prune(retention_days=14)
    state.save()
    reloaded = State(tmp_path / "state.json")
    assert reloaded.is_used("new") and not reloaded.is_used("old")
