# Social networks

After each deploy from `master`, the `social` job of the `Newsroom` workflow runs `python -m ainews social`, which posts new articles:

| Network | What is posted | Cost |
|---|---|---|
| Facebook Page | Every new article: headline, summary, "Noticia redactada por IA a partir de fuentes oficiales." and the link (Facebook shows the headline card as preview) | Free |
| X | Only the top story of a run, at most 2 posts in 24 hours, at least 6 hours apart: headline, link and "(Redactada por IA)" | Pay per use. X charges per post, and more for posts with a link; check the current price in the X developer console |

Rules common to both:

- Only articles from the last 24 hours (Facebook) or 8 hours (X) are posted, so turning a network on never floods it with the archive.
- An article is posted only once its page is online.
- What has been posted is recorded in `data/social.json`, committed by the job, and so is a network's last failure, until a post works again. The watchdog opens an alert issue about it ([OPERATIONS.md](OPERATIONS.md#alerts)).
- A network whose secrets are missing is skipped, so nothing happens until you set it up.
- Nothing is posted before launch (`launched: false` in `config/site.yaml`; [OPERATIONS.md](OPERATIONS.md#launch)).

The limits are in `config/site.yaml` under `social:`. To try it without sending anything: `python -m ainews social --dry-run` (with the secrets in the environment).

## Facebook Page

You need a Facebook Page for the site, and a Meta app in development mode (no app review is needed to post to your own Page).

1. Create the Page (facebook.com → Pages → Create).
2. At developers.facebook.com, create an app (type **Business**, or "Other" → Business). Keep it in development mode.
3. Open **Tools → Graph API Explorer**. Select your app, then **Get User Access Token** with the permissions `pages_show_list`, `pages_read_engagement` and `pages_manage_posts`, and approve them for your Page.
4. Make the token long-lived: in **Tools → Access Token Debugger**, paste the token and click **Extend Access Token**.
5. Back in the Graph API Explorer, with the long-lived user token, request `me/accounts`. The response lists your Page with its `id` and an `access_token`. That Page token, obtained from a long-lived user token, does not expire.
6. In the `newsroom` environment (Settings → Environments → newsroom → Environment secrets; see [OPERATIONS.md](OPERATIONS.md#secrets)), add:
   - `FACEBOOK_PAGE_ID`: the Page `id`
   - `FACEBOOK_PAGE_TOKEN`: the Page `access_token`

The token stops working if you change your Facebook password or remove the app's access; repeat steps 3–6 then. The job log shows `Facebook post failed (...)` when that happens.

## X

New X apps must use OAuth 2.0 (OAuth 1.0a is disabled for new apps and is being retired). OAuth 2.0 access tokens last two hours, so the job keeps a refresh token instead: X may hand back a new one on each use, which the job stores in `data/x_token.enc`, encrypted with a key only GitHub knows.

1. Create the X account for the site, and a developer account at console.x.com (or developer.x.com) with it. Add credit for pay-per-use.
2. Create a project and an app. In the app's **User authentication settings**:
   - App permissions: **Read and write**
   - Type of App: **Web App, Automated App or Bot** (confidential client)
   - Callback URI: `http://127.0.0.1:8765/callback`
   - Website URL: the site's address
3. Copy the app's **OAuth 2.0 Client ID and Client Secret** (not the API key and secret).
4. On your computer, in a checkout of this repository, log in once as the site's X account:

   ```bash
   pip install -r requirements.txt
   ```

   ```bash
   python -m ainews social x-login
   ```

   It asks for the Client ID and Secret, opens X in the browser to authorise the app, and prints a refresh token.
5. Add these secrets to the `newsroom` environment:
   - `X_CLIENT_ID`, `X_CLIENT_SECRET`: from step 3
   - `X_REFRESH_TOKEN`: from step 4
   - `X_TOKEN_KEY`: any long random string, for example the output of `python -c "import secrets; print(secrets.token_urlsafe(32))"`. It encrypts the stored refresh token; if you change it, the job falls back to `X_REFRESH_TOKEN`.

If the job logs `X: refreshing the token failed`, the refresh token has been revoked or has expired (for example, after months without posting): repeat step 4 and update `X_REFRESH_TOKEN`. A new `X_REFRESH_TOKEN` always takes priority over the stored one.

## Saying it's automated

Both accounts should say what they are, as the site does:

- **Profile text.** Write in the bio of the X account and the description of the Facebook Page that the posts are news written by AI from official sources, for example: "Noticias de España redactadas por inteligencia artificial a partir de fuentes oficiales." Each post also says it (`(Redactada por IA)` on X, a full sentence on Facebook), and so does the headline card in the link preview.
- **X's automated label.** X's automation rules ask bot accounts to show the "Automated" label and to be linked to the person's account that runs them. Log in to X as the site's account, then go to **Settings and privacy → Your account → Account information → Automation → Managing account**. Choose your own X account and confirm with its password. The profile then shows a robot icon and "Automated by @your-account". If there is no Automation option, X hasn't offered the label to the account yet; see X's help page "About automated account labels". Menu names change from time to time.

## Turning a network off

Set `facebook: false` or `x: false` under `social:` in `config/site.yaml`, or delete its secrets.
