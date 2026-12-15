"""Persistent pipeline state: which feed items have already been used."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path


class State:
    def __init__(self, path: Path):
        self.path = path
        self.used: dict[str, str] = {}
        if path.exists():
            data = json.loads(path.read_text(encoding="utf-8"))
            self.used = data.get("used_items", {})

    def is_used(self, item_id: str) -> bool:
        return item_id in self.used

    def mark_used(self, item_ids, when: datetime | None = None) -> None:
        stamp = (when or datetime.now(timezone.utc)).isoformat(timespec="seconds")
        for item_id in item_ids:
            self.used[item_id] = stamp

    def prune(self, retention_days: int, now: datetime | None = None) -> None:
        cutoff = (now or datetime.now(timezone.utc)) - timedelta(days=retention_days)
        self.used = {
            k: v for k, v in self.used.items() if datetime.fromisoformat(v) >= cutoff
        }

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = {"used_items": dict(sorted(self.used.items()))}
        self.path.write_text(json.dumps(payload, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
