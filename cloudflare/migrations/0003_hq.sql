-- hq.0001_initial
--
-- Create model Campaign
--
CREATE TABLE "hq_campaign" ("id" integer NOT NULL PRIMARY KEY AUTOINCREMENT, "subject" varchar(200) NOT NULL, "preview_text" varchar(200) NOT NULL, "body" text NOT NULL, "button_text" varchar(60) NOT NULL, "button_url" varchar(200) NOT NULL, "audience" varchar(20) NOT NULL, "status" varchar(20) NOT NULL, "total" integer unsigned NOT NULL CHECK ("total" >= 0), "sent_count" integer unsigned NOT NULL CHECK ("sent_count" >= 0), "last_contact_id" bigint NOT NULL, "created" datetime NOT NULL, "updated" datetime NOT NULL, "started_at" datetime NULL, "finished_at" datetime NULL);
--
-- Create model Contact
--
CREATE TABLE "hq_contact" ("id" integer NOT NULL PRIMARY KEY AUTOINCREMENT, "email" varchar(254) NOT NULL UNIQUE, "name" varchar(120) NOT NULL, "company" varchar(120) NOT NULL, "source" varchar(20) NOT NULL, "subscribed" bool NOT NULL, "token" varchar(40) NOT NULL UNIQUE, "created" datetime NOT NULL, "unsubscribed_at" datetime NULL);
INSERT INTO django_migrations (app, name, applied) VALUES ('hq', '0001_initial', datetime('now'));
