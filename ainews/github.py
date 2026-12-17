"""A small client for this repository's GitHub REST API, used inside GitHub Actions with the
workflow's token (the Desk gate and the watchdog)."""

from __future__ import annotations

import logging
import os

import httpx

log = logging.getLogger(__name__)


class GitHubAPI:
    def __init__(self, repository: str, token: str, client: httpx.Client | None = None):
        self.repository = repository
        self.base = f"https://api.github.com/repos/{repository}"
        self.client = client or httpx.Client(timeout=30, headers={
            "Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28"})

    @classmethod
    def from_env(cls):
        return cls(os.environ["GITHUB_REPOSITORY"], os.environ.get("GH_TOKEN") or os.environ["GITHUB_TOKEN"])

    def _call(self, method: str, path: str, **kwargs) -> httpx.Response:
        """A request whose failure is logged, not raised (422: already done, e.g. the label exists)."""
        response = self.client.request(method, self.base + path, **kwargs)
        if response.status_code >= 400 and response.status_code != 422:
            log.error("GitHub %s %s failed (%s): %s", method, path, response.status_code, response.text[:300])
        return response

    def _get(self, path: str, **params) -> dict | list:
        """A read that must succeed."""
        response = self.client.get(self.base + path, params=params)
        response.raise_for_status()
        return response.json()

    def comment(self, number: int, body: str) -> None:
        """Comment on an issue or pull request."""
        self._call("POST", f"/issues/{number}/comments", json={"body": body})

    def create_label(self, name: str, color: str, description: str) -> None:
        self._call("POST", "/labels", json={"name": name, "color": color, "description": description})

    def open_pulls(self) -> list[dict]:
        return self._get("/pulls", state="open", per_page=100)

    def open_issues(self, label: str) -> list[dict]:
        """Open issues (not pull requests) with `label`."""
        return [i for i in self._get("/issues", state="open", labels=label, per_page=100) if "pull_request" not in i]

    def create_issue(self, title: str, body: str, labels: list[str]) -> None:
        self._call("POST", "/issues", json={"title": title, "body": body, "labels": labels})

    def update_issue(self, number: int, body: str) -> None:
        self._call("PATCH", f"/issues/{number}", json={"body": body})

    def close_issue(self, number: int) -> None:
        self._call("PATCH", f"/issues/{number}", json={"state": "closed"})

    def latest_run(self, workflow: str, branch: str = "master") -> dict | None:
        """The newest finished run of a workflow on a branch."""
        runs = self._get(f"/actions/workflows/{workflow}/runs", branch=branch, status="completed", per_page=1)
        return (runs.get("workflow_runs") or [None])[0]
