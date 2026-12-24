"""
Django settings for the Zen Edits website.

The same code runs in two places:

* Cloudflare Workers (the live site): database in D1, uploaded files in R2,
  settings and secrets from wrangler.jsonc and `wrangler secret put`.
* A normal computer or server: SQLite (or DATABASE_URL), files on disk,
  settings from environment variables or a .env file next to manage.py.
"""
import os
import re
from pathlib import Path

SRC_DIR = Path(__file__).resolve().parent.parent  # .../src
BASE_DIR = SRC_DIR.parent  # repository root

try:  # Only importable inside the Cloudflare Workers runtime.
    import workers  # type: ignore  # noqa: F401

    ON_CLOUDFLARE = True
except ImportError:
    ON_CLOUDFLARE = False

# On Cloudflare, Django is started once at deploy time and kept in a memory snapshot (see
# config/boot.py). While that happens this flag is set: settings take their defaults instead of
# reading the Worker's variables and secrets, which are read again on the first real request.
SNAPSHOT = os.environ.get("ZEN_EDITS_SNAPSHOT") == "1"


def load_env_file(path):
    """Tiny .env reader so we don't need an extra package."""
    if not path.exists():
        return
    for line in path.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


if not ON_CLOUDFLARE:
    load_env_file(BASE_DIR / ".env")


def setting(name, default=""):
    """Read a setting from Cloudflare vars/secrets, or from the environment."""
    if SNAPSHOT:
        return default
    if ON_CLOUDFLARE:
        from workers import env  # fetched each time, so no reference to it is kept in memory

        value = getattr(env, name, None)
        return default if value is None else str(value)
    return os.environ.get(name, default)


def setting_bool(name, default=False):
    return setting(name, str(default)).lower() in ("1", "true", "yes", "on")


def setting_list(name, default=""):
    return [item.strip() for item in setting(name, default).split(",") if item.strip()]


DEBUG = setting_bool("DEBUG", not ON_CLOUDFLARE)
SECRET_KEY = setting("DJANGO_SECRET_KEY") or setting("SECRET_KEY")
if not SECRET_KEY:
    if ON_CLOUDFLARE and not DEBUG and not SNAPSHOT:
        from django.core.exceptions import ImproperlyConfigured

        raise ImproperlyConfigured("Set the DJANGO_SECRET_KEY secret on the Worker.")
    SECRET_KEY = "dev-only-change-me-zen-edits"
ALLOWED_HOSTS = setting_list("ALLOWED_HOSTS", "*" if ON_CLOUDFLARE else "localhost,127.0.0.1")
CSRF_TRUSTED_ORIGINS = setting_list(
    "CSRF_TRUSTED_ORIGINS", "https://*.workers.dev" if ON_CLOUDFLARE else ""
)

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "studio",  # before staticfiles: its collectstatic also writes public/_headers
    "django.contrib.staticfiles",
    "django.contrib.sitemaps",
    "portal",
    "hq",
]

MIDDLEWARE = [
    "studio.middleware.ServerTiming",
    "studio.middleware.CanonicalHost",
    "studio.agents.MarkdownForAgents",
    "django.middleware.security.SecurityMiddleware",
    "studio.middleware.AnonymousPageCache",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]
if not ON_CLOUDFLARE:
    # On Cloudflare, static files are served by Workers Static Assets instead.
    MIDDLEWARE.insert(3, "whitenoise.middleware.WhiteNoiseMiddleware")  # right after SecurityMiddleware
    if setting_bool("GZIP_PAGES", False):
        # Cloudflare compresses pages at the edge; this does the same for local speed tests.
        MIDDLEWARE.insert(0, "django.middleware.gzip.GZipMiddleware")

