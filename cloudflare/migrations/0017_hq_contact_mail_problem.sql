-- Contacts Amazon SES reported as bounced or marked our mail as spam (hq 0005_contact_mail_problem).
ALTER TABLE "hq_contact" ADD COLUMN "mail_problem" varchar(12) NOT NULL DEFAULT '';
ALTER TABLE "hq_contact" ADD COLUMN "mail_problem_at" datetime NULL;
ALTER TABLE "hq_contact" ADD COLUMN "mail_problem_note" varchar(255) NOT NULL DEFAULT '';
