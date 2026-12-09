-- portal.0003_quotes
-- Written by hand: Django's SQLite migration rebuilds tables, D1 only needs the new columns and table.
CREATE TABLE "portal_quote" ("id" integer NOT NULL PRIMARY KEY AUTOINCREMENT, "photos" integer unsigned NOT NULL CHECK ("photos" >= 0), "price_cents" integer unsigned NOT NULL CHECK ("price_cents" >= 0), "extras_cents" integer unsigned NOT NULL CHECK ("extras_cents" >= 0), "extras_note" varchar(120) NOT NULL, "total_cents" integer unsigned NOT NULL CHECK ("total_cents" >= 0), "delivery_date" date NULL, "note" text NOT NULL, "status" varchar(20) NOT NULL, "created" datetime NOT NULL, "approved_at" datetime NULL, "approved_by_id" integer NULL REFERENCES "auth_user" ("id") DEFERRABLE INITIALLY DEFERRED, "created_by_id" integer NULL REFERENCES "auth_user" ("id") DEFERRABLE INITIALLY DEFERRED, "project_id" bigint NOT NULL REFERENCES "portal_project" ("id") DEFERRABLE INITIALLY DEFERRED);
ALTER TABLE "portal_attachment" ADD COLUMN "is_final" bool NOT NULL DEFAULT 0;
ALTER TABLE "portal_message" ADD COLUMN "kind" varchar(10) NOT NULL DEFAULT 'text';
ALTER TABLE "portal_message" ADD COLUMN "quote_id" bigint NULL REFERENCES "portal_quote" ("id") DEFERRABLE INITIALLY DEFERRED;
ALTER TABLE "portal_project" ADD COLUMN "paid_at" datetime NULL;
CREATE INDEX "portal_quote_approved_by_id_df5696b6" ON "portal_quote" ("approved_by_id");
CREATE INDEX "portal_quote_created_by_id_eefea361" ON "portal_quote" ("created_by_id");
CREATE INDEX "portal_quote_project_id_1fc00a30" ON "portal_quote" ("project_id");
CREATE INDEX "portal_message_quote_id_c6c8f9ce" ON "portal_message" ("quote_id");
INSERT INTO django_migrations (app, name, applied) VALUES ('portal', '0003_quotes', datetime('now'));
