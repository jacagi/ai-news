# AI News España

An autonomous Spanish news site. Every two hours a GitHub Actions job reads the RSS feeds of Spanish outlets, has Claude pick the most relevant stories, writes an original article in Spanish for each one (citing and linking its sources), commits the articles to this repository and publishes the static site on GitHub Pages.

## How it works

```
RSS feeds ──► candidates ──► Editor (Claude) ──► stories ──► source pages ──► Writer (Claude) ──► Markdown ──► static site
 config/feeds.yaml          groups headlines,               fetched and                         content/articles/   _site/
                            discards opinion,               extracted with                      (committed)         (GitHub Pages)
                            avoids repeats                  trafilatura
```

1. **Fetch** (`ainews/feeds.py`): reads every feed in `config/feeds.yaml`, keeps items from the last 12 hours that haven't been used yet (`data/state.json`), and interleaves outlets so high-volume feeds don't crowd out the others.
2. **Edit** (`ainews/editor.py`): one Claude call receives the headlines plus the titles published in the last few days, groups headlines about the same event, drops opinion, ads and routine pieces, and returns up to N stories with a section and an angle.
3. **Write** (`ainews/writer.py`): for each story the source pages are downloaded and their text extracted, then Claude writes an original article (title, standfirst, 300-650 word body, tags) under strict rules: facts only from the sources, attribution, no invented quotes, no copied sentences. It can decline when the material isn't solid enough.
4. **Store** (`ainews/store.py`): articles are saved as Markdown with YAML front matter under `content/articles/YYYY/MM/`.
5. **Build** (`ainews/build.py`): Jinja2 templates render the front page, section pages, article pages, an RSS feed, a sitemap and an "about" page into `_site/`.

Every article page states that it was written by AI without human review and lists its sources.

## Setup (GitHub Actions + Pages)

1. Add a repository secret `ANTHROPIC_API_KEY` (Settings → Secrets and variables → Actions).
2. Enable Pages with **Source: GitHub Actions** (Settings → Pages).
3. Merge to `master`. The `Newsroom` workflow runs every two hours; run it by hand from the Actions tab to publish the first articles straight away (you can set how many).

Scheduled workflows only run on the default branch, and GitHub pauses them after 60 days without repository activity (the bot's own commits count as activity).

## Running locally

```bash
python -m venv .venv && . .venv/bin/activate
pip install -r requirements-dev.txt
```

```bash
ant auth login   # or set ANTHROPIC_API_KEY
```

```bash
python -m ainews run --dry-run      # show which stories the editor would pick
python -m ainews run --max-articles 2
python -m ainews build && python -m http.server -d _site 8000
```

```bash
python -m pytest -q
```

## Configuration

- `config/site.yaml`: site name, sections, model (`claude-opus-5-5` by default), effort, articles per run, time windows.
- `config/feeds.yaml`: the RSS sources. The `category` of a feed is only a hint for the editor.
- Environment overrides: `AINEWS_MODEL`, `AINEWS_MAX_ARTICLES`, `AINEWS_BASE_URL`.
- Schedule: the `cron` line in `.github/workflows/newsroom.yml`.

## Cost

With the defaults (4 articles per run, every 2 hours, `claude-opus-5-5` at medium effort) expect roughly $0.40-0.60 per run, about $5-7 a day ($150-200 a month). Lower `max_articles_per_run`, run less often, or set `AINEWS_MODEL=claude-sonnet-5-5` to reduce it. Each run logs the tokens used per call.

## Moving off GitHub Pages later

The pipeline doesn't depend on GitHub: `python -m ainews all --base-url https://your-domain` writes articles into `content/` and the site into `_site/`. On your own server, run that from cron (or a container) and serve `_site/` with any web server; keep `content/` and `data/state.json` on persistent storage.
