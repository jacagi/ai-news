"""Corrections and rectifications: notes added to a published article (docs/OPERATIONS.md#corrections).

    python -m ainews correct https://…/2026/12/17/slug/ "Una versión anterior decía…"
    python -m ainews correct 2026/12/17/slug "Texto remitido, palabra por palabra" --rectification "Nombre"

The note appears at the top of the article with its date, and in the list on /aviso-legal/.
Fixing the text itself is a separate edit of the article's body.
"""

from __future__ import annotations

import re
from datetime import datetime, timezone
from pathlib import Path

import yaml

from .config import Settings
from .store import CORRECTION, RECTIFICATION, Article, Correction, load_article, parse_article, split_front_matter

ARTICLE_PATH = re.compile(r"(\d{4})/(\d{2})/(\d{2})/([a-z0-9]+(?:-[a-z0-9]+)*)/?$")


def find(settings: Settings, target: str) -> Path:
    """The file of the article named by `target`: its address (full or from the year on), or its file."""
    path = Path(target)
    if path.suffix == ".md" and path.is_file():
        return path
    match = ARTICLE_PATH.search(target.split("#")[0].split("?")[0])
    if not match:
        raise LookupError(f"{target!r} is not an article address like …/2026/12/17/titular/ or a .md file")
    year, month, day, slug = match.groups()
    found = settings.content_dir / year / month / f"{day}-{slug}.md"
    if found.is_file():
        return found
    for candidate in settings.content_dir.rglob("*.md"):  # a file named differently from its address
        if load_article(candidate).url_path == f"/{year}/{month}/{day}/{slug}/":
            return candidate
    raise LookupError(f"no article at {target!r}")


def add(settings: Settings, target: str, text: str, author: str = "", rectification: bool = False,
        when: datetime | None = None) -> tuple[Path, Article]:
    """Add a correction (or, with `rectification`, a rectification sent by `author`) to an article.
    Only the front matter changes: the rest of the file is kept as it is."""
    text = text.strip()
    if not text:
        raise ValueError("the note is empty")
    if rectification and not author.strip():
        raise ValueError("a rectification needs the name of who sent it")
    path = find(settings, target)
    raw = path.read_text(encoding="utf-8")
    meta, body = split_front_matter(raw)
    entry = Correction(date=(when or datetime.now(timezone.utc)).astimezone(timezone.utc), text=text,
                       kind=RECTIFICATION if rectification else CORRECTION, author=author.strip())
    meta.setdefault("corrections", [])
    if not isinstance(meta["corrections"], list):
        raise ValueError(f"{path}: `corrections` is not a list")
    meta["corrections"].append({"date": entry.date.isoformat(timespec="seconds"), "kind": entry.kind,
                                **({"author": entry.author} if entry.author else {}), "text": entry.text})
    front = yaml.safe_dump(meta, allow_unicode=True, sort_keys=False, width=1000)  # as store.save_article
    updated = f"---\n{front}---\n{body}"
    article = parse_article(updated)  # raises, before anything is written, if it doesn't read back
    path.write_text(updated, encoding="utf-8")
    return path, article
