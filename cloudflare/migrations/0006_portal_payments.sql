-- portal.0004_payments
-- Written by hand: Django's SQLite migration rebuilds tables, D1 only needs the new columns and tables.
CREATE TABLE "portal_paymentsettings" ("id" integer NOT NULL PRIMARY KEY AUTOINCREMENT, "card_link" varchar(500) NOT NULL, "bank_details" text NOT NULL, "instructions" text NOT NULL, "default_advance" smallint unsigned NOT NULL CHECK ("default_advance" >= 0), "updated" datetime NOT NULL);
CREATE TABLE "portal_payment" ("id" integer NOT NULL PRIMARY KEY AUTOINCREMENT, "kind" varchar(10) NOT NULL, "amount_cents" integer unsigned NOT NULL CHECK ("amount_cents" >= 0), "note" varchar(200) NOT NULL, "pay_link" varchar(500) NOT NULL, "status" varchar(12) NOT NULL, "method" varchar(10) NOT NULL, "reference" varchar(120) NOT NULL, "created" datetime NOT NULL, "reported_at" datetime NULL, "confirmed_at" datetime NULL, "confirmed_by_id" integer NULL REFERENCES "auth_user" ("id") DEFERRABLE INITIALLY DEFERRED, "created_by_id" integer NULL REFERENCES "auth_user" ("id") DEFERRABLE INITIALLY DEFERRED, "project_id" bigint NOT NULL REFERENCES "portal_project" ("id") DEFERRABLE INITIALLY DEFERRED, "quote_id" bigint NULL REFERENCES "portal_quote" ("id") DEFERRABLE INITIALLY DEFERRED);
ALTER TABLE "portal_attachment" ADD COLUMN "thumb_key" varchar(520) NOT NULL DEFAULT '';
ALTER TABLE "portal_quote" ADD COLUMN "advance_percent" smallint unsigned NOT NULL DEFAULT 0;
ALTER TABLE "portal_message" ADD COLUMN "payment_id" bigint NULL REFERENCES "portal_payment" ("id") DEFERRABLE INITIALLY DEFERRED;
CREATE INDEX "portal_payment_status_89fa784d" ON "portal_payment" ("status");
CREATE INDEX "portal_payment_confirmed_by_id_cbdbf685" ON "portal_payment" ("confirmed_by_id");
CREATE INDEX "portal_payment_created_by_id_e2fdf48c" ON "portal_payment" ("created_by_id");
CREATE INDEX "portal_payment_project_id_88f85a76" ON "portal_payment" ("project_id");
CREATE INDEX "portal_payment_quote_id_66df0d08" ON "portal_payment" ("quote_id");
CREATE INDEX "portal_message_payment_id_140fdb93" ON "portal_message" ("payment_id");
INSERT INTO django_migrations (app, name, applied) VALUES ('portal', '0004_payments', datetime('now'));
