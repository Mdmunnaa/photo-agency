"""
Write the SQL files that set up the Cloudflare D1 database.

Cloudflare doesn't run `manage.py migrate`. Instead, D1 applies plain SQL files from
cloudflare/migrations with `npx wrangler d1 migrations apply kromapost --remote`.

    # First time: full schema plus the starting content
    python manage.py export_d1_sql --initial

    # After you change a model and run makemigrations, e.g. studio/0002_packages.py:
    python manage.py export_d1_sql --app studio --migration 0002
"""
import os
import re
import sqlite3
import subprocess
import sys
import tempfile
from pathlib import Path

from django.conf import settings
from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError

OUT_DIR = Path(settings.BASE_DIR) / "cloudflare" / "migrations"
# Starting content, in an order that respects foreign keys.
CONTENT_TABLES = ("studio_service", "studio_portfolioitem", "studio_faq", "studio_teammember")
# Django bookkeeping rows that other rows point at go first.
FIRST_TABLES = ("django_migrations", "django_content_type", "auth_permission")


def clean(sql):
    """D1 runs each file in its own transaction and blocks sqlite_* tables."""
    lines = []
    for line in sql.splitlines():
        stripped = line.strip().upper()
        if stripped in ("BEGIN;", "COMMIT;", "BEGIN TRANSACTION;") or stripped.startswith("PRAGMA"):
            continue
        if "SQLITE_SEQUENCE" in stripped:
            continue
        lines.append(line)
    return "\n".join(lines).strip() + "\n"


def next_number():
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    numbers = [int(m.group(1)) for p in OUT_DIR.glob("*.sql") if (m := re.match(r"(\d+)_", p.name))]
    return max(numbers, default=0) + 1


class Command(BaseCommand):
    help = "Export SQL migrations for Cloudflare D1."

    def add_arguments(self, parser):
        parser.add_argument("--initial", action="store_true", help="Full schema and starting content.")
        parser.add_argument("--app", help="App label for a single new migration, e.g. studio.")
        parser.add_argument("--migration", help="Migration number, e.g. 0002.")
        parser.add_argument("--name", default="", help="Short name for the output file.")

    def handle(self, *args, **opts):
        if opts["initial"]:
            return self.initial()
        if opts["app"] and opts["migration"]:
            return self.single(opts["app"], opts["migration"], opts["name"])
        raise CommandError("Use --initial, or --app and --migration.")

    def initial(self):
        if any(OUT_DIR.glob("*.sql")):
            raise CommandError(f"{OUT_DIR} already has migrations. Use --app/--migration for new changes.")
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "d1.sqlite3"
            env = {**os.environ, "DATABASE_URL": f"sqlite:///{db_path}", "DEBUG": "True"}
            manage = Path(settings.BASE_DIR) / "manage.py"
            for cmd in (["migrate", "--noinput", "-v0"], ["seed_studio"]):
                subprocess.run([sys.executable, str(manage), *cmd], env=env, check=True, stdout=subprocess.DEVNULL)

            conn = sqlite3.connect(db_path)
            tables, indexes, rows = [], [], {}
            for statement in conn.iterdump():
                upper = statement.upper()
                if upper.startswith("CREATE TABLE"):
                    tables.append(statement)
                elif upper.startswith(("CREATE INDEX", "CREATE UNIQUE INDEX")):
                    indexes.append(statement)
                elif upper.startswith("INSERT INTO"):
                    table = re.match(r'INSERT INTO "?([\w]+)"?', statement).group(1)
                    rows.setdefault(table, []).append(statement)
            conn.close()

        def ordered(names):
            return [stmt for name in names for stmt in rows.get(name, [])]

        other = sorted(t for t in rows if t not in FIRST_TABLES and t not in CONTENT_TABLES)
        schema = tables + indexes + ordered(FIRST_TABLES) + ordered(other)
        data = ordered(CONTENT_TABLES)

        OUT_DIR.mkdir(parents=True, exist_ok=True)
        (OUT_DIR / "0001_schema.sql").write_text(
            "-- Tables, indexes and Django's own bookkeeping rows.\n" + clean("\n".join(schema))
        )
        (OUT_DIR / "0002_starting_content.sql").write_text(
            "-- Services, FAQs, team and demo before/after pairs (from seed_studio).\n" + clean("\n".join(data))
        )
        self.stdout.write(self.style.SUCCESS(f"Wrote 0001_schema.sql and 0002_starting_content.sql to {OUT_DIR}"))

    def single(self, app, migration, name):
        from io import StringIO

        buf = StringIO()
        call_command("sqlmigrate", app, migration, stdout=buf)
        sql = clean(buf.getvalue())
        # Record the migration as applied, so Django's bookkeeping matches.
        from django.db.migrations.loader import MigrationLoader

        loader = MigrationLoader(None, ignore_no_migrations=True)
        full_name = loader.get_migration_by_prefix(app, migration).name
        sql += (
            "INSERT INTO django_migrations (app, name, applied) "
            f"VALUES ('{app}', '{full_name}', datetime('now'));\n"
        )
        number = next_number()
        slug = re.sub(r"[^a-z0-9]+", "_", (name or full_name).lower()).strip("_")
        path = OUT_DIR / f"{number:04d}_{slug}.sql"
        path.write_text(f"-- {app}.{full_name}\n" + sql)
        self.stdout.write(self.style.SUCCESS(f"Wrote {path}"))
