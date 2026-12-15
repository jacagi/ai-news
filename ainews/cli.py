"""Command line entry point: python -m ainews {run,build,all}."""

from __future__ import annotations

import argparse
import logging
import os
import sys

from .build import build_site
from .config import load_settings
from .pipeline import run


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="ainews", description="AI News España: newsroom pipeline and site builder")
    sub = parser.add_subparsers(dest="command", required=True)
    p_run = sub.add_parser("run", help="fetch feeds, select stories and write new articles")
    p_run.add_argument("--max-articles", type=int, help="override max_articles_per_run")
    p_run.add_argument("--dry-run", action="store_true", help="only show which stories the editor would pick")
    p_run.add_argument("--preview", action="store_true", help="research and write, print the articles, save nothing")
    p_build = sub.add_parser("build", help="render the static site into _site/")
    p_build.add_argument("--base-url", help="public URL of the site (e.g. https://user.github.io/ai-news)")
    p_all = sub.add_parser("all", help="run, then build")
    p_all.add_argument("--base-url")
    p_all.add_argument("--max-articles", type=int)
    parser.add_argument("-v", "--verbose", action="store_true")
    args = parser.parse_args(argv)

    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("trafilatura").setLevel(logging.ERROR)

    if getattr(args, "base_url", None):
        os.environ["AINEWS_BASE_URL"] = args.base_url
    if getattr(args, "max_articles", None) is not None:
        os.environ["AINEWS_MAX_ARTICLES"] = str(args.max_articles)
    settings = load_settings()

    if args.command in ("run", "all"):
        if not (os.environ.get("ANTHROPIC_API_KEY") or os.environ.get("ANTHROPIC_AUTH_TOKEN") or os.environ.get("ANTHROPIC_PROFILE")):
            logging.warning("No ANTHROPIC_API_KEY set; relying on an `ant auth login` profile if there is one")
        preview = getattr(args, "preview", False)
        published = run(settings, dry_run=getattr(args, "dry_run", False), preview=preview)
        print(f"{'Previewed' if preview else 'Published'} {len(published)} article(s)")
    if args.command in ("build", "all"):
        count = build_site(settings)
        print(f"Built site with {count} article(s) at {settings.output_dir}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
