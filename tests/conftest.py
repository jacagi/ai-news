import json
import shutil
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest

from ainews.config import load_settings
from ainews.feeds import Item

ROOT = Path(__file__).resolve().parent.parent


class FakeClient:
    """Stands in for anthropic.Anthropic(): answers editor and writer calls with canned JSON."""

    def __init__(self, editor_reply, writer_reply):
        self.calls = []
        self._replies = {"editor": editor_reply, "writer": writer_reply}
        self.beta = SimpleNamespace(messages=SimpleNamespace(create=self._create))

    def _create(self, **kwargs):
        self.calls.append(kwargs)
        role = "editor" if "editor jefe" in kwargs["system"] else "writer"
        return SimpleNamespace(
            model=kwargs["model"],
            stop_reason="end_turn",
            usage=SimpleNamespace(input_tokens=100, output_tokens=50),
            content=[SimpleNamespace(type="text", text=json.dumps(self._replies[role]))],
        )


@pytest.fixture
def site_root(tmp_path):
    for name in ("config", "templates", "static"):
        shutil.copytree(ROOT / name, tmp_path / name)
    return tmp_path


@pytest.fixture
def settings(site_root, monkeypatch):
    monkeypatch.setenv("AINEWS_BASE_URL", "https://example.github.io/ai-news")
    return load_settings(site_root)


def make_item(n: int, source: str = "El País", title: str | None = None) -> Item:
    return Item(
        id=f"id{n}",
        source=source,
        category_hint="espana",
        title=title or f"Titular de prueba {n}",
        summary="Resumen de la noticia.",
        link=f"https://example.es/noticia-{n}.html",
        published=datetime.now(timezone.utc) - timedelta(minutes=n),
    )


BODY = " ".join(["El Consejo de Ministros aprobó este martes la medida."] * 30)
