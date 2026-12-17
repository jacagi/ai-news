import io
import json
import os
import subprocess
from datetime import datetime, timedelta, timezone

import httpx
import pytest
from PIL import Image

from ainews import desk, gate
from ainews.gate import GitHub, Repo, review, run_gate
from ainews.state import State
from ainews.store import Article, Correction, Source, load_all, save_article

from .conftest import BODY, git

INE = "https://www.ine.es/prensa/ipc_prensa.htm"
ID1, ID2 = "0123456789ab", "abcdef012345"


class FakeGitHub:
    def __init__(self, open=True):
        self.calls = []
        self.open = open

    def is_open(self, pr):
        return self.open

    def remove_label(self, pr):
        self.calls.append(("unlabel",))

    def comment(self, pr, body):
        self.calls.append(("comment", body))

    def close(self, pr):
        self.calls.append(("close",))

    def delete_branch(self, ref):
        self.calls.append(("delete", ref))

    def ensure_label(self):
        self.calls.append(("label",))

    def publish_site(self):
        self.calls.append(("publish",))

    def did(self, name):
        return [c for c in self.calls if c[0] == name]


def article(title="La inflación baja al 4% en noviembre", body=BODY, sources=None, image=None, **kw):
    return Article(title=title, dek="El INE confirma la moderación.", body=body, category="economia",
                   date=kw.pop("date", datetime.now(timezone.utc)), slug=kw.pop("slug", None) or desk.make_slug(title),
                   tags=["IPC"], location="Madrid", model="claude-opus-5-5",
                   sources=sources or [Source(name="INE", title="Nota de prensa", url=INE)], image=image, **kw)


def webp(width=1200, height=750):
    out = io.BytesIO()
    Image.new("RGB", (width, height), (200, 30, 30)).save(out, "WEBP")
    return out.getvalue()


def photo(settings, name="a1b2c3d4e5f6"):
    folder = settings.images_dir / datetime.now(timezone.utc).strftime("%Y/%m")
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{name}.webp").write_bytes(webp())
    (folder / f"{name}-600.webp").write_bytes(webp(600, 375))
    prefix = datetime.now(timezone.utc).strftime("%Y/%m")
    return {"image_url": "https://www.lamoncloa.gob.es/x.jpg", "page_url": "https://www.lamoncloa.gob.es/p.aspx",
            "caption": "Elma Saiz", "credit": "Pool Moncloa / Borja Puig", "license": "Libre acceso",
            "license_url": "", "archive": False, "file": f"{prefix}/{name}.webp", "thumb": f"{prefix}/{name}-600.webp",
            "width": 1200, "height": 750}


def branch(root, name="claude/desk-1", setup=None):
    """Commit `setup`'s changes on a new desk branch, then go back to master."""
    git(root, "switch", "-q", "-c", name)
    setup()
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", "Desk: test")
    git(root, "switch", "-q", "master")
    return name


def check(settings, head):
    repo = Repo(settings.root)
    return review(settings, repo, repo.merge_base("HEAD", head), head, check_links=False)


def publish_one(settings, **kw):
    def setup():
        a = article(**kw)
        save_article(settings.content_dir, a)
        desk.skip(settings, [ID1, ID2])
    return setup


def on_origin(root, path):
    git(root, "fetch", "-q", "origin")
    return subprocess.run(["git", "cat-file", "-e", f"origin/master:{path}"], cwd=root).returncode == 0


def test_valid_pull_request_is_published(settings, repo):
    def setup():
        publish_one(settings, image=photo(settings))()
    head = branch(repo, setup=setup)
    result = check(settings, head)
    assert result.problems == []
    assert len(result.articles) == 1 and len(result.images) == 2 and set(result.new_headlines) == {ID1, ID2}

    github = FakeGitHub()
    assert run_gate(settings, head, 7, head, True, github, check_links=False) == 0
    path = next(iter(result.articles))
    assert on_origin(repo, path) and on_origin(repo, result.images[0])
    assert State(settings.state_path).is_used(ID1)
    assert github.did("publish") and github.did("close") and github.did("delete") == [("delete", head)]
    assert "publicada** (publicación automática)" in github.did("comment")[0][1]
    assert load_all(settings.content_dir)[0].reviewed is False  # published automatically: no review


def test_label_approval_marks_the_article_reviewed(settings, repo):
    head = branch(repo, setup=publish_one(settings))
    path = next(iter(check(settings, head).articles))
    github = FakeGitHub()
    assert run_gate(settings, head, 7, head, True, github, check_links=False, reviewed=True) == 0
    [published] = load_all(settings.content_dir)
    assert published.reviewed is True and on_origin(repo, path)
    assert "aprobada por una persona" in github.did("comment")[0][1]
    # Only the front matter gained a line; the rest is the file that was checked.
    submitted = subprocess.run(["git", "show", f"{head}:{path}"], cwd=repo, capture_output=True, text=True).stdout
    assert (settings.root / path).read_text() == submitted.replace("---\n", "---\nreviewed: true\n", 1)


