# Zen Edits website

Website for Zen Edits (formerly Kroma Post), a product photo retouching studio. Built with Django 5.2 (LTS), with no CSS or JavaScript framework.

Look and speed, in short:

- Colors and type live at the top of `src/static/css/site.css`: a six-color wheel (one color per service, set in the admin as each service's color), the pen-path blue for buttons and links, and Mona Sans (self-hosted in `src/static/fonts`, wide for headings).
- The portal and HQ load `app.css` on top of `site.css`.
- CSS, JS and the font are linked with `?v=<hash of their contents>`; `cloudflare/_headers` (copied into the published assets by `collectstatic`) lets browsers keep them for 30 days. `collectstatic` also writes the hash to `src/studio/asset_version.txt`, because the Worker can't read those files itself.
- Pages for signed-out visitors are kept in memory for 5 minutes (`PAGE_CACHE_SECONDS`, see `studio/middleware.py`), and browsers may reuse them for a minute. Saving a service, photo pair, FAQ or team member in the admin clears them.
- Django starts at deploy time, inside the memory snapshot Cloudflare keeps of the Worker (`src/config/boot.py`), so a new copy of the Worker doesn't spend seconds starting up before it answers. The Worker's variables and secrets are read on each copy's first request instead.
- Every response has a `Server-Timing` header (how long Django took, which request this was on that copy of the Worker), visible in the browser's developer tools.
- Chrome loads a page while the pointer rests on its link (speculation rules in `base.html` and `app_base.html`).
- Demo photos from Unsplash are requested at the size they're shown (`img_w` and `img_srcset` in `studio/templatetags/studio_tags.py`).

It runs on **Cloudflare Workers** (Python), with the database in **D1** and uploaded photos in **R2**. The same code also runs on a normal server or your computer with SQLite or PostgreSQL.

## Pages

| Page | URL |
| --- | --- |
| Home (interactive before/after, time-zone clocks) | `/` |
| Services and one page per service | `/services/`, `/services/<slug>/` |
| Our work (before/after gallery with filters) | `/work/` |
| How we work | `/how-we-work/` |
| Pricing | `/pricing/` |
| About | `/about/` |
| FAQ | `/faq/` |
| Send 3 photos free (form with uploads) | `/free-test/` |
| Contact | `/contact/` |
| Privacy, terms, refunds | `/privacy/`, `/terms/`, `/refunds/` |
| Admin | `/admin/` |

Services, before/after pairs, FAQs and team members are all edited in the admin, so you don't have to touch code to change them. Free-test requests (with the uploaded photos) and contact messages arrive in the admin and by email.

## Project layout

```
src/                  Django code (config/, studio/, templates/, static/) and entry.py for Cloudflare
cloudflare/migrations SQL that sets up the D1 database
wrangler.jsonc        Cloudflare settings: D1, R2, public settings
pyproject.toml        Python packages for the Worker
.github/workflows     Runs the tests on every push
```

## Run it on your computer

```bash
python -m venv venv
source venv/bin/activate          # Windows: venv\Scripts\activate
pip install -r requirements-server.txt
cp .env.example .env              # then edit .env
python manage.py migrate
python manage.py seed_studio      # adds services, FAQs, team and demo before/after pairs
python manage.py createsuperuser
python manage.py runserver
```

Open http://127.0.0.1:8000 and the admin at http://127.0.0.1:8000/admin/.

`seed_studio` is safe to run again; it updates rows instead of duplicating them.

## Before you go live

1. **Add your own before/after photos.** Admin > Portfolio items > Add. Upload the original as "Before image" and the edited one as "After image". The demo pairs (stock photos marked "Sample image") disappear from the site automatically as soon as you add one real pair. Tick "Featured" on the pair you want in the home page hero.
2. **Team.** Admin > Team members: add the retoucher's name and real photos of both of you.
3. **Check the promises** on the site and change any you can't keep: 24-hour turnaround (12 hours rush), free revisions, files deleted after 30 days, NDA, working hours (Sunday to Thursday, 9 am to 6 pm). The working hours used by the home page clock are `data-work-start` and `data-work-end` in `templates/studio/home.html`.
4. **Policies.** `/privacy/`, `/terms/` and `/refunds/` are a starting draft. Have them reviewed before launch.
5. **Email.** Fill the `EMAIL_*` values in `.env` so requests reach your inbox.
6. **Domain and email address.** Set `STUDIO_EMAIL`, `SITE_URL` and `STUDIO_WHATSAPP` in `.env`.

## Deploying to Cloudflare (the live site)

Deploys are done by **Cloudflare Workers Builds**: the Worker is connected to this GitHub repo in the Cloudflare dashboard, and every push to the production branch builds and deploys it.

One-time setup (already done: D1 database `kromapost` with the tables from `cloudflare/migrations/0001_schema.sql`, and R2 bucket `kromapost-media`):

1. Cloudflare dashboard > Workers & Pages > Create application > Import a repository > `Mdmunnaa/photo-agency`.
2. Project name: `kromapost` (must match `name` in `wrangler.jsonc`).
3. Build command: `pip install uv && uv sync && uv run python manage.py collectstatic --noinput`
4. Deploy command: `uv run pywrangler deploy`
5. After the first build: Worker > Settings > Variables and Secrets > add secrets `DJANGO_SECRET_KEY` and `ADMIN_SETUP_TOKEN` (long random strings). Optional: `RESEND_API_KEY`.
6. Open `https://kromapost.<your-subdomain>.workers.dev/setup/<ADMIN_SETUP_TOKEN>/` once. It creates the admin account and loads the starting content (services, FAQs, team, demo pairs). Then delete the `ADMIN_SETUP_TOKEN` secret; without it the page doesn't exist.

   Forgot the admin password later? Set `ADMIN_SETUP_TOKEN` again (any new long random string), open the same link with that value, and add a new admin account. From the admin you can then reset the old account's password (Users > the account > "this form" under Password) or delete it. Delete the secret again afterwards.

Python Workers running Django need the Workers Paid plan.

Changing a model later:

```bash
python manage.py makemigrations studio
python manage.py export_d1_sql --app studio --migration 0002   # writes cloudflare/migrations/000N_*.sql
npx wrangler d1 migrations apply kromapost --remote             # apply it to the live database
git commit -am "..." && git push                               # Cloudflare deploys the new code
```

Run the Worker on your computer: `npm install && uv sync && npm run dev` (uses a local copy of D1; apply migrations first with `npx wrangler d1 migrations apply kromapost --local`). Put local settings in `.dev.vars`, e.g. `DEBUG=True`.

Email on Cloudflare: SMTP doesn't work inside Workers, so set `RESEND_API_KEY` (resend.com) to get requests by email. Without it, requests are still saved in the admin.

## Deploying to a normal server (DigitalOcean or PythonAnywhere)

Set these in `.env` on the server:

```
DEBUG=False
SECRET_KEY=<long random string>
ALLOWED_HOSTS=zenedits.com,www.zenedits.com
CSRF_TRUSTED_ORIGINS=https://zenedits.com,https://www.zenedits.com
DATABASE_URL=postgres://user:password@localhost:5432/kromapost
```

Then:

```bash
pip install -r requirements-server.txt
python manage.py migrate
python manage.py collectstatic --noinput
python manage.py seed_studio
gunicorn config.wsgi:application --chdir src   # PythonAnywhere: point its WSGI file at src/config/wsgi.py
```

Static files are served by WhiteNoise. Uploaded files are served by Django at `/media/`; customers' free-test photos there are only visible to logged-in staff.

## Brand and domain

The studio is **Zen Edits** (it started as Kroma Post). The logo is an enso, the zen brush circle, drawn as a pen path with its anchor and handle: `templates/partials/logo_mark.html` beside the name, `templates/partials/mark.html` as the square app icon (chat avatar), `static/img/favicon.svg`, and the same shapes in `portal/pdf.py` for invoices. The name, email and site address come from `STUDIO_NAME`, `STUDIO_EMAIL` and `SITE_URL` in `wrangler.jsonc`.

The Worker, the D1 database and the R2 bucket keep their old `kromapost` names: renaming them would change the workers.dev address and the bindings for no visible gain. To move the site to zenedits.com once the domain is bought:

1. Add zenedits.com to the same Cloudflare account (buying it through Cloudflare Registrar does this).
2. Workers & Pages > kromapost > Settings > Domains & Routes: add `zenedits.com` and `www.zenedits.com` as custom domains.
3. Google sign-in: add `https://zenedits.com/account/google/callback/` to the OAuth client's redirect URIs.
4. Resend: verify the zenedits.com domain so emails can come from hello@zenedits.com.

## Where the code runs

`wrangler.jsonc` sets `placement.region` so the Worker runs next to the D1 database (its primary copy is in Atlanta), not next to each visitor. A signed-in page makes 10 to 20 queries; run near a visitor in Bangladesh, each would cross the ocean (about 250 ms each). Next to the database they take a few milliseconds, so the page costs one trip instead of twenty. Static files are still served from the location nearest the visitor. If the database ever moves, change the region to match.

## Client accounts, HQ and email marketing

- **Deliveries** in HQ lists the work that hasn't gone back to the client, soonest deadline first, with a live "hours left" count and overdue rows marked. A project's deadline is set from its approved quote's delivery date (end of that day, Dhaka time) or 24 hours after a free test comes in, and staff can change it on that page or in the project. The sidebar shows how many are overdue or due within a day.
- **Free test** at `/free-test/` is one page: the photo, what to do with it, and (for new visitors) name, email and password. Sending it creates the account and the free-test project, then uploads the photo at full quality straight into it. Every "Try 1 photo free" button leads there.
- **Clients** sign up at `/account/signup/` (email and password, or Google) and get a portal at `/portal/`: one chat per project, with files in both directions.
- **HQ** at `/hq/` is for staff accounts: project chats, free tests, website messages, clients, contacts and campaigns. Site content is still edited in `/admin/`.
- **Chat speed.** Pages load the newest 50 messages and fetch older ones on scroll. The chat polls every 3 seconds while a conversation is active, slower when it's quiet, and not at all in a hidden tab; when nothing changed the server answers from the project row alone. Photos the browser can read get a small preview (made in the browser, about 720 px) so the chat never loads full-size originals; the original file is stored untouched next to it.
- **Files are never changed.** With R2 API keys set, browsers upload straight to R2 (any size) and downloads are the original object. Without them, files go through the Worker and are limited to `PORTAL_DIRECT_MAX_MB` (8 MB on Cloudflare).
- **Campaigns** go to contacts who opted in or were imported. Every email has an unsubscribe link and one-click unsubscribe headers.

Secrets to add to the Worker (Settings > Variables and Secrets, type Secret):

| Name | What for |
| --- | --- |
| `RESEND_API_KEY` | Campaigns, chat notifications, password resets. Verify your domain in Resend first. |
| `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET` | "Continue with Google". Redirect URI: `https://<your-domain>/account/google/callback/` |
| `R2_ACCESS_KEY_ID`, `R2_SECRET_ACCESS_KEY` | Direct uploads and downloads. Create an R2 API token with Object Read & Write on `kromapost-media`. |

The R2 bucket also needs a CORS rule so browsers can upload to it:

```json
[{"AllowedOrigins": ["https://kromapost.smmahib.workers.dev", "https://zenedits.com", "https://www.zenedits.com"],
  "AllowedMethods": ["PUT", "GET", "HEAD"], "AllowedHeaders": ["content-type"], "ExposeHeaders": ["ETag"], "MaxAgeSeconds": 3600}]
```

## Payments

Payments are asked for and tracked in the project chat; the money itself goes through Payoneer (card and PayPal) or a bank transfer. Paddle and similar checkouts don't accept human services such as photo editing.

1. **Set up once** in HQ > Payments > Payment settings: a Payoneer payment link, the bank transfer details (shown only to signed-in clients on their own projects), a note, and the default advance for new quotes.
2. **Quote with an advance** (none, 25%, 50% or 100%). When the client approves, a payment request for the advance appears in the chat and they get an email.
3. **The client pays** with the link or by bank transfer, then presses "I've paid" with a reference. Staff get an email, and the request shows in HQ > Payments under "To confirm".
4. **Staff mark it as received** after checking Payoneer or the bank. Ask for the balance with "Request payment" (it fills in what's left). When the full quote total is received, the final files unlock by themselves. "Mark paid in full" in the side panel still unlocks them by hand.

A request can carry its own link (for example a Payoneer request for that exact amount) instead of the saved one.

Every request has a PDF: an **invoice** (with how to pay, and a clickable card/PayPal link) while it's open, and a **receipt** marked PAID once it's confirmed. Clients open it from the payment card; it's attached to the payment request email and to the "received" email. The business details printed on it (legal name, address, trade license) come from Payment settings. The PDF is written by `portal/pdf.py` without any library, so the Worker stays small.

## Tests

```bash
python manage.py test
```
