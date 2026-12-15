# AI News España

An autonomous Spanish news site. Every two hours a GitHub Actions job reads the headlines of Spanish outlets to see what is happening, has Claude pick the stories that can be checked in official sources, researches each one only in approved public sources (government, BOE, INE, Parliament, courts, regional governments, EU bodies, parties, official Bluesky accounts...), writes an original article in Spanish from that research, commits it and publishes the static site on GitHub Pages.

Newspaper headlines are only a tip about what happened. The system never downloads or reads newspaper articles, never sends their text to the model, and articles never cite or mention newspapers.

## How it works

```
RSS headlines ──► Editor (Claude) ──► stories ──► Researcher (Claude + tools) ──► dossier ──► Writer (Claude) ──► Markdown ──► static site
 config/feeds.yaml  picks stories that              web search / page fetch on        facts with       original article,    content/articles/   _site/
 (titles only)      official sources can confirm    approved domains + Bluesky        verified URLs    sources linked       (committed)         (GitHub Pages)
```

1. **Headlines** (`ainews/feeds.py`): reads the feeds in `config/feeds.yaml` and keeps only each entry's headline, link and date from the last 12 hours, skipping ones already used (`data/state.json`).
2. **Edit** (`ainews/editor.py`): one Claude call groups headlines about the same event and picks up to N stories that official sources can confirm. It drops exclusives, interviews, leaks, opinion and routine pieces, and stories published in the last few days.
3. **Research** (`ainews/researcher.py`): for each story Claude uses web search and page fetch restricted to the domains in `config/research.yaml`, plus a Bluesky search limited to approved accounts (`ainews/bluesky.py`). It returns a dossier of facts and literal quotes, each with its URL, or "not verified", in which case the story is dropped. Only URLs that the tools actually returned from approved sources are kept; claims without one are removed.
4. **Write** (`ainews/writer.py`): Claude writes an original article only from the dossier, attributing facts to the official source and statements to whoever made them. Drafts that name a news outlet are rejected.
5. **Photo** (`ainews/photos.py`): the article gets a real, credited photo when a properly licensed one exists, and no photo otherwise. Images are never generated. First choice: a photo signed "Pool Moncloa" on a La Moncloa page the article cites (La Moncloa's legal notice allows reuse with the source cited and says Pool Moncloa images are freely available; agency photos are skipped). Second choice: the lead image of the Spanish Wikipedia article on the story's main subject (the writer names it), only under a free Wikimedia Commons licence (public domain, CC0, CC BY, CC BY-SA), labelled as an archive image. Photos are stored as WebP (1200 px plus a 600 px thumbnail, roughly 15-60 KB each) under `content/images/YYYY/MM/`. Turn this off with `photos: false` in `config/site.yaml`. An article with no photo shows one of its section's illustrations (`static/illustrations/`, picked by the article's slug so it never changes), labelled as AI-generated and as not depicting the story. They are flat SVG drawings made by Claude with `tools/illustrations.py`: shapes and objects only, no people, text, logos or flags. To change the set, edit that script, run `python tools/illustrations.py` and review the output; deleting an SVG removes it from the rotation.
6. **Store and build** (`ainews/store.py`, `ainews/build.py`, `ainews/cards.py`): articles are saved as Markdown with YAML front matter under `content/articles/YYYY/MM/`, and Jinja2 templates render the front page, sections, articles, an RSS feed, a sitemap and an "about" page into `_site/`. The build also draws a 1200×630 headline card for every article (`ainews/cards.py`, font Source Serif 4 under the SIL Open Font License in `assets/fonts/`), used as its preview image when the link is shared. Cards are generated at build time and never committed.

Every article page states that it was written by AI without human review and links the public sources it used.

## Setup (GitHub Actions + Pages)

1. Add a repository secret `ANTHROPIC_API_KEY` (Settings → Secrets and variables → Actions).
2. Enable Pages with **Source: GitHub Actions** (Settings → Pages).
3. Merge to `master`. The `Newsroom` workflow runs every three hours. Run it by hand from the Actions tab to publish straight away (you can set how many articles), or tick **preview** to research and write without publishing: the articles and research dossiers appear in the job log.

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
python -m ainews run --preview --max-articles 1   # research and write, print, save nothing
python -m ainews run --max-articles 2
python -m ainews build && python -m http.server -d _site 8000
```

```bash
python -m pytest -q
```

## Configuration

- `config/site.yaml`: site name, sections, model (`claude-opus-5-5` by default), effort, articles per run, time windows.
- `config/feeds.yaml`: the RSS feeds used for headlines. The `category` of a feed is only a hint for the editor.
- `config/research.yaml`: the approved sources: web domains for search and fetch, and Bluesky accounts. Any Bluesky account whose handle is an approved domain (such as `policia.es`) is approved too.
- Environment overrides: `AINEWS_MODEL`, `AINEWS_MAX_ARTICLES`, `AINEWS_BASE_URL`.
- Schedule: the `cron` line in `.github/workflows/newsroom.yml`.

## Cost

Most of the cost is research: searches ($10 per 1,000) and the search results and official pages read into the context, which are written to the prompt cache and re-read on each round. An unverifiable story costs about as much as a published one, so the researcher is told to give up after two or three fruitless searches. Measured on preview runs of 2 stories (1 published): about $1.50-2 before the research budget, $0.93 after it, and $0.52 with research on Sonnet. With the defaults (up to 2 stories every 3 hours, 8 runs a day) that is roughly $4-5 a day.

Every Claude call logs its input, cache-write, cache-read and output tokens, searches, fetches and an estimated cost; each story logs its research total and each run logs `estimated cost $X`. The estimate uses the prices in `ainews/llm.py` and covers tokens and searches only. Your Console usage page is the real bill.

Settings that change the cost (`config/site.yaml`):

- `max_articles_per_run` and the `cron` schedule: the number of stories researched per day.
- `max_searches_per_story` / `max_fetches_per_story`: the budget the researcher is told about. Once it is spent (or one round is left) it is asked to deliver the dossier with what it has. The API's own `max_uses` is not a hard cap here, because searches the model runs from code (dynamic filtering) don't count toward it.
- `fetch_max_tokens`: the most text kept from each official page.
- `model` / `effort`: the editor and the writer (Opus 5.5, medium).
- `research_model` / `research_effort`: the researcher (Sonnet 5.5, high). In a side-by-side preview on the same two stories, Sonnet research cost about half as much as Opus ($0.37 vs $0.76), rejected the same unconfirmed story and produced an accurate article. Haiku 5.5 was cheaper per call but ran out of output room on the story it should have published. The workflow's run form can override both per run.

## Moving off GitHub Pages later

The pipeline doesn't depend on GitHub: `python -m ainews all --base-url https://your-domain` writes articles into `content/` and the site into `_site/`. On your own server, run that from cron (or a container) and serve `_site/` with any web server; keep `content/` and `data/state.json` on persistent storage.