def test_review_mode_records_headlines_and_waits(settings, repo):
    head = branch(repo, setup=publish_one(settings))
    github = FakeGitHub()
    assert run_gate(settings, head, 7, head, False, github, check_links=False) == 0
    assert not load_all(settings.content_dir)              # not published
    assert State(settings.state_path).is_used(ID1)        # but the headlines are used
    assert github.did("label") and not github.did("close") and not github.did("publish")
    assert github.did("unlabel")  # an approval given before these commits doesn't count
    assert "publicar" in github.did("comment")[0][1]
    # Adding the label runs the gate again with --publish.
    assert run_gate(settings, head, 7, head, True, FakeGitHub(), check_links=False) == 0
    assert len(load_all(settings.content_dir)) == 1


def test_skipped_stories_only_record_headlines(settings, repo):
    head = branch(repo, setup=lambda: desk.skip(settings, [ID1]))
    github = FakeGitHub()
    assert run_gate(settings, head, 7, head, False, github, check_links=False) == 0
    assert on_origin(repo, "data/state.json") and State(settings.state_path).is_used(ID1)
    assert github.did("close") and github.did("delete") and not github.did("publish")


def test_rejected_pull_request_changes_nothing(settings, repo):
    def setup():
        publish_one(settings)()
        (settings.root / "config" / "site.yaml").write_text("title: Hacked\n")
    head = branch(repo, setup=setup)
    github = FakeGitHub()
    before = git(repo, "rev-parse", "HEAD")
    assert run_gate(settings, head, 7, head, True, github, check_links=False) == 1
    assert git(repo, "rev-parse", "HEAD") == before and not load_all(settings.content_dir)
    assert "config/site.yaml" in github.did("comment")[0][1] and github.did("close")
    assert not github.did("publish")


def setup_existing(settings, repo):
    save_article(settings.content_dir, article(title="Una noticia anterior sobre el paro registrado"))
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "existing")


@pytest.mark.parametrize("change, problem", [
    ("code", "config/feeds.yaml: a desk pull request may only add"),
    ("edit_existing", "may only add articles"),
    ("newspaper_source", "is not from an approved source"),
    ("outlet_in_body", "names a news outlet (El País)"),
    ("html_body", "links, images, HTML"),
    ("old_date", "not from the last day and a half"),
    ("symlink", "not a plain file"),
    ("unused_image", "not used by any article"),
    ("fake_image", "not a valid image"),
    ("drops_headline", "removes the recent headline"),
    ("bad_headline_id", "is not a headline id"),
    ("repeat", "repeats a published article"),
    ("wrong_types", "tags must be a list of text"),
    ("photo_elsewhere", "not La Moncloa or Wikimedia Commons"),
    ("photo_page_script", "is not on La Moncloa or Wikimedia Commons"),
    ("photo_licence_script", "licence link is not a web address"),
    ("photo_file_outside", "is not a stored photo's name"),
    ("self_reviewed", "a new article can't set `reviewed`"),
    ("with_corrections", "a new article can't set `corrections`"),
])
def test_problems_are_caught(settings, repo, change, problem):
    setup_existing(settings, repo)
    state = State(settings.state_path)
    state.mark_used(["fedcba987654"])
    state.save()
    git(repo, "commit", "-q", "-am", "state")
    articles = settings.content_dir

    def setup():
        if change == "code":
            (settings.root / "config" / "feeds.yaml").write_text("feeds: []\n")
        elif change == "edit_existing":
            path = next(articles.rglob("*.md"))
            path.write_text(path.read_text().replace("paro", "empleo"))
        elif change == "newspaper_source":
            save_article(articles, article(sources=[Source("El País", "x", "https://elpais.com/x.html")]))
        elif change == "outlet_in_body":
            save_article(articles, article(body=BODY + " Lo publicó El País."))
        elif change == "html_body":
            save_article(articles, article(body=BODY + "\n\n<script>alert(1)</script>"))
        elif change == "old_date":
            save_article(articles, article(date=datetime.now(timezone.utc) - timedelta(days=3)))
        elif change == "symlink":
            folder = articles / datetime.now(timezone.utc).strftime("%Y/%m")
            folder.mkdir(parents=True, exist_ok=True)
            os.symlink("../../../config/site.yaml", folder / datetime.now(timezone.utc).strftime("%d-enlace.md"))
        elif change == "unused_image":
            photo(settings)
            save_article(articles, article())
        elif change == "fake_image":
            info = photo(settings)
            (settings.images_dir / info["file"]).write_bytes(b"not an image")
            save_article(articles, article(image=info))
        elif change == "drops_headline":
            state = State(settings.state_path)
            state.used.pop("fedcba987654")
            state.save()
        elif change == "bad_headline_id":
            state = State(settings.state_path)
            state.mark_used(["../../x"])
            state.save()
        elif change == "repeat":
            save_article(articles, article(title="Una noticia anterior sobre el paro registrado hoy"))
        elif change == "wrong_types":
            a = article()
            a.tags = "IPC"
            save_article(articles, a)
        elif change == "photo_elsewhere":
            info = photo(settings)
            info["image_url"] = "https://static.elpais.com/foto.jpg"
            save_article(articles, article(image=info))
        elif change == "photo_page_script":
            info = photo(settings)
            info["page_url"] = "javascript://www.lamoncloa.gob.es/%0aalert(1)"
            save_article(articles, article(image=info))
        elif change == "photo_licence_script":
            info = photo(settings)
            info["license_url"] = "javascript:alert(1)"
            save_article(articles, article(image=info))
        elif change == "photo_file_outside":
            info = photo(settings)
            info["thumb"] = "../../config/site.yaml"
            save_article(articles, article(image=info))
        elif change == "self_reviewed":
            save_article(articles, article(reviewed=True))
        elif change == "with_corrections":
            save_article(articles, article(corrections=[Correction(datetime.now(timezone.utc), "Nota.")]))
    head = branch(repo, setup=setup)
    problems = check(settings, head).problems
    assert any(problem in p for p in problems), problems


