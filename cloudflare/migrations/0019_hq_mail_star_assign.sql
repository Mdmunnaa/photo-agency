-- HQ Email: star a conversation and assign it to a teammate (hq 0006_mail_star_assign).
ALTER TABLE "hq_mailthread" ADD COLUMN "assigned_to_id" integer NULL REFERENCES "auth_user" ("id") DEFERRABLE INITIALLY DEFERRED;
ALTER TABLE "hq_mailthread" ADD COLUMN "starred" bool NOT NULL DEFAULT 0;
CREATE INDEX "hq_mailthread_assigned_to_id_7febaf40" ON "hq_mailthread" ("assigned_to_id");
