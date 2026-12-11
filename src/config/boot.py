"""
Starting Django on Cloudflare Workers without the long wait.

When a Python Worker is deployed, Cloudflare runs the top level of src/entry.py once and keeps a
snapshot of the memory. Every new copy of the Worker starts from that snapshot. So everything
done in prepare() (importing Django and our code, reading the URL list, compiling the templates)
is done once per deploy instead of on the first visit to every new copy of the Worker. Before
this, each new copy spent about 4 seconds getting ready while the visitor waited.

The Worker's variables and secrets are not read during the snapshot (settings use their
defaults then, see SNAPSHOT in settings.py). The first request on each copy reads them again and
puts any value that differs into Django's settings (refresh_settings below).
"""
import importlib
import os
import time

SNAPSHOT_FLAG = "ZEN_EDITS_SNAPSHOT"

# Settings that don't come from the Worker's variables, and that Django has already used to
# build things (database connections, template engine, logging). They are never replaced.
_KEEP = {
    "DATABASES", "TEMPLATES", "LOGGING", "STORAGES", "INSTALLED_APPS", "MIDDLEWARE",
    "ROOT_URLCONF", "WSGI_APPLICATION", "CACHES",
}

_app = None
_fresh = False  # settings re-read from the Worker's variables on this copy
refresh_ms = None  # how long the first request on this copy spent re-reading them


def prepare():
    """Start Django and load everything it would otherwise load on the first request.

    Runs at the top level of entry.py, so at deploy time, inside the memory snapshot.
    An error here stops the deploy, and the previous version stays live.
    """
    global _app
    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
    os.environ.setdefault("DJANGO_ALLOW_ASYNC_UNSAFE", "1")  # as django_cf sets for each request
    os.environ[SNAPSHOT_FLAG] = "1"
    try:
        _import_multiprocessing()
        from config.wsgi import application

        _app = application
        warm()
    finally:
        os.environ.pop(SNAPSHOT_FLAG, None)


def _import_multiprocessing():
    """Django's SQLite code (which the D1 backend builds on) imports multiprocessing, and that
    draws 32 random bytes at import, as a key for talking to child processes. Random numbers
    can't be drawn while Cloudflare makes the snapshot (the deploy would stop), and a Worker never
    starts child processes, so it's imported here with a key of zeros instead."""
    import sys

    if "multiprocessing.process" in sys.modules:
        return
    real = os.urandom
    os.urandom = lambda n: bytes(n)
    try:
        import multiprocessing  # noqa: F401
        import multiprocessing.process  # noqa: F401
    finally:
        os.urandom = real


def warm():
    """Load the URL list, templates and other parts the first page needs. Each step is optional."""
    steps = [_load_urls, _compile_templates, _load_request_modules, _load_translations, _load_timezone]
    for step in steps:
        try:
            step()
        except Exception as exc:  # a step that fails just leaves that work for the first request
            print(f"boot: {step.__name__} skipped: {exc!r}")


def _load_urls():
    from django.urls import get_resolver

    resolver = get_resolver()
    resolver.url_patterns  # imports config.urls and every view module
    resolver._populate()  # builds the lookup tables {% url %} uses


def _compile_templates():
    """Compile every template of the site; the template loader keeps the compiled copies."""
    from django.conf import settings
    from django.template import engines

    engine = engines["django"].engine
    root = settings.SRC_DIR / "templates"
    for path in sorted(root.rglob("*")):
        if path.suffix in (".html", ".txt", ".xml") and path.is_file():
            try:
                engine.get_template(path.relative_to(root).as_posix())
            except Exception as exc:
                print(f"boot: template {path.name} skipped: {exc!r}")
    for name in ("admin/login.html", "admin/index.html", "admin/change_list.html", "admin/change_form.html"):
        try:
            engine.get_template(name)
        except Exception:
            pass
    engine.template_context_processors  # imports studio and hq context processors


def _load_request_modules():
    """Modules Django imports while answering its first requests.

    Not django_cf.storage (R2): it takes a JavaScript object at import (js.Uint8Array), and the
    snapshot should hold Python only. It loads on the first file request instead.
    """
    from django.conf import settings
    from django.contrib.auth import load_backend
    from django.utils.module_loading import import_string

    for path in settings.AUTHENTICATION_BACKENDS:
        load_backend(path)
    import_string(settings.MESSAGE_STORAGE)
    for name in (
        "django.contrib.auth.backends",
        "django.contrib.messages.storage.fallback",
        "django.contrib.sessions.serializers",
        "django.core.signing",
        "django.core.mail",
        "django.core.mail.backends.console",
        "django.template.response",
        "django.views.defaults",
        "django.views.csrf",
        "django.http.multipartparser",
        "django.core.files.uploadhandler",
        "django.core.paginator",
        "django.db.models.sql.compiler",
        "django.conf.locale.en.formats",
        "django.contrib.admin.views.decorators",
        "studio.email",
        "studio.r2",
        "studio.hashers",
        "studio.d1.sql",
        "portal.pdf",
        "portal.google",
    ):
        try:
            importlib.import_module(name)
        except ImportError:
            pass


def _load_translations():
    from django.conf import settings
    from django.utils import translation

    from django.utils import formats

    translation.activate(settings.LANGUAGE_CODE)
    translation.gettext("Home")
    for name in ("DATE_FORMAT", "DATETIME_FORMAT", "TIME_FORMAT", "DATE_INPUT_FORMATS", "DATETIME_INPUT_FORMATS"):
        formats.get_format(name)
    translation.deactivate()


def _load_timezone():
    from django.utils import timezone

    timezone.get_default_timezone()


def refresh_settings():
    """Read config/settings.py again, now with the Worker's variables and secrets, and copy every
    value that differs from the snapshot's into Django's settings. Returns the changed names."""
    from django.conf import settings

    module = importlib.import_module(os.environ.get("DJANGO_SETTINGS_MODULE", "config.settings"))
    before = {name: getattr(module, name) for name in dir(module) if name.isupper()}
    os.environ.pop(SNAPSHOT_FLAG, None)
    module = importlib.reload(module)  # raises if a required secret is missing
    changed = []
    for name in dir(module):
        if not name.isupper() or name in _KEEP:
            continue
        value = getattr(module, name)
        if name not in before or before[name] != value:
            setattr(settings, name, value)
            changed.append(name)
    if "DEBUG" in changed:  # the template engine was built with the old DEBUG value
        from django.template import engines

        engines._engines = {}
        engines.__dict__.pop("templates", None)
    return changed


def application():
    """The Django WSGI app. On the first request of each Worker copy, settings are re-read first."""
    global _app, _fresh, refresh_ms
    if not _fresh:
        start = time.perf_counter()
        if _app is None:  # prepare() didn't run (it always should): start Django the slow way
            os.environ.pop(SNAPSHOT_FLAG, None)
            from config.wsgi import application as app

            _app = app
        else:
            refresh_settings()
        _fresh = True
        refresh_ms = (time.perf_counter() - start) * 1000
    return _app


def settings_fresh():
    """True once this copy has re-read its settings (None when not running through this module)."""
    return _fresh if _app is not None else None
