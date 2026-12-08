# Kroma Post website

Website for Kroma Post, a product photo retouching studio. Built with Django 5.2 (LTS) and Bootstrap 5.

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
.github/workflows     Automatic deploy to Cloudflare on every push to main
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

Every push to `main` runs `.github/workflows/deploy.yml`, which runs the tests, collects static files, applies new D1 migrations and deploys the Worker.

One-time setup:

1. Cloudflare plan: Python Workers running Django need the **Workers Paid** plan ($5/month).
2. D1 database `kromapost` and R2 bucket `kromapost-media` (already created; the database ID is in `wrangler.jsonc`).
3. Create a Cloudflare API token (My Profile > API Tokens > Create Token > "Edit Cloudflare Workers" template, then add **Account > D1 > Edit**).
4. In GitHub (Settings > Secrets and variables > Actions) add `CLOUDFLARE_API_TOKEN`, `DJANGO_SECRET_KEY` and `ADMIN_SETUP_TOKEN`. Optional: `CLOUDFLARE_ACCOUNT_ID`, `RESEND_API_KEY`.
5. Merge to `main` (or run the workflow from the Actions tab).
6. Open `https://<your-worker-url>/setup/<ADMIN_SETUP_TOKEN>/` once to create the admin account. The page switches itself off afterwards.

Changing a model later:

```bash
python manage.py makemigrations studio
python manage.py export_d1_sql --app studio --migration 0002   # writes cloudflare/migrations/000N_*.sql
git commit -am "..." && git push                               # the workflow applies it to D1
```

Run the Worker on your computer: `npm install && uv sync && npm run dev` (uses a local copy of D1; apply migrations first with `npx wrangler d1 migrations apply kromapost --local`). Put local settings in `.dev.vars`, e.g. `DEBUG=True`.

Email on Cloudflare: SMTP doesn't work inside Workers, so set `RESEND_API_KEY` (resend.com) to get requests by email. Without it, requests are still saved in the admin.

## Deploying to a normal server (DigitalOcean or PythonAnywhere)

Set these in `.env` on the server:

```
DEBUG=False
SECRET_KEY=<long random string>
ALLOWED_HOSTS=kromapost.com,www.kromapost.com
CSRF_TRUSTED_ORIGINS=https://kromapost.com,https://www.kromapost.com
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

## Payments

Not built yet. Note that Paddle's rules say it isn't a fit for businesses whose main offer is human services such as design, so check with Paddle before building on it. Invoicing through Payoneer or bank transfer works today.

## Tests

```bash
python manage.py test
```
