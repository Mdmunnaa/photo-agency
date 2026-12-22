-- HQ Email: send-from addresses chosen per mail, and who is writing a reply (hq 0007_mail_senders).
ALTER TABLE "hq_mailthread" ADD COLUMN "replying_at" datetime NULL;
ALTER TABLE "hq_mailthread" ADD COLUMN "replying_by_id" integer NULL REFERENCES "auth_user" ("id") DEFERRABLE INITIALLY DEFERRED;
CREATE TABLE "hq_mailsender" ("id" integer NOT NULL PRIMARY KEY AUTOINCREMENT, "email" varchar(254) NOT NULL UNIQUE, "name" varchar(80) NOT NULL, "everyone" bool NOT NULL, "position" smallint unsigned NOT NULL CHECK ("position" >= 0));
CREATE TABLE "hq_mailsender_users" ("id" integer NOT NULL PRIMARY KEY AUTOINCREMENT, "mailsender_id" bigint NOT NULL REFERENCES "hq_mailsender" ("id") DEFERRABLE INITIALLY DEFERRED, "user_id" integer NOT NULL REFERENCES "auth_user" ("id") DEFERRABLE INITIALLY DEFERRED);
CREATE INDEX "hq_mailthread_replying_by_id_10f89514" ON "hq_mailthread" ("replying_by_id");
CREATE UNIQUE INDEX "hq_mailsender_users_mailsender_id_user_id_5fae9bae_uniq" ON "hq_mailsender_users" ("mailsender_id", "user_id");
CREATE INDEX "hq_mailsender_users_mailsender_id_f6ee72ee" ON "hq_mailsender_users" ("mailsender_id");
CREATE INDEX "hq_mailsender_users_user_id_443e6789" ON "hq_mailsender_users" ("user_id");