def test_daily_limit(settings, repo):
    for n in range(settings.pipeline.desk_daily_limit):
        save_article(settings.content_dir, article(title=f"Noticia {n} de hoy sobre asuntos distintos {n}"))
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "today")
    head = branch(repo, setup=publish_one(settings))
    assert any("daily limit" in p for p in check(settings, head).problems)


def test_master_moving_meanwhile_is_handled(settings, repo):
    head = branch(repo, setup=publish_one(settings))
    # Someone else updates master on origin after the gate checked out.
    other = repo.parent / "other"
    git(repo.parent, "clone", "-q", git(repo, "remote", "get-url", "origin").strip(), str(other))
    git(other, "config", "user.name", "Other")
    git(other, "config", "user.email", "other@example.com")
    (other / "data" / "social.json").write_text("{}\n")
    git(other, "add", "-A")
    git(other, "commit", "-q", "-m", "social")
    git(other, "push", "-q", "origin", "master")
    assert run_gate(settings, head, 7, head, True, FakeGitHub(), check_links=False) == 0
    assert on_origin(repo, "data/social.json") and on_origin(repo, next(iter(check(settings, head).articles)))


def test_github_calls():
    seen = []

    def handler(request):
        seen.append((request.method, request.url.path, json.loads(request.content or b"null")))
        if request.method == "GET":
            return httpx.Response(200, json={"state": "closed" if request.url.path.endswith("/4") else "open"})
        if request.method == "DELETE" and "/labels/" in request.url.path:
            return httpx.Response(404, json={"message": "Label does not exist"})
        return httpx.Response(201 if request.method == "POST" else 200, json={})

    gh = GitHub("o/r", "t", client=httpx.Client(transport=httpx.MockTransport(handler)))
    assert gh.is_open(3) and not gh.is_open(4)
    gh.comment(3, "hola")
    gh.close(3)
    gh.remove_label(3)
    gh.delete_branch("claude/desk-1")
    gh.publish_site()
    assert seen[2:] == [
        ("POST", "/repos/o/r/issues/3/comments", {"body": "hola"}),
        ("PATCH", "/repos/o/r/pulls/3", {"state": "closed"}),
        ("DELETE", "/repos/o/r/issues/3/labels/publicar", None),
        ("DELETE", "/repos/o/r/git/refs/heads/claude/desk-1", None),
        ("POST", "/repos/o/r/actions/workflows/newsroom.yml/dispatches",
         {"ref": "master", "inputs": {"publish_only": "true"}}),
    ]


def test_closed_pull_request_is_left_alone(settings, repo):
    head = branch(repo, setup=publish_one(settings))
    github = FakeGitHub(open=False)
    assert run_gate(settings, head, 7, head, True, github, check_links=False) == 0
    assert github.calls == [] and not load_all(settings.content_dir)


def event(action, labels=(), label=None, sha="abc123"):
    return {"action": action, "label": {"name": label} if label else None,
            "pull_request": {"head": {"sha": sha}, "labels": [{"name": n} for n in labels]}}


