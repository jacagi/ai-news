# Operations

## Launch

Until launch, `launched: false` in `config/site.yaml` keeps the site private in practice:

- every address of the site shows a single "Próximamente" page, which asks search engines not to index it;
- nothing is posted to Facebook or X;
- articles are still written and saved in `content/` when you run the newsroom.

To see the design filled with lorem ipsum articles, run `python tools/sample_site.py` and open `_sample/site/index.html` in a browser (the articles stay in `_sample/`, apart from the real ones). To see the whole real site before launch, build it on your computer:

```bash
python -m ainews build --full --base-url http://localhost:8000
```

```bash
python -m http.server -d _site 8000
```

**Why not a password?** GitHub Pages can't ask for one: private Pages sites need GitHub Enterprise Cloud. A password typed into a web page would hide the site only from people who don't read its source. Besides, the repository is public, so anyone can read the articles in `content/` on GitHub. To hide those as well, the repository would have to be private. On a free GitHub plan, Pages then stops working (it needs GitHub Pro), and Actions minutes are no longer free.

**Checklist for launch day:**

1. Set the contact for the legal page: `publisher` in `config/site.yaml` ([Corrections](#corrections)).
2. Make sure the secrets are in the `newsroom` environment ([Secrets](#secrets)) and the watchdog is installed ([Alerts](#alerts)).
3. Optional: social accounts, with their profile text and X's automated label ([SOCIAL.md](SOCIAL.md)), and analytics ([Analytics](#analytics)).
4. Build the whole site locally (above) and read it once.
5. Set `launched: true` and push to `master`. The next build publishes the site. Only articles from the last 24 hours (Facebook) or 8 hours (X) are posted, so the archive doesn't flood the networks.
6. Start the engine: a schedule in the `Newsroom` workflow, or a desk scheduled task ([DESK.md](DESK.md#turning-it-on); desk mode first needs the Desk gate's trigger allowed). Then set `alerts.max_quiet_hours`.

What else is still open is listed in [PROJECT.md](PROJECT.md#waiting-on-the-owner).

## Cost

Measured on preview runs of 2 stories (1 published):

| Setup | Run cost |
|---|---|
| Opus for everything, before the research budget | about $1.50–2 |
| Opus for everything, with the research budget | $0.93 |
| Sonnet research, Opus editor and writer (current) | $0.52–0.59 |
| Haiku research | $0.35, but it published nothing (its answer hit the output limit) |

Running the API workflow with up to 2 stories every 3 hours (8 runs a day) costs roughly **$4–5 a day**; the workflow has no schedule now, so the API is only billed for runs you start. Desk mode ([DESK.md](DESK.md)) is not billed per use: it counts against the Claude plan's usage limits. Most of the cost is research: web searches ($10 per 1,000) and the search results and pages read into the context. An unverifiable story costs about as much as a published one.

Each run's log ends with `estimated cost $X`, and each story logs its research total. The estimate covers tokens and searches with the prices in `ainews/llm.py`. The Anthropic Console usage page is the real bill.

To spend less on the API: lower `max_articles_per_run`, run less often, or lower `max_searches_per_story` / `max_fetches_per_story`.

X charges per post (more for posts with a link); with `x_daily_limit: 2` that is at most about 60 posts a month. Facebook posting is free.

## Secrets

All keys live in a GitHub **environment** called `newsroom` that only `master` may use. A workflow started from any other branch, including one a desk session pushes, can't read them.

To set it up (once):

1. Settings → Environments → **New environment**, name `newsroom`. (If a run already created it, open it instead.)
2. **Deployment branches and tags** → *Selected branches and tags* → add the branch `master`.
3. **Environment secrets** → add `ANTHROPIC_API_KEY` and, when you set up social posting, the secrets in [SOCIAL.md](SOCIAL.md).
4. Settings → Secrets and variables → Actions → delete the repository-level `ANTHROPIC_API_KEY`, so only the environment holds it.

Consequence: API-mode runs (including previews) work only from `master`.

## Monitoring a run

In **Actions → Newsroom**, open a run and the `update` job's **Write new articles** step. Useful lines:

- `Editor selected N stories` and one line per story.
- `Not verified (…)`: the reason a story was dropped.
- `Research '…': R rounds, S searches, F fetches, ~$X`.
- `Dossier for '…'`: the research notes the writer received.
- `Draft quotes words that aren't in the sources, rewriting: …`: a quotation wasn't word for word in a page or post read during research, so the writer got one more try; `… still quotes … skipping` means the story was dropped.
- `Photo for '…': URL (credit)`.
- `Run: N of M stories published, estimated cost $X`.

A **preview** run shows all of this and prints the finished articles, without publishing or saving state.

For desk mode, open the session started by the scheduled task on claude.ai/code: its last message lists what was published and skipped, and `desk publish` prints the reasons for any rejected draft.

Desk pull requests show the Desk gate's verdict as a comment; a rejected one also fails the `Desk gate` run, which GitHub emails you about.

The `social` job logs `Facebook: posted …`, `X: posted …`, `Not posting … yet: the page is not online`, or why a network was skipped.

## Alerts

The **watchdog** (`python -m ainews watchdog`, [ainews/watchdog.py](../ainews/watchdog.py)) looks for what needs a person:

- the newest finished `Newsroom` run on `master` failed (writing, build, deploy or social posting);
- a desk pull request has waited `review_wait_hours` (12) for the `publicar` label;
- no new article for `max_quiet_hours` (0 = off; set it once the engine runs, for example 12 for desk mode at two articles a day);
- posting to Facebook or X fails: `data/social.json` keeps each network's last error until a post works.

With `--issue` it keeps one issue, **Alertas de NoticIAs** (label `alerta`): it opens it mentioning you, so GitHub notifies you by email or in the app, comments when a new problem appears (not again for the same one), and closes it when everything is fine. The settings are under `alerts:` in `config/site.yaml`.

It runs from a workflow that you add yourself, since Claude sessions can't edit `.github/` in this repository. On GitHub: **Add file → Create new file**, name it `.github/workflows/watchdog.yml`, paste this and commit to `master`:

```yaml
name: Watchdog

# Opens an issue when NoticIAs needs attention and closes it when all is well (ainews/watchdog.py).
on:
  schedule:
    - cron: "41 */3 * * *"   # every 3 hours
  workflow_dispatch:

permissions:
  actions: read
  contents: read
  issues: write
  pull-requests: read

jobs:
  watch:
    runs-on: ubuntu-latest
    timeout-minutes: 10
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with:
          python-version: "3.12"
          cache: pip
      - run: pip install -r requirements.txt
      - run: python -m ainews watchdog --issue
        env:
          GH_TOKEN: ${{ github.token }}
```

Then **Actions → Watchdog → Run workflow** once to try it. Without problems it does nothing. It costs no API calls: the repository is public, so the Actions minutes are free.

## Corrections

The legal page, `/aviso-legal/` (`templates/legal.html`, linked from every page's footer and from each article), tells readers who publishes the site, how to report an error, how to use the right of rectification and what data is collected. Every article says, under its summary, that AI wrote it.

**Set the contact first**, in `config/site.yaml`:

```yaml
publisher:
  name: "…"     # person or organisation responsible for the site
  email: "…"    # where readers write
```

Both are public: use an address made for the site, not a personal one. Without an email, the page can't say where to write, and each build logs `No publisher email`. Under data protection law, the name you give answers for the emails people send.

**A reader reports an error.** If it is wrong, fix the text in the article's file and add a note:

```bash
python -m ainews correct https://jacagi.github.io/ai-news/2026/12/17/titular/ "Una versión anterior de esta noticia atribuía la cifra al INE; procede del Ministerio de Trabajo."
```

The note shows at the top of the article with its date, the article's date line says "Corregida", and the legal page lists it. Commit to `master`; the push rebuilds the site. (On GitHub's website you can also edit the file and add the `corrections:` entry by hand, in the format the command writes.)

**A rectification request.** Under [Ley Orgánica 2/1984](https://www.boe.es/eli/es/lo/1984/03/26/2/con), a person or organisation a story refers to may send a written rectification of facts they consider inexact and harmful, within seven calendar days of publication. If it meets the requirements, the site must publish it in full, without comment, with similar prominence, **within three days of receiving it**. Check who sends it, the article and the text, then:

```bash
python -m ainews correct https://jacagi.github.io/ai-news/2026/12/17/titular/ "Texto remitido, palabra por palabra." --rectification "Nombre o entidad"
```

The text is published as sent, at the top of the article, after a neutral line naming the sender and the law. Separate paragraphs with a blank line; don't edit the text or add comments to it. If you decline a request (late, not about facts, not from someone the story refers to), tell the sender why: they can take it to court, so ask a lawyer when a request is disputed.

A bill to replace the 1984 law, with longer deadlines, went to Parliament in January 2026 (initiative 121/000083). If it becomes law, update the deadlines in `templates/legal.html`.

**Who reviewed what.** Articles a person approved with the `publicar` label say so ("revisada por una persona"); the gate adds `reviewed: true` to them when it publishes. All other articles say they were published without human review.

## Analytics

Off by default. To count visits without cookies, use [GoatCounter](https://www.goatcounter.com/), an open-source service, free and donation-supported:

1. Sign up at goatcounter.com. The code you choose becomes the address: `noticias` for `noticias.goatcounter.com`.
2. Set it in `config/site.yaml`:

   ```yaml
   analytics:
     goatcounter: "noticias"
   ```

3. Push. Every page then loads GoatCounter's script, and the privacy section of the legal page describes it.

GoatCounter sets no cookies and keeps only aggregate counts (pages, referring sites, browsers, screen sizes, countries). The site adds no consent banner for it: GoatCounter's view is that none is needed, and the Spanish data protection agency's guide on audience measurement (January 2024) exempts measurement of this kind under conditions, as long as the privacy information describes it. That is a legal judgment; if you'd rather be strict, leave analytics off. Your own visits count too unless you block the script in your browser.

## Troubleshooting

**Scheduled API runs don't start.** The workflow has no schedule unless you add one. If you do: GitHub runs `schedule` workflows only from the default branch, can delay them under load, and pauses them after 60 days without repository activity. Check **Actions → Newsroom** for runs with the event "schedule".

**A desk session published but the site didn't change.** Check that the merge into `master` happened (the session's last message, and the commits on `master`) and that a `Newsroom` run with the event "push" followed.

**Every pull request shows a failed `Desk gate` run ("Startup failure").** Since 2 December 2026 GitHub blocks `pull_request_target`, the gate's trigger, in public repositories unless an Actions policy allows it. Until it is allowed, the gate never starts, so desk pull requests are never checked or published. To allow it for the gate only, see [DESK.md](DESK.md#turning-it-on), step 2. Once it is allowed, other pull requests show the gate as skipped.

**A desk pull request was rejected.** Its comment lists every problem. Common ones: a source outside the approved list, a link that no longer loads, the daily limit, or a change outside `content/` and `data/state.json`. Nothing was published; the session's next run starts again from `master`.

**A desk pull request is waiting.** Review mode: add the label `publicar` to publish it or close it to drop it. If the branch got new commits after you added it, add it again. Set the variable `DESK_AUTOPUBLISH` to `true` to stop waiting for the label.

**A story was dropped for a quotation, or `desk publish` rejects one.** Every quotation of three or more words («», “” or "") in the headline, summary or body must appear word for word in a cited page or post (case, accents and punctuation aside; `…` or `[…]` may stand for left-out words). PDFs can't be checked, so they can't back a quotation. Report the statement without quotation marks, or quote the source exactly.

**Social posts fail.** The watchdog's issue names the network and its error. See the troubleshooting notes in [SOCIAL.md](SOCIAL.md): Facebook Page tokens stop working after a password change; an X refresh token that has been revoked needs `python -m ainews social x-login` again.

**A run fails at "Configure Pages".** Pages must be enabled with **Source: GitHub Actions**.

**Authentication errors.** The `ANTHROPIC_API_KEY` secret is missing or invalid. These errors stop the run on purpose, since every story would fail.

**No articles published.** Common reasons: no new headlines in the time window, every story unverified, or a draft rejected (too short, named an outlet, no valid source). The log names the reason for each story.

**An article has no photo.** Normal when no cited La Moncloa page has a Pool Moncloa photo and Wikipedia has no freely licensed image of the subject. The article shows its section illustration instead.

## Maintenance

**Removing an article.** Delete its file in `content/articles/…` (and its photo in `content/images/…` if no other article uses it), then push to `master`. The site rebuilds without it.

**Correcting an article.** Edit the Markdown file, add a note with `python -m ainews correct` ([Corrections](#corrections)) and push. Changing the title doesn't change the URL. To give it a new slug, run `python -m ainews.reslug`, which keeps the old URL as a redirect.

**Changing sources.** Edit `config/research.yaml`. Domains also cover their subdomains.

**Changing the illustrations.** Edit `tools/illustrations.py`, run `python tools/illustrations.py`, review the SVGs in `static/illustrations/`, and commit. Deleting an SVG removes it from the rotation.

**State.** `data/state.json` lists the headlines already used, kept for `state_retention_days`. Deleting it only means old headlines may be offered to the editor again. `data/social.json` lists what has been posted (30 days); deleting it could repost articles from the last 24 hours.

**Disk space.** Photos are about 50 KB per article (full size plus thumbnail), roughly 250–350 MB a year if every article has one. GitHub Pages sites are limited to 1 GB, so in a few years old photos will need pruning or moving to other storage.

## Moving off GitHub Pages

Nothing depends on GitHub. On any server:

```bash
python -m ainews all --base-url https://your-domain
```

Run that from cron (or a container) with `ANTHROPIC_API_KEY` set, serve `_site/` with any web server, and keep `content/` and `data/` on persistent storage. Add `python -m ainews social --base-url https://your-domain` after the build to post.