# Public pages for signed-out visitors are kept in memory this long (see studio/middleware.py).
PAGE_CACHE_SECONDS = int(os.environ.get("PAGE_CACHE_SECONDS", "0" if DEBUG else "300"))

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [SRC_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "studio.context_processors.studio",
                "hq.context_processors.hq_counts",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"

if ON_CLOUDFLARE:
    # D1 database, bound as "DB" in wrangler.jsonc. Schema changes are applied with
    # `wrangler d1 migrations apply`, using the SQL files in cloudflare/migrations.
    DATABASES = {"default": {"ENGINE": "studio.d1", "CLOUDFLARE_BINDING": "DB"}}
else:
    import dj_database_url

    DATABASES = {
        "default": dj_database_url.config(
            default=f"sqlite:///{BASE_DIR / 'db.sqlite3'}",
            conn_max_age=600,
        )
    }

# Same hash format as Django's default, but also works on Cloudflare Workers.
PASSWORD_HASHERS = ["studio.hashers.CompatPBKDF2PasswordHasher"]

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = "en-us"
TIME_ZONE = "Asia/Dhaka"
USE_I18N = True
USE_TZ = True

# Static files: source files in src/static, collected into public/static.
# Cloudflare serves public/ directly; elsewhere WhiteNoise serves it.
STATIC_URL = "/static/"
STATICFILES_DIRS = [SRC_DIR / "static"]
STATIC_ROOT = BASE_DIR / "public" / "static"

MEDIA_URL = "/media/"
MEDIA_ROOT = BASE_DIR / "media"

if ON_CLOUDFLARE:
    STORAGES = {
        "default": {
            "BACKEND": "studio.storage.R2MediaStorage",
            "OPTIONS": {"binding": "MEDIA", "location": "media", "allow_overwrite": False},
        },
        "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
    }
else:
    STORAGES = {
        "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
        "staticfiles": {
            "BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"
            if DEBUG
            else "whitenoise.storage.CompressedManifestStaticFilesStorage"
        },
    }

# Uploaded files are served by Django (studio.views.media), so customers' test
# photos can be kept private to logged-in staff.
SERVE_MEDIA = True

# Free-test uploads. A Cloudflare Worker has 128 MB of memory, so keep files small
# there and ask for a link for anything bigger.
TRIAL_MAX_FILES = 3
TRIAL_MAX_FILE_MB = int(setting("TRIAL_MAX_FILE_MB", "8" if ON_CLOUDFLARE else "25"))
DATA_UPLOAD_MAX_MEMORY_SIZE = 10 * 1024 * 1024
FILE_UPLOAD_MAX_MEMORY_SIZE = (TRIAL_MAX_FILE_MB * TRIAL_MAX_FILES + 2) * 1024 * 1024

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# Print errors (with tracebacks) to the console, so they show up in
# Cloudflare's Workers Logs (Observability) and in server logs.
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": {"console": {"class": "logging.StreamHandler"}},
    "loggers": {"django.request": {"handlers": ["console"], "level": "ERROR", "propagate": False}},
}

# Email. Free-test requests and contact messages are always saved in the admin.
# To send email, set the Amazon SES keys (an IAM user allowed only ses:SendEmail and
# ses:SendRawEmail), or RESEND_API_KEY, or the SMTP EMAIL_* settings (normal servers only).
AWS_SES_ACCESS_KEY_ID = setting("AWS_SES_ACCESS_KEY_ID")
AWS_SES_SECRET_ACCESS_KEY = setting("AWS_SES_SECRET_ACCESS_KEY")
AWS_SES_REGION = setting("AWS_SES_REGION", "us-east-1")
AWS_SES_CONFIGURATION_SET = setting("AWS_SES_CONFIGURATION_SET")
# The SNS topic SES reports bounces and spam complaints to; it posts to /hq/ses-events/.
AWS_SES_EVENTS_TOPIC = setting("AWS_SES_EVENTS_TOPIC", "arn:aws:sns:us-east-1:827304067458:zenedits-ses-events")
RESEND_API_KEY = setting("RESEND_API_KEY")
if AWS_SES_ACCESS_KEY_ID and AWS_SES_SECRET_ACCESS_KEY:
    EMAIL_BACKEND = "studio.email.SESEmailBackend"
elif RESEND_API_KEY:
    EMAIL_BACKEND = "studio.email.ResendEmailBackend"
elif ON_CLOUDFLARE or DEBUG:
    EMAIL_BACKEND = "django.core.mail.backends.console.EmailBackend"
else:
    EMAIL_BACKEND = "django.core.mail.backends.smtp.EmailBackend"
EMAIL_HOST = setting("EMAIL_HOST")
EMAIL_PORT = int(setting("EMAIL_PORT", "587"))
EMAIL_HOST_USER = setting("EMAIL_HOST_USER")
EMAIL_HOST_PASSWORD = setting("EMAIL_HOST_PASSWORD")
EMAIL_USE_TLS = setting_bool("EMAIL_USE_TLS", True)
DEFAULT_FROM_EMAIL = setting("DEFAULT_FROM_EMAIL", "Zen Edits <hello@zenedits.com>")

# Client accounts. Clients sign up with email and password, or with Google.
LOGIN_URL = "portal:login"
LOGIN_REDIRECT_URL = "portal:home"
LOGOUT_REDIRECT_URL = "studio:home"
# "Sign in with Google": create an OAuth client at console.cloud.google.com.
# The Google button only shows once both are set.
GOOGLE_CLIENT_ID = setting("GOOGLE_CLIENT_ID")
GOOGLE_CLIENT_SECRET = setting("GOOGLE_CLIENT_SECRET")

