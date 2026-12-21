# Instructions for agents

## Desk sessions: stop here

If your task prompt says you are the NoticIAs newsroom desk, follow that prompt and [docs/DESK.md](docs/DESK.md) only, and ignore the rest of this file. Don't edit any file yourself except your draft in `.desk/`. The desk commands save and commit everything else.

## The project

NoticIAs is an automated news site about Spain. AI writes it in Spanish from public and official sources. It is built with Python and published as a static site on GitHub Pages.

Start with [docs/PROJECT.md](docs/PROJECT.md). It covers where things stand, what is waiting on the owner, every decision and the reason for it, and the ideas not done yet. These docs explain how each part works:

- [README.md](README.md)
- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)
- [docs/OPERATIONS.md](docs/OPERATIONS.md)
- [docs/DESK.md](docs/DESK.md)
- [docs/SOCIAL.md](docs/SOCIAL.md)

## Rules that don't bend

- **Newspapers.** Their headlines are only tips. Never fetch or read a newspaper article, and never send its text to a model. Never name, cite or credit a newspaper in an article. Research only in the sources listed in `config/research.yaml`.
- **Images.** Never use AI-generated photos. Use only real, credited photos: Pool Moncloa photos from cited La Moncloa pages, or freely licensed images from Wikimedia Commons. Otherwise, the article gets a section illustration.
- **AI label.** Every article says that AI wrote it, and whether a person reviewed it.
- **Test content.** Test content never goes in `content/`. For fake articles, use `python tools/sample_site.py`, which writes to `_sample/`.
- **Nothing goes live or costs money without the owner.** Unless the owner asks:
  - keep `launched: false`;
  - add no schedule to the `Newsroom` workflow and create no scheduled task;
  - run nothing that publishes, posts or bills the API, such as a real `python -m ainews run` or a `Newsroom` workflow run.
- **Privacy.** Never put the owner's email address or personal details in the site, the config, commits or requests to outside services. The publisher contact stays blank until the owner fills it in.
- **Secrets.** Never commit keys. They live in the `newsroom` GitHub environment.

## How to work here

- **Setup:** run `python -m venv .venv`, then `pip install -r requirements-dev.txt`. CI uses Python 3.12; 3.13 works too.
- **Tests:** `python -m pytest -q` and `python -m pyflakes ainews tests tools` must pass before every commit. The tests use fake Claude and HTTP clients, so they need no network and cost nothing. Add tests with every change.
- **Seeing the pages:** run `python tools/sample_site.py` and open `_sample/site/index.html`. Or run `python -m ainews build --full --base-url http://localhost:8000`.
- **Branches:**
  - work on a `claude/…` branch;
  - open a pull request to `master`, and merge it only when the owner asks;
  - a push to `master` rebuilds and deploys the site and runs social posting, but writes no articles.
- **Workflows and `.claude/`:** `.claude/settings.json` blocks every session from editing `.github/` and `.claude/`, from pushing to `master` and from force-pushing. When a workflow or that file must change, write out the exact change for the owner to apply. `tools/desk_permissions.py` generates `.claude/settings.json` from `config/research.yaml`, and a test fails when the file is out of date. So after any change to the approved sources, the owner must run `python tools/desk_permissions.py` and commit the result.
- **Repository settings:** a session can't read or change environments, secrets, variables, Pages or Actions policies. Give the owner the steps, and list them in docs/PROJECT.md under "Waiting on the owner".
- **Language:** the site and its articles are in Spanish. Code, comments and docs are in English. The owner writes in English and prefers short, plain answers.

## Keep the documentation current

The owner must be able to continue from the repository alone, without any conversation. So, in the same branch as each change:

1. Update the doc that describes what you changed: README.md or the right file in `docs/`.
2. Update [docs/PROJECT.md](docs/PROJECT.md) wherever the change affects it:
   - "Where things stand";
   - "Waiting on the owner";
   - "Decisions and why", with the reason for each decision;
   - "Ideas not done yet";
   - the "Last updated" line.
3. Record there any decisions the owner makes in conversation, and ideas discussed but not built, even when no code changes.
4. When you open the pull request, add its row to the "History" table and push that before it is merged.

Never leave a decision or a conclusion only in the chat.
