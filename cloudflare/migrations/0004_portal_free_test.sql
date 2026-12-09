-- portal.0002_free_test
-- Written by hand: Django's SQLite migration rebuilds the table, D1 only needs the new column.
ALTER TABLE "portal_project" ADD COLUMN "is_free_test" bool NOT NULL DEFAULT 0;
INSERT INTO django_migrations (app, name, applied) VALUES ('portal', '0002_free_test', datetime('now'));
