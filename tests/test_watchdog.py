from datetime import datetime, timedelta, timezone

import httpx

from ainews import watchdog
from ainews.github import GitHubAPI
from ainews.social import SocialState
from ainews.store import Article, save_article

NOW = datetime(2026, 12, 16, 12, 0, tzinfo=timezone.utc)


def iso(when):
    return when.isoformat().replace("+00:00", "Z")


class FakeGitHub:
    def __init__(self, run=None, pulls=(), issues=()):
        self.run, self.pulls, self.issues, self.calls = run, list(pulls), list(issues), []

    def latest_run(self, workflow, branch="master"):
        return self.run

    def open_pulls(self):
        return self.pulls

    def open_issues(self, label):
        return self.issues

    def __getattr__(self, name):  # create_label, create_issue, update_issue, close_issue, comment
        return lambda *args: self.calls.append((name, *args))


def pull(number, title, hours_ago):
    return {"number": number, "title": title, "created_at": iso(NOW - timedelta(hours=hours_ago)),
            "html_url": f"https://github.com/o/r/pull/{number}"}


def run(conclusion, run_id=7):
    return {"id": run_id, "conclusion": conclusion, "created_at": iso(NOW - timedelta(hours=1)),
            "html_url": f"https://github.com/o/r/actions/runs/{run_id}"}


def keys(found):
    return [p.key for p in found]


def test_all_well(settings):
    assert watchdog.problems(settings, FakeGitHub(run("success")), NOW) == []
    assert watchdog.problems(settings, FakeGitHub(run("cancelled")), NOW) == []  # quiet hours are off by default


def test_failed_run_waiting_pull_requests_quiet_site_and_social_errors(settings):
    settings.alerts.max_quiet_hours = 6
    save_article(settings.content_dir, Article(title="Una noticia", dek="d", body="b", category="economia",
                                               date=NOW - timedelta(hours=7), slug="una-noticia"))
    state = SocialState(settings.social_state_path)
    state.fail("x", "HTTP 401: Unauthorized", NOW - timedelta(hours=2))
    state.save()
    github = FakeGitHub(run("failure"), [
        pull(3, "Desk: La inflación baja", 13),         # waiting too long
        pull(4, "Desk: Otra noticia", 2),               # not yet
        pull(5, "Desk: titulares descartados", 20),    # nothing to approve
        pull(6, "Arreglar el diseño", 50),             # not a desk pull request
    ])
    found = watchdog.problems(settings, github, NOW)
    assert keys(found) == ["run-7", "pr-3", "quiet", "social-x"]
    assert "13 h" in found[1].text and "(la última, 16/12 06:00)" in found[2].text
    assert "X: la publicación falla desde 16/12 11:00 (HTTP 401: Unauthorized)" in found[3].text


def test_issue_is_opened_updated_once_per_new_problem_and_closed(settings):
    first = [watchdog.Problem("run-7", "Newsroom ha fallado")]
    github = FakeGitHub()
    assert watchdog.report(github, first, "owner") == "opened"
    (_, label, *_), (_, title, body, labels) = github.calls
    assert label == "alerta" and title == "Alertas de NoticIAs" and labels == ["alerta"]
    assert body.startswith("@owner, ") and "- Newsroom ha fallado" in body and "<!-- watchdog: run-7 -->" in body

    issue = {"number": 9, "body": body}
    same = FakeGitHub(issues=[issue])
    assert watchdog.report(same, first, "owner") == "unchanged" and same.calls == []

    more = FakeGitHub(issues=[issue])
    assert watchdog.report(more, first + [watchdog.Problem("quiet", "Sin noticias")], "owner") == "updated"
    (comment, number, text), (update, _, new_body) = more.calls
    assert (comment, number) == ("comment", 9) and "Sin noticias" in text and "Newsroom" not in text
    assert update == "update_issue" and "<!-- watchdog: quiet,run-7 -->" in new_body

    fixed = FakeGitHub(issues=[issue])
    assert watchdog.report(fixed, [], "owner") == "closed"
    assert [c[0] for c in fixed.calls] == ["comment", "close_issue"]
    assert watchdog.report(FakeGitHub(), [], "owner") == "all well"


def test_github_reads():
    seen = []

    def handler(request):
        seen.append((request.method, request.url.path, dict(request.url.params)))
        if request.url.path.endswith("/issues"):
            return httpx.Response(200, json=[{"number": 1}, {"number": 2, "pull_request": {}}])
        if request.url.path.endswith("/runs"):
            return httpx.Response(200, json={"workflow_runs": [{"id": 5}]})
        return httpx.Response(200, json=[])

    github = GitHubAPI("o/r", "t", client=httpx.Client(transport=httpx.MockTransport(handler)))
    assert github.open_issues("alerta") == [{"number": 1}]  # pull requests left out
    assert github.latest_run("newsroom.yml") == {"id": 5}
    assert github.open_pulls() == []
    assert seen[1] == ("GET", "/repos/o/r/actions/workflows/newsroom.yml/runs",
                       {"branch": "master", "status": "completed", "per_page": "1"})


def test_cli_lists_problems(settings, monkeypatch, capsys):
    from ainews import cli
    monkeypatch.setattr(cli, "load_settings", lambda: settings)
    monkeypatch.setattr(GitHubAPI, "from_env", classmethod(lambda cls: FakeGitHub(run("failure"))))
    assert cli.main(["watchdog"]) == 0
    assert "Newsroom ha fallado" in capsys.readouterr().out
