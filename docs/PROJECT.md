# Project notes

This file lets anyone pick up NoticIAs without the conversations it was built in. It says where the project stands, what is waiting on the owner, what was decided and why, the ideas not done yet, and the history. The other docs explain how each part works: [README](../README.md), [ARCHITECTURE.md](ARCHITECTURE.md), [OPERATIONS.md](OPERATIONS.md), [DESK.md](DESK.md) and [SOCIAL.md](SOCIAL.md). Agents working in the repository also follow [CLAUDE.md](../CLAUDE.md), which requires keeping this file current.

Last updated: 21 December 2026, with pull request #16.

- [Where things stand](#where-things-stand)
- [Waiting on the owner](#waiting-on-the-owner)
- [Decisions and why](#decisions-and-why)
- [Ideas not done yet](#ideas-not-done-yet)
- [History](#history)
- [Picking it up again](#picking-it-up-again)

## Where things stand

- **Site:** https://jacagi.github.io/ai-news/ shows only the "Próximamente" page, because `launched: false` is set in `config/site.yaml`. Nothing has been published on the site or posted to social networks.
- **Engine: off.** The `Newsroom` workflow has no schedule, and no desk scheduled task exists. So no articles are written unless someone starts a run. A push to `master` only rebuilds and redeploys the holding page.
- **Content:** `content/` holds no articles. The first version rewrote newspaper articles, and its two articles were deleted when research moved to official sources. `data/state.json` remembers a few headlines from test runs.
- **Code:** complete for:
  - both ways of writing: API mode, and desk mode with the Desk gate;
  - photos, headline cards and section illustrations;
  - Facebook and X posting, and the watchdog;
  - AI labels, corrections and the legal page;
  - the pre-launch mode and the lorem ipsum sample site.
- **Tests:** 132, run on every pull request.
- **Tried for real:**
  - API-mode previews on GitHub (stories picked, researched and written, nothing published);
  - the desk checks against a real La Moncloa page;
  - deploying the holding page.
- **Not yet tried for real:**
  - a desk session from start to finish, and the Desk gate on a real desk pull request (the gate can't start yet: see below);
  - posting to Facebook and X;
  - the watchdog workflow.

## Waiting on the owner

These steps need the owner's GitHub or other accounts. A Claude session can't do them, and from a session it can't even read most of these settings. Status as of 21 December 2026:

| What | Where | Status | How |
|---|---|---|---|
| Allow the Desk gate's trigger | GitHub: Settings → Actions → Policies | Not done: the gate still failed to start on 21 December (pull request #16) | [DESK.md](DESK.md#turning-it-on), step 2 |
| Add the watchdog workflow | `.github/workflows/watchdog.yml` | Not added | [OPERATIONS.md](OPERATIONS.md#alerts) |
| Check the `newsroom` environment: `master` only, `ANTHROPIC_API_KEY` in it, no repository-level copy | GitHub: Settings → Environments, and Secrets and variables | Unknown. Runs use the environment, so it exists; its branch rule and where the key is couldn't be checked from a session | [OPERATIONS.md](OPERATIONS.md#secrets) |
| Publisher name and contact email | `config/site.yaml`, `publisher` | Blank on purpose until launch. Use an address made for the site, not a personal one | [OPERATIONS.md](OPERATIONS.md#corrections) |
| Facebook Page and X account | Meta and X developer sites, then GitHub secrets | Not set up | [SOCIAL.md](SOCIAL.md) |
| Analytics (optional) | GoatCounter, then `config/site.yaml` | Off | [OPERATIONS.md](OPERATIONS.md#analytics) |
| Check that the Claude plan's terms allow scheduled sessions to run an automated publishing site | The plan's terms | Open question, raised before desk mode was built | |

Then launch with the checklist in [OPERATIONS.md](OPERATIONS.md#launch).

## Decisions and why

### Platform

- **Python and a static site, on GitHub Actions and GitHub Pages.** It is free for a public repository and simple to run. Moving elsewhere later is possible ([OPERATIONS.md](OPERATIONS.md#moving-off-github-pages)).
- **The repository is public,** which keeps Pages and Actions minutes free. As a result, anyone can read `content/` on GitHub, and a login isn't possible, because private Pages sites need GitHub Enterprise Cloud. That is why there is a pre-launch mode instead of a password.
- **A Spanish site about Spain.** Code, comments and docs are in English.

### Newspapers and sources

- **Newspapers forbid using their articles to produce AI texts,** so their headlines are only a tip about what is happening:
  - nothing downloads or reads newspaper articles, and their text never reaches a model;
  - articles never name or credit a newspaper.
- **Research uses only approved public sources:** the domains in `config/research.yaml` (government, BOE, INE, Parliament, courts, regional governments, EU bodies, parties, Wikipedia and others) and approved Bluesky accounts. The code keeps only sources that the research tools actually returned.
- **The trade-off:** a story that the official sources haven't published yet is dropped. In the first preview, a court sentence was dropped because it wasn't on poderjudicial.es yet.

### Models and cost (API mode)

- **Opus 5.5 picks and writes the stories; Sonnet 5.5 researches them.** Previews measured these costs per run ([OPERATIONS.md](OPERATIONS.md#cost)):
  - Opus for everything: about $1.50–2, and $0.93 with the research budget;
  - Sonnet for research: $0.52–0.59. On the same stories it made the same choices and got every figure right, with a little less detail;
  - Haiku for research: $0.35, but it published nothing because its answer hit the output limit.
- **The research budget, the early wrap-up and prompt caching** came in after the first runs used far more searches than the limit allowed.
- **Cheaper models from other providers were considered and rejected.** They would save perhaps $2–3 a day. But Anthropic's search and page-reading tools are what keep research inside the approved domains, and that guarantee would have to be rebuilt.
- **Volume:** API mode was set to 2 stories every 3 hours, about $4–5 a day. GitHub never fired that schedule while it was set, so it was removed. API mode now runs only when someone starts it.

### Desk mode

- **Claude Code sessions write the articles, using the owner's Claude plan instead of API billing.** Each session writes 1 story, with at most 2 a day (`desk_articles_per_run`, `desk_daily_limit`).
- **The rules the model must not break live where it can't change them:**
  - `desk publish` checks each draft;
  - the Desk gate on GitHub runs `master`'s code, checks the pull request again and publishes it;
  - the session can only push a `claude/` branch;
  - `.claude/settings.json` limits the session's commands, and its web access to the approved sources;
  - the keys are in the `newsroom` environment, which only `master` can use.
- **Review mode comes first.** Articles wait for the owner's `publicar` label. Setting `DESK_AUTOPUBLISH` lets them publish on their own once they can be trusted.
- **Scheduled tasks run at most once an hour,** so the idea of a run every 10 minutes isn't possible. An hourly task that stops at once when there's nothing new is under [Ideas](#ideas-not-done-yet): today every run reads a large brief.
- **The Desk gate uses `pull_request_target`,** so its workflow and code come from `master`, never from the pull request. Since 2 December 2026, GitHub blocks that trigger in public repositories by default. The fix is to allow it for that one workflow file ([DESK.md](DESK.md#turning-it-on)).

### Images

- **No AI-generated photos.** A realistic generated image of a news event, or of a real minister, is a fabricated news photo, even with a label.
- **Real, credited photos:** Pool Moncloa photos from cited La Moncloa pages, or freely licensed images from Wikimedia Commons.
- **Otherwise, a section illustration:**
  - flat SVG drawn once by Claude (`tools/illustrations.py`), and reviewed and approved by the owner;
  - no people, text, logos or flags;
  - labelled as made by AI and as not showing the story.
- **A headline card** (1200×630) for every article, for previews on social networks.

### Name and look

- **NoticIAs.** The logo reads "Noticias" with "ia" in red. Where colour isn't possible, it is written "NoticIAs".
- **A classic newspaper look:** serif headlines and red details.

### Social networks

- **Facebook Page and X only, for now.**
  - Facebook is free.
  - X charges per post, and much more for a post with a link (reported at about $0.20 each in December 2026). So X gets only the top story of a run: at most 2 posts a day, at least 6 hours apart.
  - X uses OAuth 2.0, because X disabled the older sign-in method for new apps.
- **Left for later:** Bluesky, Telegram and Mastodon.

### Legal and readers

- **AI label.** The EU AI Act (Article 50(4), applying since 2 August 2026) requires AI-generated news text to say so. Each article says so in four places: under its summary, on its card, in RSS and in social posts. The label also says whether a person reviewed the article.
- **Corrections and rectifications.** Ley Orgánica 2/1984 is still in force: a rectification must be sent within 7 days of publication, and published within 3 days of receipt. A bill to replace it (121/000083) went to Parliament in January 2026; check its status before launch.
- **The contact is blank until launch,** by the owner's choice.
- **Analytics are optional:** GoatCounter, which sets no cookies. GitHub Pages logs visitors' IP addresses, and the privacy section of the legal page says so.

### Pre-launch and design checks

- **`launched: false`** shows only a holding page and posts nothing. `build --full` builds the real site on your computer.
- **A lorem ipsum sample site** (`tools/sample_site.py`) checks the design with plenty of articles. It never writes to `content/`.

## Ideas not done yet

Roughly in order of value:

1. **Cheap hourly desk runs.** Group the headlines in code, offer only new stories that 3 or more outlets cover, and end the session at once when there are none. This is needed before running desk mode every hour; until then, run it every 2–3 hours.
2. **Flag figures found in no source.** The quotation check covers quotations only. A number that appears in no page read during research could be flagged the same way.
3. **Front-page layout.** The 7 section blocks sit in a 3-column grid, which leaves the last one ("Ciencia y Tecnología") alone on its row. The sample site shows it.
4. **Share buttons** under each article: plain links to WhatsApp, Telegram, X, Facebook, Bluesky and email, loading no code from those networks.
5. **More networks:** Bluesky first (free, easy, and already a research source), then Telegram or Mastodon.
6. **Push notifications** when a run publishes or fails. For now, the watchdog's GitHub issue covers failures.
7. **Breaking news within minutes:** a cheap watcher that spots a story many outlets are covering and starts a run. This was deferred because it adds more moving parts.
8. **Maintenance later:**
   - GitHub Pages sites are limited to 1 GB, so in a few years old photos will need pruning;
   - moving off GitHub Pages ([OPERATIONS.md](OPERATIONS.md#moving-off-github-pages)).

## History

Every change went through a pull request from a `claude/` branch, merged when the owner asked.

| Pull request | Merged | What it did |
|---|---|---|
| [#1](https://github.com/jacagi/ai-news/pull/1) | 15 Dec 2026 | First version: RSS feeds, Claude writing articles, static site on GitHub Pages. |
| [#2](https://github.com/jacagi/ai-news/pull/2) | 15 Dec 2026 | Slugs built from the whole headline, never cut mid-word. |
| [#3](https://github.com/jacagi/ai-news/pull/3) | 15 Dec 2026 | Headlines became tips only. Research moved to approved public sources and Bluesky, and newspapers are no longer named or credited. |
| [#4](https://github.com/jacagi/ai-news/pull/4) | 15 Dec 2026 | Lower research cost: search budget, early wrap-up, prompt caching, cost logging. |
| [#5](https://github.com/jacagi/ai-news/pull/5) | 15 Dec 2026 | Sonnet 5.5 for research; cleaner source titles. |
| [#6](https://github.com/jacagi/ai-news/pull/6) | 15 Dec 2026 | 2 stories every 3 hours in API mode. |
| [#7](https://github.com/jacagi/ai-news/pull/7) | 15 Dec 2026 | Headline cards, credited official photos, streamed API requests. |
| [#8](https://github.com/jacagi/ai-news/pull/8) | 15 Dec 2026 | Section illustrations for articles without a photo. |
| [#9](https://github.com/jacagi/ai-news/pull/9) | 16 Dec 2026 | Renamed to NoticIAs; documentation rewritten. |
| [#10](https://github.com/jacagi/ai-news/pull/10) | 16 Dec 2026 | Desk mode (Claude Code sessions); Facebook and X posting. Removed the API-mode schedule. |
| [#11](https://github.com/jacagi/ai-news/pull/11) | 17 Dec 2026 | Desk must-haves: the session's permissions file, the Desk gate, secrets only `master` can use. A Claude cloud environment, `ai-news`, was also created for the repository. |
| [#12](https://github.com/jacagi/ai-news/pull/12) | 17 Dec 2026 | Quotations checked word for word against the sources; the watchdog's alerts. |
| [#13](https://github.com/jacagi/ai-news/pull/13) | 17 Dec 2026 | AI labels, corrections, the legal page, optional analytics; the pre-launch mode. |
| [#14](https://github.com/jacagi/ai-news/pull/14) | 17 Dec 2026 | The lorem ipsum sample site. |
| [#15](https://github.com/jacagi/ai-news/pull/15) | 20 Dec 2026 | Docs: allow the Desk gate's trigger, which GitHub now blocks by default. |
| [#16](https://github.com/jacagi/ai-news/pull/16) | 21 Dec 2026 | These project notes, and `CLAUDE.md` with the instructions for agents, including the rule to keep the docs current. |

## Picking it up again

1. Read this file, then the [README](../README.md).
2. On your computer: follow the README's Quick start and Development sections. Run the tests with `python -m pytest -q`, and see the design with `python tools/sample_site.py`.
3. With Claude Code: open a session on this repository. In the cloud, use the `ai-news` environment, whose setup script installs the Python packages. Claude reads [CLAUDE.md](../CLAUDE.md) on its own, and that file points here. Ask it to continue with an item from [Waiting on the owner](#waiting-on-the-owner) or [Ideas](#ideas-not-done-yet).
4. Before going public, follow the launch checklist in [OPERATIONS.md](OPERATIONS.md#launch).