# Project files. With an R2 API token, browsers upload straight to R2 and files of
# any size are stored byte for byte. Without one, files go through the site and
# are limited to PORTAL_DIRECT_MAX_MB each.
R2_ACCOUNT_ID = setting("R2_ACCOUNT_ID")
R2_ACCESS_KEY_ID = setting("R2_ACCESS_KEY_ID")
R2_SECRET_ACCESS_KEY = setting("R2_SECRET_ACCESS_KEY")
R2_BUCKET = setting("R2_BUCKET", "kromapost-media")
# R2Storage keeps files under "media/", so direct uploads use the same prefix.
R2_KEY_PREFIX = "media/" if ON_CLOUDFLARE else ""
PORTAL_MAX_FILE_MB = int(setting("PORTAL_MAX_FILE_MB", "4096"))
PORTAL_DIRECT_MAX_MB = int(setting("PORTAL_DIRECT_MAX_MB", "8" if ON_CLOUDFLARE else "100"))

# Email marketing (HQ > Campaigns). Sent from a subdomain, so complaints about newsletters never
# touch the reputation of zenedits.com itself (password resets, invoices, chat notices).
# Replies go to STUDIO["email"].
MARKETING_FROM_EMAIL = setting("MARKETING_FROM_EMAIL", "Zen Edits <hello@news.zenedits.com>")

# One-time admin setup: open /setup/<ADMIN_SETUP_TOKEN>/ to create the first
# admin user. The page switches itself off once an admin exists.
ADMIN_SETUP_TOKEN = setting("ADMIN_SETUP_TOKEN")

# Studio details used across the site (footer, contact page, emails).
STUDIO = {
    "name": setting("STUDIO_NAME", "Zen Edits"),
    "email": setting("STUDIO_EMAIL", "hello@zenedits.com"),
    "whatsapp": setting("STUDIO_WHATSAPP"),  # digits only, e.g. 8801XXXXXXXXX
    "location": setting("STUDIO_LOCATION", "Savar, Dhaka, Bangladesh"),
    "legal_entity": setting("STUDIO_LEGAL_ENTITY", "Edumi"),
    # The business address on Edumi's trade licence: the postal address every email's footer must carry.
    "postal_address": setting("STUDIO_POSTAL_ADDRESS", "Meghna, Bahadurpur, Pangsha, Rajbari 7721, Bangladesh"),
    # How big the team is and how much it can take on: shown on the site and in the structured data.
    "team_size": setting("STUDIO_TEAM_SIZE", "50+"),
    "daily_capacity": setting("STUDIO_DAILY_CAPACITY", "1,000"),
    # The owner's name and phone, shown in the footer, About and Contact pages. Payment providers
    # (Payoneer) check that the website shows the same name and phone as the account holder's.
    "owner": setting("STUDIO_OWNER", "Md. Munna Mia"),
    "phone": setting("STUDIO_PHONE", "+880 1923-513404"),
    "site_url": setting("SITE_URL", "https://zenedits.com"),
    # The studio's own social profiles: linked in the footer and Contact page, and listed for search
    # engines (schema.org sameAs) so they connect the brand name to this site.
    "facebook": setting("STUDIO_FACEBOOK", "https://www.facebook.com/profile.php?id=61597518784462"),
    "instagram": setting("STUDIO_INSTAGRAM", "https://www.instagram.com/zeneditsretouch/"),
    "linkedin": setting("STUDIO_LINKEDIN", "https://www.linkedin.com/company/zen-edits/"),
}

# IndexNow (Bing, Yandex and others). Public by design: served at /<key>.txt for search engines to check.
INDEXNOW_KEY = setting("INDEXNOW_KEY", "36578dc23f726355f26f2d9f0a7e8fa4")

# Other addresses of this site that should send visitors (and Google) to SITE_URL's host, keeping
# the path. www.<host> always does. The Worker's preview addresses are left alone.
REDIRECT_HOSTS = [h.strip().lower() for h in setting("REDIRECT_HOSTS", "kromapost.smmahib.workers.dev").split(",") if h.strip()]
STUDIO["social"] = [(label, STUDIO[key]) for key, label in (("facebook", "Facebook"), ("instagram", "Instagram"), ("linkedin", "LinkedIn")) if STUDIO[key]]
STUDIO["phone_link"] = "+" + re.sub(r"\D", "", STUDIO["phone"]) if STUDIO["phone"] else ""

if not DEBUG:
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    # Browsers remember to use https for zenedits.com (and www) for a year.
    SECURE_HSTS_SECONDS = int(setting("SECURE_HSTS_SECONDS", str(60 * 60 * 24 * 365)))
    if not ON_CLOUDFLARE:
        SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
        SECURE_SSL_REDIRECT = setting_bool("SECURE_SSL_REDIRECT", True)
