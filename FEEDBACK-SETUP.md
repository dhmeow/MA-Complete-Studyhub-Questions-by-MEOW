# Homepage feedback — setup

The feedback form on the homepage posts to `/api/feedback` (`api/feedback.js`,
a Vercel Node function). The function validates the input, rate limits, verifies
the Cloudflare Turnstile token with `siteverify`, then sends the report through
EmailJS. There is no email field anywhere: submissions are anonymous, and the
recipient is fixed inside the EmailJS template, never chosen by the visitor.

Files:

- `api/feedback.js` — endpoint (validation, rate limit, Turnstile check, EmailJS send)
- `build.py` — form markup, styles and browser script (rebuilt into `index.html`, `site/index.html`)

## 1. EmailJS

1. Sign in at <https://dashboard.emailjs.com/>.
2. **Email Services → Add New Service** and connect the mailbox that should send
   the mail. Copy the **Service ID**.
3. **Email Templates → New Template**.
   - **To Email**: `tealskyblueur@proton.me` — this is the only place the
     recipient is configured, and visitors cannot edit it.
   - **Subject**: `[ACCA MA feedback] {{issue_type}} — {{chapter}}`
   - **Content**, using these variables:

     ```
     Issue type: {{issue_type}}
     Chapter:    {{chapter}}
     Question:   {{question}}
     Sent at:    {{submitted_at}}

     {{description}}

     Page: {{page_url}}
     ```

   - Copy the **Template ID**.
4. **Account → General → API Keys**: copy the **Public Key** and create/copy the
   **Private Key** (the private key is what lets the server call EmailJS; it must
   stay server-side only).

Available template variables: `{{issue_type}}`, `{{chapter}}`,
`{{chapter_number}}`, `{{question}}` (e.g. `Q12`, or `not specified`),
`{{question_number}}`, `{{description}}`, `{{submitted_at}}` (e.g.
`06 Dec 2026 10:56 UTC`), `{{submitted_at_iso}}`, `{{page_url}}`.

## 2. Cloudflare Turnstile

1. Cloudflare dashboard → **Turnstile** → **Add widget**.
2. Hostnames: `accameow.vercel.app` (and any preview/custom domains you use).
   Add `localhost` if you want to test locally.
3. Widget mode: **Managed**. Copy the **Site Key** and **Secret Key**.

## 3. Vercel environment variables

Project → **Settings → Environment Variables** (Production and Preview), then
redeploy:

| Name | Value |
| --- | --- |
| `TURNSTILE_SITE_KEY` | Turnstile site key (public) |
| `TURNSTILE_SECRET_KEY` | Turnstile secret key |
| `EMAILJS_SERVICE_ID` | from EmailJS |
| `EMAILJS_TEMPLATE_ID` | from EmailJS |
| `EMAILJS_PUBLIC_KEY` | from EmailJS |
| `EMAILJS_PRIVATE_KEY` | from EmailJS |

Until these are set, `GET /api/feedback` reports `configured: false`, the form
shows "The form is not connected yet" and its button stays disabled. The
"Prefer to email directly?" link under the form always works without any keys,
because it is a plain `mailto:` link to the same inbox.

## 4. Verify

1. Open the homepage, fill the form, tick the Turnstile widget, send.
2. The page should show a green confirmation and the message should arrive at
   `tealskyblueur@proton.me` with issue type, chapter, description and timestamp.
3. `curl -s https://accameow.vercel.app/api/feedback` should return
   `{"ok":true,"configured":true,"siteKey":"..."}` once configured.

## Guards

- Issue type must be one of the four options; chapter must be 1–26; question
  number is optional but, when given, must be a whole number 1–99; description
  must be 10–2000 characters; request bodies over 16 KB are rejected.
- Turnstile tokens are single-use and verified server-side; failures are refused.
- Rate limit: 3 reports per IP per 10 minutes, plus 60 per warm instance per hour.
  The counters are in memory, so they reset on cold starts (basic protection).
- No `Access-Control-Allow-Origin` is returned, so other sites cannot post to the
  endpoint from a browser.
