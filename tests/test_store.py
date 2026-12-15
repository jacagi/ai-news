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
    assert first.name == "15-titulo-de-prueba.md"
    assert second.name == "15-titulo-de-prueba-2.md"
    loaded = load_all(tmp_path)
    assert len(loaded) == 2
    a = loaded[0]
    assert a.title == "Título de prueba" and a.sources[0].name == "El País"
    assert a.url_path.startswith("/2026/12/15/titulo-de-prueba")


def test_state_prune(tmp_path):
    state = State(tmp_path / "state.json")
    state.mark_used(["old"], when=datetime(2026, 1, 1, tzinfo=timezone.utc))
    state.mark_used(["new"])
    state.prune(retention_days=14)
    state.save()
    reloaded = State(tmp_path / "state.json")
    assert reloaded.is_used("new") and not reloaded.is_used("old")
