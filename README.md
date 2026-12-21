# NoticIAs

An autonomous news site about Spain, written in Spanish by AI from public and official sources.
Address: **https://jacagi.github.io/ai-news/**. Until launch it shows only a "Próximamente" page ([docs/OPERATIONS.md](docs/OPERATIONS.md#launch)).

Each run of the newsroom:

1. reads the **headlines** of Spanish news outlets, only to learn what is happening;
2. has Claude **pick** the stories that official sources can confirm;
3. **researches** each story only in approved public sources (Government and ministries, BOE, INE, Parliament, courts, regional governments, EU bodies, parties, official Bluesky accounts and others);
4. **writes** an original article from that research, citing and linking every source, with every quotation checked word for word against the source it comes from;
5. adds a **real, credited photo** when a properly licensed one exists, or a labelled section illustration;
6. commits the article, **publishes** the static site on GitHub Pages and **shares** it on Facebook and X.

The newsroom runs in one of two modes: on the **Claude API** from a GitHub Actions workflow (paid per use), or as a scheduled **Claude Code session** that does the research and writing itself within a Claude plan's usage limits ([docs/DESK.md](docs/DESK.md)). Neither runs on its own until you start it: the workflow has no schedule, and desk mode needs a scheduled task.

Newspaper headlines are only a tip. The system never downloads or reads newspaper articles, never sends their text to the model, and articles never cite or name newspapers. Every article says under its summary that AI wrote it, and whether a person reviewed it. The legal page (`/aviso-legal/`) explains how to report errors and request a rectification ([docs/OPERATIONS.md](docs/OPERATIONS.md#corrections)).

**Picking the project up?** Start with [docs/PROJECT.md](docs/PROJECT.md): where things stand, what is waiting on the owner, every decision and the reason for it, and the ideas not done yet. Agents working here follow [CLAUDE.md](CLAUDE.md).

## Contents

- [Quick start](#quick-start)
- [Running it](#running-it)
- [Configuration](#configuration)
- [Repository layout](#repository-layout)
- [Development](#development)
- [More documentation](#more-documentation)

## Quick start

On GitHub (the current setup):

1. Create the `newsroom` environment and put `ANTHROPIC_API_KEY` in it ([docs/OPERATIONS.md](docs/OPERATIONS.md#secrets)).
2. Enable Pages with **Source: GitHub Actions** (Settings → Pages).
3. Write articles with either mode: run the `Newsroom` workflow from the Actions tab (API mode), or create the scheduled task in [docs/DESK.md](docs/DESK.md) (desk mode).
4. Optionally, set up Facebook and X ([docs/SOCIAL.md](docs/SOCIAL.md)).

Locally:

```bash
python -m venv .venv && . .venv/bin/activate
```

```bash
pip install -r requirements-dev.txt
```

```bash
export ANTHROPIC_API_KEY=...   # or: ant auth login
```

```bash
python -m ainews run --preview --max-articles 1
```

## Running it

### On GitHub Actions

The `Newsroom` workflow (`.github/workflows/newsroom.yml`) runs on demand from **Actions → Newsroom → Run workflow**, and on every push to `master`. It has no schedule; the comment at its top shows the line to add for one. The run form takes:

| Input | Effect |
|---|---|
| `max_articles` | Stories to research in this run (blank: `max_articles_per_run`). |
| `preview` | Research and write, print the articles and research notes in the job log, publish nothing and save no state. |
| `research_model` / `research_effort` | Use another model or effort for research in this run only. |

A real run commits new articles and photos to `master` as `ai-news-bot`, builds the site, deploys it and posts the new articles (the `social` job). A push to `master`, including the articles a desk session lands there, does the same without writing articles.

### As a Claude Code session (desk mode)

See [docs/DESK.md](docs/DESK.md): the session uses `python -m ainews desk brief | bluesky | skip | publish | submit` and opens a pull request; the **Desk gate** workflow checks it again with master's code and publishes it (after your `publicar` label, until you set `DESK_AUTOPUBLISH`).

The `Tests` workflow runs the test suite on every pull request and on pushes to other branches.

### Command line

```bash
python -m ainews run --dry-run                    # only show which stories the editor would pick
python -m ainews run --preview --max-articles 1   # research and write, print, save nothing
python -m ainews run --max-articles 2             # write and save articles
python -m ainews build --base-url http://localhost:8000   # before launch: add --full for the whole site
python -m http.server -d _site 8000
python -m ainews all --base-url https://example.org   # run, then build
python -m ainews desk brief                       # desk mode: see docs/DESK.md
python -m ainews social --dry-run                 # show what would be posted (docs/SOCIAL.md)
GH_TOKEN=… GITHUB_REPOSITORY=owner/repo python -m ainews watchdog   # what needs attention (docs/OPERATIONS.md#alerts)
python -m ainews correct https://…/2026/12/17/titular/ "Nota"      # add a correction (docs/OPERATIONS.md#corrections)
```

`-v` turns on debug logging. Every Claude call logs its tokens, searches, fetches and an estimated cost; each run ends with `Run: N of M stories published, estimated cost $X`.

## Configuration

| File | What it holds |
|---|---|
| `config/site.yaml` | Site name, tagline, base URL, whether the site is `launched`, sections, and the `pipeline` settings below. |
| `config/feeds.yaml` | RSS feeds used for headlines only. A feed's `category` is just a hint for the editor. |
| `config/research.yaml` | The approved sources: web domains for search and page reading, and Bluesky accounts. A Bluesky account whose handle is an approved domain (such as `policia.es`) is approved too. |

Pipeline settings in `config/site.yaml`:

| Setting | Default | Meaning |
|---|---|---|
| `model` / `effort` | `claude-opus-5-5` / `medium` | Editor and writer. |
| `research_model` / `research_effort` | `claude-sonnet-5-5` / `high` | Researcher. Empty means the same as `model` / `effort`. |
| `max_articles_per_run` | `2` | Stories researched per run. |
| `candidate_max_age_hours` | `12` | Only headlines newer than this are considered. |
| `max_candidates` | `250` | Headlines sent to the editor, balanced across outlets. |
| `dedupe_window_days` | `3` | Recent titles shown to the editor so it doesn't repeat stories. |
| `state_retention_days` | `14` | How long used headlines are remembered. |
| `max_searches_per_story` / `max_fetches_per_story` | `5` / `6` | Research budget the researcher is told about. |
| `max_research_turns` | `8` | Research rounds before a story is dropped. |
| `fetch_max_tokens` | `6000` | Most text kept from each page read. |
| `bluesky_lookback_days` | `7` | How far back Bluesky searches go. |
| `photos` | `true` | Look for a credited photo for each article. |
| `desk_articles_per_run` | `1` | Stories per desk session. |

The `social` section sets which networks are used and X's limits (`x_daily_limit: 2`, `x_min_gap_hours: 6`); see [docs/SOCIAL.md](docs/SOCIAL.md). `publisher` (name and contact email for the legal page) and `analytics` (an optional GoatCounter code) are explained in [docs/OPERATIONS.md](docs/OPERATIONS.md#corrections); `alerts` in [docs/OPERATIONS.md](docs/OPERATIONS.md#alerts).

Environment overrides: `AINEWS_MODEL`, `AINEWS_RESEARCH_MODEL`, `AINEWS_RESEARCH_EFFORT`, `AINEWS_MAX_ARTICLES`, `AINEWS_BASE_URL`.

Secrets, in the `newsroom` environment that only `master` can use: `ANTHROPIC_API_KEY` for API mode; `FACEBOOK_PAGE_ID`, `FACEBOOK_PAGE_TOKEN`, `X_CLIENT_ID`, `X_CLIENT_SECRET`, `X_REFRESH_TOKEN`, `X_TOKEN_KEY` for social posting.

The site name is `title` in `config/site.yaml`. The logo shows the letters "IA" in the name in lowercase red ("NoticIAs" is drawn as "Noticias" with "ia" in red), on the site and on share cards.

## Repository layout

```
ainews/                 the newsroom and the site builder (Python package)
  feeds.py              read RSS feeds, keep headline, link and date only
  editor.py             Claude picks the stories (headlines in, stories out)
  researcher.py         Claude researches a story in approved sources; dossier + verified URLs
  bluesky.py            Bluesky search limited to approved accounts
  writer.py             Claude writes the article from the dossier
  quotes.py             checks that every quotation is word for word in a source
  photos.py             find, check the licence of, download and resize a photo
  pipeline.py           runs the steps above for one newsroom run (API mode)
  desk.py               commands for a Claude Code session doing the same work (desk mode)
  gate.py               the Desk gate: checks a desk pull request as data and publishes it
  social.py             posts new articles to Facebook and X
  watchdog.py           finds what needs a person and keeps the alert issue
  corrections.py        adds corrections and rectifications to published articles
  github.py             small GitHub REST client for the gate and the watchdog
  llm.py                Claude API wrapper: defaults, streaming, usage and cost logging
  store.py              articles as Markdown with YAML front matter; slugs
  build.py              renders the static site with Jinja2
  cards.py              draws the 1200×630 headline card for each article
  state.py              remembers which headlines were used (data/state.json)
  config.py, cli.py     settings loading; command line
  textutil.py           small text helpers shared by the pipeline and the site builder
  reslug.py             one-off maintenance: regenerate slugs, keep old URLs as redirects
config/                 site, feeds and approved sources
content/articles/       published articles (YYYY/MM/DD-slug.md), committed by the bot
content/images/         downloaded photos (WebP), committed by the bot
data/state.json         used headlines, committed by the bot
data/social.json        articles already posted to each network, and each network's last failure
data/x_token.enc        X refresh token, encrypted with the X_TOKEN_KEY secret
templates/              Jinja2 templates for every page, the RSS feed and the sitemap
static/                 stylesheet and the section illustrations (static/illustrations/*.svg)
assets/fonts/           Source Serif 4 (SIL Open Font License), used for the share cards
tools/illustrations.py  draws the section illustrations
tools/desk_permissions.py  writes .claude/settings.json from the approved sources
tools/sample_site.py    builds a sample site of lorem ipsum articles in _sample/
.claude/settings.json   what Claude Code sessions may do here without asking (desk mode)
.github/workflows/      newsroom.yml (write, build, deploy, post), desk-gate.yml, tests.yml
tests/                  pytest suite with a fake Claude client; no network needed
docs/                   project notes, architecture, operations, desk mode, social networks
CLAUDE.md               instructions for agents (Claude Code) working in this repository
```

`_site/` (the build output), `_sample/` (the sample site) and `.desk/` (a desk session's working files) are not committed.

## Development

```bash
python -m pytest -q
```

The tests use a fake Claude client and fake HTTP transports, so they cost nothing and need no network. They cover the whole run (feeds → editor → research → writer → photo → store → build), the safeguards (unverified and newspaper URLs dropped, drafts naming an outlet rejected, made-up quotations rewritten or dropped, safe rendering), the research budget, cost estimates, photo licensing, cards, slugs, the desk commands' and the Desk gate's checks, social posting (limits, OAuth 2.0 token rotation, the X login flow, recorded failures), the watchdog, the AI labels, corrections and the legal page.

Python 3.12 runs in CI; 3.13 works locally.

To see the design with content, before launch or after changing a template:

```bash
python tools/sample_site.py
```

It writes lorem ipsum articles to `_sample/` (never to `content/`) and builds the whole site there with relative links: open `_sample/site/index.html` in a browser.

## More documentation

- [`docs/PROJECT.md`](docs/PROJECT.md): where the project stands, what is waiting on the owner, decisions and their reasons, ideas not done yet, and the history.
- [`CLAUDE.md`](CLAUDE.md): the rules and working practices for agents in this repository, including keeping these docs current.
- [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md): how each step works and the safeguards that keep the site to official sources.
- [`docs/OPERATIONS.md`](docs/OPERATIONS.md): costs, monitoring, troubleshooting, maintenance and moving off GitHub Pages.
- [`docs/DESK.md`](docs/DESK.md): desk mode, with the scheduled-task prompt.
- [`docs/SOCIAL.md`](docs/SOCIAL.md): setting up the Facebook Page and the X account.
