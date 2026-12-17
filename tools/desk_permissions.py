"""Writes .claude/settings.json: what a Claude Code session may do in this repository
without asking, and what it may never do.

A scheduled desk session runs with nobody watching, so anything not allowed here waits
for an approval that never comes. The allow list is therefore also a limit: the desk
commands, installing the dependencies, web search, and WebFetch only on the approved
domains of config/research.yaml. The deny list keeps every session away from the
workflows and from these settings, and from force pushes and pushes to master.

Run it after changing config/research.yaml (a test fails until you do):

    python tools/desk_permissions.py
"""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from ainews.config import load_settings  # noqa: E402

TARGET = ROOT / ".claude" / "settings.json"

ALLOW = [
    "Bash(python -m ainews desk *)",
    "Bash(pip install -q -r requirements.txt)",
    "WebSearch",
]
DENY = [
    "Edit(/.github/**)",
    "Edit(/.claude/**)",
    "Bash(git push --force *)",
    "Bash(git push -f *)",
    "Bash(git push origin master *)",
    "Bash(git push origin HEAD:master *)",
]


def build(domains: list[str]) -> dict:
    fetch = [rule for d in sorted(set(domains)) for rule in (f"WebFetch(domain:{d})", f"WebFetch(domain:*.{d})")]
    return {"permissions": {"allow": ALLOW + fetch, "deny": DENY}}


def render(domains: list[str]) -> str:
    return json.dumps(build(domains), indent=2, ensure_ascii=False) + "\n"


if __name__ == "__main__":
    TARGET.parent.mkdir(exist_ok=True)
    TARGET.write_text(render(load_settings().research.domains), encoding="utf-8")
    print(f"Wrote {TARGET.relative_to(ROOT)}")
