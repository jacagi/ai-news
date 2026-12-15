"""One-off maintenance: regenerate article slugs, keeping old URLs as redirects.

Usage: python -m ainews.reslug
"""

from __future__ import annotations

from .config import load_settings
from .store import article_path, load_article, make_slug, save_article


def main() -> None:
    settings = load_settings()
    for path in sorted(settings.content_dir.rglob("*.md")):
        article = load_article(path)
        new_slug = make_slug(article.title)
        if new_slug == article.slug:
            continue
        old_url = article.url_path
        article.slug = new_slug
        if old_url not in article.aliases:
            article.aliases.append(old_url)
        if article_path(settings.content_dir, article).exists():
            print(f"skip (target exists): {path}")
            continue
        new_path = save_article(settings.content_dir, article)
        path.unlink()
        print(f"{old_url} -> {article.url_path}  ({new_path.name})")


if __name__ == "__main__":
    main()
