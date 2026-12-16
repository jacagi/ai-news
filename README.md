# NoticIAs

An autonomous news site about Spain, written in Spanish by AI from public and official sources.
Live at **https://jacagi.github.io/ai-news/**.

Every three hours a GitHub Actions job:

1. reads the **headlines** of Spanish news outlets, only to learn what is happening;
2. has Claude **pick** the stories that official sources can confirm;
3. **researches** each story only in approved public sources (Government and ministries, BOE, INE, Parliament, courts, regional governments, EU bodies, parties, official Bluesky accounts and others);
4. **writes** an original article from that research, citing and linking every source;
5. adds a **real, credited photo** when a properly licensed one exists, or a labelled section illustration;
6. commits the article and **publishes** the static site on GitHub Pages.

Newspaper headlines are only a tip. The system never downloads or reads newspaper articles, never sends their text to the model, and articles never cite or name newspapers. Every article says it was written by AI without prior human review.

## Contents

- [Quick start](#quick-start)
- [Running it](#running-it)
- [Configuration](#configuration)
- [Repository layout](#repository-layout)
- [Development](#development)
- [More documentation](#more-documentation)

## Quick start

On GitHub (the current setup):

1. Add the repository secret `ANTHROPIC_API_KEY` (Settings → Secrets and variables → Actions).
2. Enable Pages with **Source: GitHub Actions** (Settings → Pages).
3. Merge to `master`. The `Newsroom` workflow then runs on its schedule, and you can run it by hand from the Actions tab.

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

The `Newsroom` workflow (`.github/workflows/newsroom.yml`) runs every three hours at minute 17 (UTC), and on demand from **Actions → Newsroom → Run workflow**. The run form takes:

| Input | Effect |
|---|---|
| `max_articles` | Stories to research in this run (blank: `max_articles_per_run`). |
| `preview` | Research and write, print the articles and research notes in the job log, publish nothing and save no state. |
| `research_model` / `research_effort` | Use another model or effort for research in this run only. |

A real run commits new articles and photos to `master` as `ai-news-bot`, builds the site and deploys it. A push to `master` rebuilds and redeploys the site without writing articles.

The `Tests` workflow runs the test suite on every pull request and on pushes to other branches.

### Command line

```bash
python -m ainews run --dry-run                    # only show which stories the editor would pick
python -m ainews run --preview --max-articles 1   # research and write, print, save nothing
python -m ainews run --max-articles 2             # write and save articles
python -m ainews build --base-url http://localhost:8000
python -m http.server -d _site 8000
python -m ainews all --base-url https://example.org   # run, then build
```

`-v` turns on debug logging. Every Claude call logs its tokens, searches, fetches and an estimated cost; each run ends with `Run: N of M stories published, estimated cost $X`.

## Configuration

| File | What it holds |
|---|---|
| `config/site.yaml` | Site name, tagline, base URL, sections, and the `pipeline` settings below. |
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

Environment overrides: `AINEWS_MODEL`, `AINEWS_RESEARCH_MODEL`, `AINEWS_RESEARCH_EFFORT`, `AINEWS_MAX_ARTICLES`, `AINEWS_BASE_URL`. The schedule is the `cron` line in `.github/workflows/newsroom.yml`.

The site name is `title` in `config/site.yaml`. The logo shows the letters "IA" in the name in lowercase red ("NoticIAs" is drawn as "Noticias" with "ia" in red), on the site and on share cards.

## Repository layout

```
ainews/                 the newsroom and the site builder (Python package)
  feeds.py              read RSS feeds, keep headline, link and date only
  editor.py             Claude picks the stories (headlines in, stories out)
  researcher.py         Claude researches a story in approved sources; dossier + verified URLs
  bluesky.py            Bluesky search limited to approved accounts
  writer.py             Claude writes the article from the dossier
  photos.py             find, check the licence of, download and resize a photo
  pipeline.py           runs the steps above for one newsroom run
  llm.py                Claude API wrapper: defaults, streaming, usage and cost logging
  store.py              articles as Markdown with YAML front matter; slugs
  build.py              renders the static site with Jinja2
  cards.py              draws the 1200×630 headline card for each article
  state.py              remembers which headlines were used (data/state.json)
  config.py, cli.py     settings loading; command line
  reslug.py             one-off maintenance: regenerate slugs, keep old URLs as redirects
config/                 site, feeds and approved sources
content/articles/       published articles (YYYY/MM/DD-slug.md), committed by the bot
content/images/         downloaded photos (WebP), committed by the bot
data/state.json         used headlines, committed by the bot
templates/              Jinja2 templates for every page, the RSS feed and the sitemap
static/                 stylesheet and the section illustrations (static/illustrations/*.svg)
assets/fonts/           Source Serif 4 (SIL Open Font License), used for the share cards
tools/illustrations.py  draws the section illustrations
tests/                  pytest suite with a fake Claude client; no network needed
docs/                   architecture and operations notes
```

`_site/` is the build output and is not committed.

## Development

```bash
python -m pytest -q
```

The tests use a fake Claude client and fake HTTP transports, so they cost nothing and need no network. They cover the whole run (feeds → editor → research → writer → photo → store → build), the safeguards (unverified and newspaper URLs dropped, drafts naming an outlet rejected), the research budget, cost estimates, photo licensing, cards and slugs.

Python 3.12 runs in CI; 3.13 works locally.

## More documentation

- [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md): how each step works and the safeguards that keep the site to official sources.
- [`docs/OPERATIONS.md`](docs/OPERATIONS.md): costs, monitoring, troubleshooting, maintenance and moving off GitHub Pages.
