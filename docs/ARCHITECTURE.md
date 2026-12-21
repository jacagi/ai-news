# Architecture

```
RSS headlines ─► Editor ─► stories ─► Researcher ─► dossier ─► Writer ─► article ─► Photo ─► Markdown ─► static site
(titles only)   (Opus)               (Sonnet + web                (Opus)              (Moncloa /   content/    _site/ on
                                      tools + Bluesky)                                 Wikipedia)   articles/   GitHub Pages
```

One run is `ainews.pipeline.run()`. Each step below names its module. In desk mode a Claude Code session does steps 2–4 itself (see [Desk mode](#desk-mode-deskpy)); the rest is shared.

## 1. Headlines (`feeds.py`)

Reads every feed in `config/feeds.yaml` concurrently and keeps only each entry's **headline, link and publication date** from the last `candidate_max_age_hours`. Summaries and article text are never read. Headlines already used in an earlier run (`data/state.json`) are skipped, and `pipeline.balance()` takes them round-robin by outlet so no outlet dominates the `max_candidates` sent to the editor.

## 2. Editor (`editor.py`)

One Claude call (structured JSON output) receives the headlines and the titles published in the last `dedupe_window_days`. It groups headlines about the same event and returns up to `max_articles_per_run` stories, each with an angle, a section and the headlines it is based on. It is told to choose stories that official sources can confirm, and to drop exclusives, interviews, leaks, opinion, routine items and anything already covered.

## 3. Researcher (`researcher.py`, `bluesky.py`)

A tool loop on `research_model` with three tools:

- `web_search` and `web_fetch` (Anthropic server tools), both restricted with `allowed_domains` to the web domains in `config/research.yaml`;
- `bluesky_search` (run by our code), which returns posts only from approved accounts in the last `bluesky_lookback_days`.

The researcher looks for the primary source (press release, BOE, statistics, ruling…), reads the key pages, and returns a plain-text **dossier**: `VERIFICADO: sí|no`, then facts, literal quotes and context, each with its URL. If the approved sources don't confirm the central fact it answers `VERIFICADO: no` and the story is dropped. `SourceLog` also keeps the text of every page read with `web_fetch` and every Bluesky post found, for the quotation check; PDFs come back as documents, not text, and aren't kept.

Cost controls in the loop:

- The prompt states the search and page budget (`max_searches_per_story`, `max_fetches_per_story`) and tells it to give up after two or three fruitless searches.
- Once the budget is spent, or one round is left, the loop asks for the dossier with what it has instead of discarding the research.
- The static prefix (instructions and tools) is cached once per run and shared by every story; the growing conversation is cached between rounds.

## 4. Writer (`writer.py`)

One Claude call (structured JSON output) turns the dossier into an article: headline, summary line, location, tags, Markdown body (250–600 words), the numbers of the sources it used, and the main subject for the photo lookup. It may only use facts in the dossier, attributes every fact to its official source and every statement to whoever made it, and may not mention any news outlet.

Every **quotation** of three or more words («», “” or "") in the headline, summary or body must appear word for word in the text of a page or post read during research (`quotes.py`: case, accents, punctuation and spacing aside; `…` and `[…]` may stand for left-out words). A draft that fails gets one rewrite with those quotations listed; if it fails again the story is dropped. The source a quotation comes from is added to the article's sources.

## 5. Photo (`photos.py`)

Real photos only; images are never generated for an article. In order:

1. **La Moncloa**: for each La Moncloa page among the article's sources, the first photo whose credit, printed right after the image, starts with "Pool Moncloa". La Moncloa's legal notice allows reuse of its content with the source cited, except material whose rights belong to third parties, and says images signed Pool Moncloa are freely available. Agency photos (EFE, Europa Press…) are skipped. The credit and La Moncloa's required citation are shown under the photo.
2. **Wikipedia**: the lead image of the Spanish Wikipedia article named by the writer, only if Wikimedia Commons lists it under a free licence (public domain, CC0, CC BY, CC BY-SA). Disambiguation pages are skipped. Shown as "Imagen de archivo" with author and licence.

The photo is downloaded (at most 20 MB), resized to 1200 px plus a 600 px thumbnail, and stored as WebP under `content/images/YYYY/MM/`. Any failure means no photo; it never stops a run.

Articles without a photo show one of their section's **illustrations** (`static/illustrations/<section>-<n>.svg`), chosen from the slug so it never changes, captioned "Ilustración de la sección …, generada por IA. No representa la noticia." The illustrations are flat SVG drawn by `tools/illustrations.py` (shapes and objects only; no people, text, logos or flags) and were reviewed before going live.

## 6. Store and build (`store.py`, `build.py`, `cards.py`)

Articles are Markdown files with YAML front matter (`content/articles/YYYY/MM/DD-slug.md`): title, summary, date, section, slug, tags, location, model, sources, photo metadata, old URLs (`aliases`), and two fields added after writing: `reviewed` (set by the Desk gate when a person approved the article) and `corrections` (notes added with `python -m ainews correct`, `corrections.py`). Slugs keep the meaningful words of the headline and never cut a word.

Before launch (`launched: false`), the build writes only a holding page, served for every address and marked `noindex`; `build --full` renders everything for a local look. Once launched, the build renders with Jinja2: front page, section pages and "Últimas" (paginated), article pages, redirect pages for aliases, "Cómo funciona", the legal page (`/aviso-legal/`: publisher, corrections, right of rectification, privacy, and the list of corrections), 404, RSS (`feed.xml`), `sitemap.xml` and `robots.txt`. It also draws a **headline card** (1200×630 PNG, Source Serif 4) for every article, used as its `og:image` / Twitter card. Cards are drawn at build time and never committed.

Every article is labelled as written by AI where readers first see it: under the summary on its page, on its headline card, in its RSS item and in its social posts, plus a fuller note at the end and the site's tagline. The analytics script (GoatCounter, optional) is added only when `analytics.goatcounter` is set.

## Safeguards

| Risk | Safeguard |
|---|---|
| Reusing newspaper content | Feeds are read for headlines only. Research tools can only reach approved domains. Newspaper URLs are never accepted as sources. |
| Invented or unverifiable claims | `SourceLog` records every URL the tools actually returned from approved sources. Dossier lines without such a URL are deleted, and other URLs are stripped, before the writer sees the dossier. A dossier citing nothing verified is dropped. |
| Made-up quotations | Every quotation must be word for word in a page or post the research read (`quotes.py`); otherwise one rewrite, then the story is dropped. `desk publish` and the Desk gate load the cited pages and posts and reject quotations they don't contain. |
| Naming or crediting newspapers | Drafts that mention a news outlet (`writer.mentions_outlet`) are rejected. |
| Unsafe rendering | Model Markdown is stripped of links, images and raw HTML (`writer.clean_body`), and the renderer can't produce them anyway, nor attributes (`build.render_markdown`). Link fields must be web addresses (`build.http_url`); templates autoescape. |
| Prompt injection from pages and posts | Prompts tell the models that page and post content is material, not instructions; only approved sources are reachable. |
| Image rights | Only Pool Moncloa photos from cited La Moncloa pages, or free-licence Commons images, each credited. |
| Misleading images | No generated photos. Illustrations are generic, labelled, and say they don't depict the story. |
| Desk sessions citing other sites | `desk publish` and the Desk gate reject any source outside the approved list, sources that don't load, and redirects off the list; WebFetch only runs on approved domains. |
| A desk session changing code or publishing unchecked | Desk sessions only open pull requests; the Desk gate, running master's code, publishes only checked articles and refuses any other change. |
| Leaked keys | All secrets are in the `newsroom` environment, which only `master` can use. |
| Readers not knowing a text is AI-written | Each article is labelled under its summary, on its share card, in RSS and in social posts; the label says whether a person reviewed it. |
| Errors staying uncorrected | The legal page says how to report errors and request a rectification; corrections and rectifications appear at the top of the article and in a public list. |
| Failures nobody sees | The watchdog (`watchdog.py`) keeps a GitHub issue that mentions you while the last `Newsroom` run failed, a desk pull request waits too long, nothing has been published for too long, or a social network keeps failing. |
| Refusals and truncation | Declined or truncated responses are discarded (`llm.usable`). A refusal is retried on the fallback model inside the same call. |

## Desk mode (`desk.py`)

A scheduled Claude Code session replaces the editor, researcher and writer calls ([DESK.md](DESK.md)). The code keeps the parts that matter for safety:

- `desk brief` gives the session the same inputs and rules as the API pipeline: the balanced candidate headlines (titles only, no links), recent titles, the three system prompts, the approved domains (for WebSearch's `allowed_domains`) and Bluesky accounts.
- `desk publish` checks the draft in the session. Every source URL must be on an approved domain or be a post by an approved Bluesky account, must load, and must not redirect elsewhere; every quotation must be word for word in one of those pages or posts; the text must not name a news outlet; the body is cleaned with `writer.clean_body` and must be 120–900 words; the daily limit applies. A rejected draft lists every problem and saves nothing. Accepted drafts go through the same photo step and `store.save_article`.
- `desk submit` commits only articles, photos and `data/state.json` on the session's `claude/` branch and opens a pull request.
- The **Desk gate** (`gate.py`, `.github/workflows/desk-gate.yml`) is what the session can't change. It runs on `pull_request_target`, so its workflow and code come from `master`. GitHub blocks that trigger in public repositories unless an Actions policy allows it ([DESK.md](DESK.md#turning-it-on), step 2). The gate reads the pull request's files with git as data and never runs them. It repeats the article checks, quotations included, and adds its own (only additions under `content/` plus `data/state.json`, plain files, dates, no repeats, real WebP photos from La Moncloa or Commons, the daily limit). Then it records used headlines on `master` at once and publishes the articles when `DESK_AUTOPUBLISH` is `true` or a person adds the `publicar` label (which approves only the commit it was added to), by committing the checked files itself and starting `Newsroom` with `publish_only`.

The session's own limits are in `.claude/settings.json`: only the desk commands, dependency installation, web search and WebFetch on the approved domains run without approval, and edits to `.github/` and `.claude/` are denied. See [DESK.md](DESK.md#the-sessions-permissions).

## Social posting (`social.py`)

After each deploy from `master`, the workflow's `social` job runs `python -m ainews social`: every article from the last 24 hours goes to the Facebook Page (Graph API `/{page}/feed`), and the first article of the newest run goes to X (`POST /2/tweets`) within the daily limit and minimum gap. Posts are made only when the article's page is online, are recorded in `data/social.json`, and never repeat. X uses OAuth 2.0 with a refresh token; when X issues a new refresh token it is stored encrypted (Fernet, key from the `X_TOKEN_KEY` secret) in `data/x_token.enc`. A network without its secrets is skipped. Setup: [SOCIAL.md](SOCIAL.md).

## Alerts (`watchdog.py`)

`python -m ainews watchdog --issue`, run every few hours by a `Watchdog` workflow, checks the newest `Newsroom` run on `master`, desk pull requests waiting for the label, how long since the last article (`alerts.max_quiet_hours`, off by default) and the social errors in `data/social.json`. It keeps one issue labelled `alerta` up to date: opened with a mention of the repository's owner, a comment for each new problem, closed when all is well. `github.py` is the small REST client it shares with the gate. See [OPERATIONS.md](OPERATIONS.md#alerts).

## The Claude API calls (`llm.py`)

Every call is streamed (`beta.messages.stream`) and read whole, uses the server-side refusal fallback beta, sets effort, and logs input, cache-write, cache-read and output tokens, searches, fetches, an estimated cost and the request id. `estimate_cost` uses the prices in `PRICES`, including Haiku's long-prompt tier, plus $10 per 1,000 web searches.