def test_label_approves_only_the_commit_it_was_added_to():
    # The person adds the label: publish exactly the commit they saw.
    assert gate.from_event(event("labeled", ["publicar"], "publicar"), "refs/x", True) == ("abc123", True)
    # New commits after the label: the old approval doesn't cover them.
    assert gate.from_event(event("synchronize", ["publicar"]), "refs/x", True) == ("abc123", False)
    # Automatic publishing (no label) is left as it is; so is a run that wasn't allowed to publish.
    assert gate.from_event(event("opened"), "refs/x", True) == ("abc123", True)
    assert gate.from_event(event("opened"), "refs/x", False) == ("abc123", False)
    assert gate.from_event({}, "refs/x", False) == ("refs/x", False)


def test_only_a_person_adding_the_label_counts_as_review():
    assert gate.approved_now(event("labeled", ["publicar"], "publicar"))
    assert not gate.approved_now(event("labeled", ["otra"], "otra"))
    assert not gate.approved_now(event("opened", ["publicar"]))       # automatic publishing
    assert not gate.approved_now(event("synchronize", ["publicar"]))
    assert not gate.approved_now({})


def test_main_passes_on_the_review(settings, monkeypatch, tmp_path):
    seen = {}
    monkeypatch.setenv("HEAD_REF", "claude/desk-1")
    monkeypatch.setattr(gate.GitHub, "from_env", classmethod(lambda cls: None))
    monkeypatch.setattr(gate, "run_gate", lambda *a, **kw: seen.update(publish=a[4], reviewed=kw["reviewed"]) or 0)
    for action, label, publish, expected in [("labeled", "publicar", True, (True, True)),
                                             ("opened", None, True, (True, False)),
                                             ("labeled", "publicar", False, (False, False))]:
        path = tmp_path / f"{action}-{publish}.json"
        path.write_text(json.dumps(event(action, ["publicar"] if label else [], label)))
        monkeypatch.setenv("GITHUB_EVENT_PATH", str(path))
        assert gate.main(settings, "refs/x", 7, publish) == 0
        assert (seen["publish"], seen["reviewed"]) == expected, (action, publish)


def test_main_refuses_other_branches(settings, monkeypatch):
    monkeypatch.setenv("HEAD_REF", "master")
    with pytest.raises(SystemExit):
        gate.main(settings, "x", 1, True)


def test_submit_pushes_branch_and_opens_pull_request(settings, repo):
    settings.pipeline.photos = False
    draft = settings.root / ".desk" / "draft.json"
    draft.parent.mkdir()
    draft.write_text(json.dumps({
        "item_ids": [ID1], "category": "economia", "title": "La inflación baja al 4% en noviembre",
        "dek": "El INE confirma la moderación.", "body_markdown": BODY, "tags": ["IPC"],
        "sources": [{"url": INE, "title": "Nota de prensa"}], "model": "claude-opus-5-5"}))
    desk.publish(settings, draft, check_links=False)
    calls = []

    def run(args, **kw):
        if args[0] == "gh":
            calls.append(args)
            return subprocess.CompletedProcess(args, 0, "https://github.com/o/r/pull/9\n", "")
        return subprocess.run(args, **kw)

    with pytest.raises(desk.SubmitError):
        desk.submit(settings, "master", run=run)
    assert desk.submit(settings, "claude/desk-9", run=run) == "https://github.com/o/r/pull/9"
    assert "claude/desk-9" in git(repo, "ls-remote", "--heads", "origin")
    title = next(a for a in calls[0] if a.startswith("title="))
    assert title == "title=Desk: La inflación baja al 4% en noviembre" and "base=master" in calls[0]
    # The gate accepts what submit pushed.
    git(repo, "switch", "-q", "master")
    git(repo, "fetch", "-q", "origin")
    assert check(settings, "origin/claude/desk-9").problems == []


def test_submit_refuses_other_changes(settings, repo):
    (settings.root / "config" / "site.yaml").write_text("title: Otro\n")
    with pytest.raises(desk.SubmitError, match="config/site.yaml"):
        desk.submit(settings, "claude/desk-2", run=subprocess.run)


def test_quotations_are_checked_against_the_sources(settings, repo):
    head = branch(repo, setup=publish_one(settings, body=BODY + "\n\nEl INE afirmó: «la inflación bajará al 2% en enero»."))
    page = "<p>Nota de prensa: la inflación baja al 4% en noviembre.</p>"
    client = httpx.Client(transport=httpx.MockTransport(
        lambda request: httpx.Response(200, headers={"content-type": "text/html"}, text=page)))
    repo_ = Repo(settings.root)
    problems = review(settings, repo_, repo_.merge_base("HEAD", head), head, client=client, check_links=True).problems
    assert any("«la inflación bajará al 2% en enero» is not word for word" in p for p in problems), problems
