from datetime import datetime, timezone

import pytest

from ainews import cli, corrections
from ainews.store import Article, Source, load_all, save_article

from .conftest import BODY

WHEN = datetime(2026, 12, 16, 8, 0, tzinfo=timezone.utc)


def story(settings):
    article = Article(title="El paro baja en noviembre", dek="Entradilla.", body=BODY + "\n\n## Contexto\n\nMás texto.",
                      category="economia", date=datetime(2026, 12, 15, 9, 30, tzinfo=timezone.utc),
                      slug="paro-baja-noviembre", model="claude-opus-5-5",
                      sources=[Source("SEPE", "Datos", "https://www.sepe.es/x")])
    return save_article(settings.content_dir, article), article


def test_correction_by_address_keeps_the_body(settings):
    path, article = story(settings)
    before = path.read_text()
    found, updated = corrections.add(settings, f"https://example.github.io/ai-news{article.url_path}#x",
                                     "La cifra: 20.000 personas, no 2.000.", when=WHEN)
    assert found == path
    assert updated.corrections[0].text == "La cifra: 20.000 personas, no 2.000."
    assert updated.corrections[0].kind == "correccion" and updated.corrections[0].date == WHEN
    after = path.read_text()
    assert after.split("\n---\n", 1)[1] == before.split("\n---\n", 1)[1]  # body untouched
    # A second note is added after the first, by file this time.
    corrections.add(settings, str(path), "Texto remitido.", author="Sindicato Ejemplo", rectification=True)
    [loaded] = load_all(settings.content_dir)
    assert [c.kind for c in loaded.corrections] == ["correccion", "rectificacion"]
    assert loaded.corrections[1].author == "Sindicato Ejemplo"


def test_refusals_write_nothing(settings):
    path, article = story(settings)
    before = path.read_text()
    with pytest.raises(ValueError):
        corrections.add(settings, article.url_path, "   ")
    with pytest.raises(ValueError):
        corrections.add(settings, article.url_path, "Texto.", rectification=True)  # who sent it?
    with pytest.raises(LookupError):
        corrections.add(settings, "/2026/12/15/otra-noticia/", "Texto.")
    with pytest.raises(LookupError):
        corrections.add(settings, "la noticia del paro", "Texto.")
    assert path.read_text() == before


def test_command(settings, monkeypatch, capsys):
    path, article = story(settings)
    monkeypatch.setattr(cli, "load_settings", lambda: settings)
    assert cli.main(["correct", article.url_path, "Texto remitido.", "--rectification", "Nombre Apellido"]) == 0
    assert "Rectification added" in capsys.readouterr().out
    [loaded] = load_all(settings.content_dir)
    assert loaded.corrections[0].kind == "rectificacion" and loaded.corrections[0].author == "Nombre Apellido"
