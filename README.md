# Kroma Post website

Website for Kroma Post, a product photo retouching studio. Built with Django 5.2 (LTS) and Bootstrap 5.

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

## Run it on your computer

```bash
python -m venv venv
source venv/bin/activate          # Windows: venv\Scripts\activate
pip install -r requirements.txt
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

## Deploying (DigitalOcean or PythonAnywhere)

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
pip install -r requirements.txt
python manage.py migrate
python manage.py collectstatic --noinput
python manage.py seed_studio
gunicorn config.wsgi:application    # PythonAnywhere: point its WSGI file at config.wsgi
```

Static files are served by WhiteNoise. Uploaded files (`/media/`) must be served by your web server (Nginx on DigitalOcean, or a static files mapping for `/media/` on PythonAnywhere).

## Payments

Not built yet. Note that Paddle's rules say it isn't a fit for businesses whose main offer is human services such as design, so check with Paddle before building on it. Invoicing through Payoneer or bank transfer works today.

## Tests

```bash
python manage.py test
```
