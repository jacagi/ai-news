"""Command line entry point: python -m ainews {run,build,all,desk,social,gate,watchdog,correct}."""

from __future__ import annotations

import argparse
import json
import logging
import os
import sys

from . import desk
from .build import build_site
from .config import load_settings
from .pipeline import run


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="ainews", description="NoticIAs: newsroom pipeline and site builder")
    sub = parser.add_subparsers(dest="command", required=True)
    p_run = sub.add_parser("run", help="fetch feeds, select stories and write new articles")
    p_run.add_argument("--max-articles", type=int, help="override max_articles_per_run")
    p_run.add_argument("--dry-run", action="store_true", help="only show which stories the editor would pick")
    p_run.add_argument("--preview", action="store_true", help="research and write, print the articles, save nothing")
    p_build = sub.add_parser("build", help="render the static site into _site/")
    p_build.add_argument("--base-url", help="public URL of the site (e.g. https://user.github.io/ai-news)")
    p_build.add_argument("--full", action="store_true",
                         help="build the whole site even before launch (launched: false), to look at locally")
    p_all = sub.add_parser("all", help="run, then build")
    p_all.add_argument("--base-url")
    p_all.add_argument("--max-articles", type=int)
    p_desk = sub.add_parser("desk", help="tools for a Claude Code session that writes the articles (docs/DESK.md)")
    desk_sub = p_desk.add_subparsers(dest="desk_command", required=True)
    p_brief = desk_sub.add_parser("brief", help="the candidate headlines, rules and approved sources")
    p_brief.add_argument("--out", help="write the brief to this file instead of printing it")
    p_bsky = desk_sub.add_parser("bluesky", help="search posts from approved Bluesky accounts")
    p_bsky.add_argument("query", nargs="?", default="")
    p_bsky.add_argument("--account", default="", help="handle of one approved account")
    p_skip = desk_sub.add_parser("skip", help="mark headlines as used (story not verified)")
    p_skip.add_argument("item_ids", nargs="+")
    p_pub = desk_sub.add_parser("publish", help="validate a draft JSON file and save the article")
    p_pub.add_argument("draft")
    p_pub.add_argument("--no-check-links", action="store_true", help="don't check that the sources load")
    p_pub.add_argument("--dry-run", action="store_true", help="validate only, save nothing")
    p_sub = desk_sub.add_parser("submit", help="commit, push and open the pull request for the Desk gate")
    p_sub.add_argument("--branch", required=True, help="this session's claude/… branch")
    p_gate = sub.add_parser("gate", help="GitHub Actions only: check and publish a desk pull request")
    p_gate.add_argument("--head", required=True, help="git ref of the pull request's head, fetched as data")
    p_gate.add_argument("--pr", type=int, required=True)
    p_gate.add_argument("--publish", action="store_true", help="publish valid articles (else wait for the label)")
    p_social = sub.add_parser("social", help="post new articles to Facebook and X (docs/SOCIAL.md)")
    p_social.add_argument("action", nargs="?", choices=["post", "x-login"], default="post",
                          help="x-login: one-off, on your computer, to get the X refresh token")
    p_social.add_argument("--base-url")
    p_social.add_argument("--dry-run", action="store_true", help="print the posts, send nothing")
    p_watch = sub.add_parser("watchdog", help="GitHub Actions: list what needs a person (docs/OPERATIONS.md#alerts)")
    p_watch.add_argument("--issue", action="store_true", help="open, update or close the alert issue")
    p_fix = sub.add_parser("correct", help="add a correction or a rectification to a published article "
                                           "(docs/OPERATIONS.md#corrections)")
    p_fix.add_argument("article", help="the article's address (…/2026/12/17/titular/) or its .md file")
    p_fix.add_argument("text", help="the note, in Spanish; for a rectification, the text as it was sent")
    p_fix.add_argument("--rectification", metavar="WHO", default="",
                       help="publish a rectification sent by WHO (the right of rectification)")
    parser.add_argument("-v", "--verbose", action="store_true")
    args = parser.parse_args(argv)

    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    logging.getLogger("httpx").setLevel(logging.WARNING)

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
    if args.command == "desk":
        return _desk(settings, args)
    if args.command == "gate":
        from . import gate
        return gate.main(settings, args.head, args.pr, args.publish)
    if args.command == "social":
        from . import social
        if args.action == "x-login":
            import getpass
            client_id = os.environ.get("X_CLIENT_ID") or input("X OAuth 2.0 Client ID: ").strip()
            client_secret = os.environ.get("X_CLIENT_SECRET") or getpass.getpass("X OAuth 2.0 Client Secret: ").strip()
            token = social.x_login(client_id, client_secret)
            print("\nSave this as the X_REFRESH_TOKEN secret in GitHub (Settings > Secrets and variables > Actions).")
            print("Don't paste it anywhere else.\n")
            print(token)
            return 0
        counts = social.Poster(settings, dry_run=args.dry_run, require_live=not args.dry_run).run()
        print(f"Posted {counts['facebook']} to Facebook, {counts['x']} to X")
    if args.command == "watchdog":
        from . import watchdog
        from .github import GitHubAPI
        github = GitHubAPI.from_env()
        found = watchdog.problems(settings, github)
        print("\n".join(f"- {p.text}" for p in found) or "All well")
        if args.issue:
            print("Alert issue:", watchdog.report(github, found, os.environ.get("GITHUB_REPOSITORY_OWNER", "")))
    if args.command == "correct":
        from . import corrections
        path, article = corrections.add(settings, args.article, args.text, author=args.rectification,
                                        rectification=bool(args.rectification))
        kind = "Rectification" if args.rectification else "Correction"
        print(f"{kind} added to {path} ({article.title}).")
        print("If the text itself is wrong, edit the body too. Then commit to master: the site updates on push.")
        return 0
    if args.command in ("build", "all"):
        full = getattr(args, "full", False)
        count = build_site(settings, full=full)
        if settings.launched or full:
            print(f"Built site with {count} article(s) at {settings.output_dir}")
        else:
            print(f"Not launched: built only the holding page at {settings.output_dir} (--full builds everything)")
    return 0


def _desk(settings, args) -> int:
    if args.desk_command == "brief":
        text = desk.brief(settings)
        if args.out:
            from pathlib import Path
            Path(args.out).parent.mkdir(parents=True, exist_ok=True)
            Path(args.out).write_text(text, encoding="utf-8")
            print(f"Brief written to {args.out} ({len(text.splitlines())} lines). Read all of it.")
        else:
            print(text)
    elif args.desk_command == "bluesky":
        print(json.dumps(desk.bluesky_search(settings, args.query, args.account), ensure_ascii=False, indent=1))
    elif args.desk_command == "skip":
        try:
            desk.skip(settings, args.item_ids)
        except ValueError as exc:
            print(exc)
            return 1
        print(f"Marked {len(args.item_ids)} headline(s) as used")
    elif args.desk_command == "publish":
        from pathlib import Path
        try:
            article = desk.publish(settings, Path(args.draft), check_links=not args.no_check_links, dry_run=args.dry_run)
        except desk.DraftError as exc:
            print("Draft rejected:")
            for problem in exc.problems:
                print(f"- {problem}")
            return 1
        print(f"{'Valid' if args.dry_run else 'Published'}: {article.title} -> {article.url_path}")
        if article.image:
            print(f"Photo: {article.image['credit']}")
    elif args.desk_command == "submit":
        try:
            print(desk.submit(settings, args.branch))
        except desk.SubmitError as exc:
            print(f"Not submitted: {exc}")
            return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
