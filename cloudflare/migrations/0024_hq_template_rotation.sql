-- HQ email templates: versions of one mail in a set take turns (the one sent longest ago goes next).
ALTER TABLE "hq_mailtemplate" ADD COLUMN "last_sent_at" datetime NULL;
ALTER TABLE "hq_mailtemplate" ADD COLUMN "rotation" varchar(80) NOT NULL DEFAULT '';
ALTER TABLE "hq_mailtemplate" ADD COLUMN "sent_count" integer unsigned NOT NULL DEFAULT 0 CHECK ("sent_count" >= 0);
INSERT INTO django_migrations (app, name, applied) VALUES ('hq', '0008_template_rotation', CURRENT_TIMESTAMP);
