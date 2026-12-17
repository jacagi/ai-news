"""The watchdog: finds what needs a person and keeps one GitHub issue about it.

`python -m ainews watchdog` lists the problems; with `--issue` (in the Watchdog workflow,
docs/OPERATIONS.md#alerts) it opens the issue "Alertas de NoticIAs", mentioning the repository's
owner so GitHub notifies them, comments when new problems appear, and closes the issue when all
is well. Problems:

- the newest finished Newsroom run on master failed (build, deploy or social posting);
- a desk pull request has waited `alerts.review_wait_hours` for the `publicar` label;
- no new article for `alerts.max_quiet_hours` (0 = off: set it once the engine runs);
- posting to Facebook or X fails (data/social.json keeps the last failure until a post works).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from .config import Settings
from .github import GitHubAPI
from .social import SocialState
from .store import load_all

TITLE = "Alertas de NoticIAs"
LABEL = "alerta"
FAILED = ("failure", "timed_out", "startup_failure")
NETWORKS = {"facebook": "Facebook", "x": "X"}
_KEYS = re.compile(r"<!-- watchdog: ([^>]*) -->")


@dataclass(frozen=True)
class Problem:
    key: str   # stays the same while the problem lasts, so it is announced once
    text: str


def _time(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def problems(settings: Settings, github: GitHubAPI, now: datetime | None = None) -> list[Problem]:
    now = now or datetime.now(timezone.utc)
    tz = ZoneInfo(settings.timezone)
    found: list[Problem] = []

    def local(when: datetime) -> str:
        return when.astimezone(tz).strftime("%d/%m %H:%M")

    run = github.latest_run("newsroom.yml")
    if run and run.get("conclusion") in FAILED:
        found.append(Problem(f"run-{run['id']}", f"La última ejecución de Newsroom ha fallado "
                                                 f"({local(_time(run['created_at']))}): {run['html_url']}"))

    wait = timedelta(hours=settings.alerts.review_wait_hours)
    for pull in github.open_pulls():
        title = pull.get("title", "")
        if title.startswith("Desk:") and title != "Desk: titulares descartados":
            waited = now - _time(pull["created_at"])
            if waited >= wait:
                found.append(Problem(f"pr-{pull['number']}", f"«{title}» lleva {waited // timedelta(hours=1)} h "
                                                             f"esperando la etiqueta `publicar`: {pull['html_url']}"))

    if settings.alerts.max_quiet_hours:
        latest = max((a.date for a in load_all(settings.content_dir)), default=None)
        quiet = timedelta(hours=settings.alerts.max_quiet_hours)
        if latest is None or now - latest >= quiet:
            since = f" (la última, {local(latest)})" if latest else ""
            found.append(Problem("quiet", f"No se ha publicado ninguna noticia en {settings.alerts.max_quiet_hours} "
                                          f"horas{since}. Revisa que el motor (desk o API) siga en marcha."))

    for network, error in sorted(SocialState(settings.social_state_path).errors.items()):
        found.append(Problem(f"social-{network}", f"{NETWORKS.get(network, network)}: la publicación falla desde "
                                                  f"{local(_time(error['since']))} ({error.get('error', '')})."))
    return found


def _body(found: list[Problem], owner: str) -> str:
    lines = "\n".join(f"- {p.text}" for p in found)
    keys = ",".join(sorted(p.key for p in found))
    greeting = f"@{owner}, " if owner else ""
    return (f"{greeting}NoticIAs necesita atención:\n\n{lines}\n\n"
            "El workflow Watchdog actualiza esta incidencia cada pocas horas y la cierra cuando todo vuelve a "
            f"estar en orden (docs/OPERATIONS.md).\n<!-- watchdog: {keys} -->")


def report(github: GitHubAPI, found: list[Problem], owner: str) -> str:
    """Bring the alert issue up to date. Returns what was done."""
    issues = github.open_issues(LABEL)
    issue = issues[0] if issues else None
    if not found:
        if not issue:
            return "all well"
        github.comment(issue["number"], "Todo vuelve a estar en orden: se cierra la alerta.")
        github.close_issue(issue["number"])
        return "closed"
    if not issue:
        github.create_label(LABEL, "d93f0b", "Watchdog: NoticIAs needs attention")
        github.create_issue(TITLE, _body(found, owner), [LABEL])
        return "opened"
    match = _KEYS.search(issue.get("body") or "")
    known = set(match.group(1).split(",")) if match and match.group(1) else set()
    new = [p for p in found if p.key not in known]
    if new:
        github.comment(issue["number"], "Nuevos problemas:\n\n" + "\n".join(f"- {p.text}" for p in new))
    if {p.key for p in found} != known:
        github.update_issue(issue["number"], _body(found, owner))
        return "updated"
    return "unchanged"
