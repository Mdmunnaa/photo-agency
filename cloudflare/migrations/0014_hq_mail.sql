-- HQ Email: mail to the studio address and replies (hq 0002_mail). The forward list is set in HQ, not here.
CREATE TABLE IF NOT EXISTS "hq_mailsettings" ("id" integer NOT NULL PRIMARY KEY AUTOINCREMENT, "forward_to" text NOT NULL);
CREATE TABLE IF NOT EXISTS "hq_mailthread" ("id" integer NOT NULL PRIMARY KEY AUTOINCREMENT, "subject" varchar(255) NOT NULL, "subject_key" varchar(255) NOT NULL, "contact_email" varchar(254) NOT NULL, "contact_name" varchar(120) NOT NULL, "unread" bool NOT NULL, "archived" bool NOT NULL, "last_at" datetime NOT NULL, "created" datetime NOT NULL);
CREATE TABLE IF NOT EXISTS "hq_mailmessage" ("id" integer NOT NULL PRIMARY KEY AUTOINCREMENT, "direction" varchar(3) NOT NULL, "from_email" varchar(254) NOT NULL, "from_name" varchar(120) NOT NULL, "to" text NOT NULL, "cc" text NOT NULL, "subject" varchar(255) NOT NULL, "body" text NOT NULL, "message_id" varchar(255) NOT NULL, "in_reply_to" varchar(255) NOT NULL, "references" text NOT NULL, "created" datetime NOT NULL, "sent_by_id" integer NULL REFERENCES "auth_user" ("id") DEFERRABLE INITIALLY DEFERRED, "thread_id" bigint NULL REFERENCES "hq_mailthread" ("id") DEFERRABLE INITIALLY DEFERRED);
CREATE TABLE IF NOT EXISTS "hq_mailattachment" ("id" integer NOT NULL PRIMARY KEY AUTOINCREMENT, "name" varchar(255) NOT NULL, "key" varchar(500) NOT NULL, "size" integer unsigned NOT NULL CHECK ("size" >= 0), "content_type" varchar(120) NOT NULL, "message_id" bigint NOT NULL REFERENCES "hq_mailmessage" ("id") DEFERRABLE INITIALLY DEFERRED);
CREATE INDEX IF NOT EXISTS "hq_mailthread_subject_key_750c2222" ON "hq_mailthread" ("subject_key");
CREATE INDEX IF NOT EXISTS "hq_mailthread_contact_email_9ce98b10" ON "hq_mailthread" ("contact_email");
CREATE INDEX IF NOT EXISTS "hq_mailthread_last_at_58aff46d" ON "hq_mailthread" ("last_at");
CREATE INDEX IF NOT EXISTS "hq_mailmessage_message_id_22776584" ON "hq_mailmessage" ("message_id");
CREATE INDEX IF NOT EXISTS "hq_mailmessage_sent_by_id_9c6357cb" ON "hq_mailmessage" ("sent_by_id");
CREATE INDEX IF NOT EXISTS "hq_mailmessage_thread_id_985a3d13" ON "hq_mailmessage" ("thread_id");
CREATE INDEX IF NOT EXISTS "hq_mailattachment_message_id_fc05ab66" ON "hq_mailattachment" ("message_id");
INSERT INTO django_migrations (app, name, applied) SELECT 'hq', '0002_mail', datetime('now') WHERE NOT EXISTS (SELECT 1 FROM django_migrations WHERE app = 'hq' AND name = '0002_mail');
