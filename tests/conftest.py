import json
import shutil
import subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

import pytest

from ainews.config import load_settings
from ainews.feeds import Item

ROOT = Path(__file__).resolve().parent.parent


def text_block(text):
    return SimpleNamespace(type="text", text=text)


def response(content, stop_reason="end_turn", model="claude-opus-5-5", searches=0, fetches=0):
    server = SimpleNamespace(web_search_requests=searches, web_fetch_requests=fetches) if searches or fetches else None
    return SimpleNamespace(
        model=model,
        stop_reason=stop_reason,
        container=None,
        usage=SimpleNamespace(input_tokens=100, output_tokens=50, cache_creation_input_tokens=0,
                              cache_read_input_tokens=0, server_tool_use=server),
        content=content,
    )


class FakeStream:
    def __init__(self, message):
        self.message = message
        self.request_id = "req_test"

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def get_final_message(self):
        return self.message


class FakeClient:
    """Stands in for anthropic.Anthropic(). Routes each call by its system prompt:
    editor and writer get canned JSON; research gets the scripted list of responses in order."""

    def __init__(self, editor_reply, research_responses, writer_reply):
        self.calls = []
        self.editor_reply = editor_reply
        self.research_responses = list(research_responses)
        self.writer_reply = writer_reply
        # Only the streaming helper: LLM must stream (non-streaming calls with a large max_tokens fail).
        self.beta = SimpleNamespace(messages=SimpleNamespace(stream=lambda **kw: FakeStream(self._create(**kw))))

    def _create(self, **kwargs):
        # Copy messages: the caller keeps appending to the same list.
        self.calls.append({**kwargs, "messages": list(kwargs["messages"])})
        system = kwargs["system"]
        if "editor jefe" in system:
            return response([text_block(json.dumps(self.editor_reply))])
        if system.startswith("Eres documentalista"):
            return self.research_responses.pop(0)
        return response([text_block(json.dumps(self.writer_reply))])

    def calls_for(self, word):
        return [c for c in self.calls if word in c["system"]]


class FakeBluesky:
    def __init__(self, posts):
        self.posts = posts
        self.queries = []

    def search(self, query, account=""):
        self.queries.append((query, account))
        return self.posts


@pytest.fixture(autouse=True)
def no_github(monkeypatch):
    """Tests never ask GitHub for open pull requests."""
    from ainews import desk
    monkeypatch.setattr(desk, "pending_reviews", lambda settings: 0)


@pytest.fixture
def site_root(tmp_path):
    for name in ("config", "templates", "static"):
        shutil.copytree(ROOT / name, tmp_path / name)
    return tmp_path


@pytest.fixture
def settings(site_root, monkeypatch):
    monkeypatch.setenv("AINEWS_BASE_URL", "https://example.github.io/ai-news")
    s = load_settings(site_root)
    s.launched = True  # whatever the repository's config says, tests see a launched site unless they say so
    return s


def make_item(n: int, source: str = "El País", title: str | None = None) -> Item:
    return Item(
        id=f"id{n}",
        source=source,
        category_hint="espana",
        title=title or f"Titular de prueba {n}",
        link=f"https://example.es/noticia-{n}.html",
        published=datetime.now(timezone.utc) - timedelta(minutes=n),
    )


BODY = " ".join(["El Consejo de Ministros aprobó este martes la medida, según La Moncloa."] * 25)


def git(root, *args):
    return subprocess.run(["git", *args], cwd=root, check=True, capture_output=True, text=True).stdout


@pytest.fixture
def repo(settings, tmp_path_factory):
    """The site as a git repository on master, with a bare `origin` to push to."""
    from ainews.state import State
    root = settings.root
    remote = tmp_path_factory.mktemp("remote") / "origin.git"
    git(root, "init", "-q", "--bare", "-b", "master", str(remote))
    git(root, "init", "-q", "-b", "master")
    git(root, "config", "user.name", "Test")
    git(root, "config", "user.email", "test@example.com")
    (root / ".gitignore").write_text(".desk/\n__pycache__/\n")
    State(settings.state_path).save()
    settings.content_dir.mkdir(parents=True, exist_ok=True)
    (settings.content_dir / ".gitkeep").write_text("")
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", "init")
    git(root, "remote", "add", "origin", str(remote))
    git(root, "push", "-q", "-u", "origin", "master")
    return root
