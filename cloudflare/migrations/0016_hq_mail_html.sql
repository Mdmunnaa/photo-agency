-- HQ Email: keep each mail's designed (HTML) version and the Content-ID of pictures inside it (hq 0004_mail_html).
ALTER TABLE "hq_mailmessage" ADD COLUMN "html" text NOT NULL DEFAULT '';
ALTER TABLE "hq_mailattachment" ADD COLUMN "content_id" varchar(255) NOT NULL DEFAULT '';
