-- Saved email templates in HQ (hq.0003_mail_templates), with the starter set.
CREATE TABLE IF NOT EXISTS "hq_mailtemplate" ("id" integer NOT NULL PRIMARY KEY AUTOINCREMENT, "name" varchar(80) NOT NULL, "subject" varchar(200) NOT NULL, "body" text NOT NULL, "button_text" varchar(60) NOT NULL, "button_url" varchar(200) NOT NULL, "order" integer unsigned NOT NULL CHECK ("order" >= 0), "updated" datetime NOT NULL);
INSERT INTO "hq_mailtemplate" ("name", "subject", "body", "button_text", "button_url", "order", "updated") VALUES ('Free test: photo received', 'We got your test photo', 'Hi {name},

Thanks for sending your photo. We''re retouching it now, and you''ll usually have it back within 24 hours.

If there''s a reference image or a style we should match, just reply to this email and we''ll follow it.

Best regards,', '', '', 1, CURRENT_TIMESTAMP);
INSERT INTO "hq_mailtemplate" ("name", "subject", "body", "button_text", "button_url", "order", "updated") VALUES ('Free test: ready', 'Your free test is ready', 'Hi {name},

Your test photo is ready. Have a look and tell us if anything should be different: we''ll change it until it''s right.

For the rest of the shoot, the price is [price] per photo. Upload the photos in your project and we''ll start straight away.

Best regards,', 'See your photo', 'https://zenedits.com/portal/', 2, CURRENT_TIMESTAMP);
INSERT INTO "hq_mailtemplate" ("name", "subject", "body", "button_text", "button_url", "order", "updated") VALUES ('Price quote', 'Your quote from Zen Edits', 'Hi {name},

Thanks for the details. For [number] photos with [type of editing], the price is [price] per photo, [total] in all. We can deliver in [turnaround].

When you''re ready, upload the photos in your project or send us a download link, and we''ll start.

Best regards,', 'Open your project', 'https://zenedits.com/portal/', 3, CURRENT_TIMESTAMP);
INSERT INTO "hq_mailtemplate" ("name", "subject", "body", "button_text", "button_url", "order", "updated") VALUES ('Order delivered', 'Your edited photos are ready', 'Hi {name},

Your edited photos are ready in your project. You can look at every one now, and the full-size files unlock for download as soon as the payment is done.

If anything needs a change, tell us in the project chat or reply here. Revisions are free.

Best regards,', 'Open your project', 'https://zenedits.com/portal/', 4, CURRENT_TIMESTAMP);
INSERT INTO "hq_mailtemplate" ("name", "subject", "body", "button_text", "button_url", "order", "updated") VALUES ('Payment reminder', 'A reminder about your payment', 'Hi {name},

Just a reminder that the payment for [project] is still open: [amount]. You can pay from your project, and the full-size files unlock as soon as it''s done.

If you''ve already paid, please ignore this, and thank you.

Best regards,', 'Open your project', 'https://zenedits.com/portal/', 5, CURRENT_TIMESTAMP);
INSERT INTO "hq_mailtemplate" ("name", "subject", "body", "button_text", "button_url", "order", "updated") VALUES ('Follow-up after a test', 'How did the test photo look?', 'Hi {name},

A few days ago we retouched a test photo for you. Did it look the way you wanted?

If something should be different, tell us and we''ll redo it. When the next shoot comes in, upload it in your project or reply to this email.

Best regards,', '', '', 6, CURRENT_TIMESTAMP);
INSERT INTO "hq_mailtemplate" ("name", "subject", "body", "button_text", "button_url", "order", "updated") VALUES ('Studio introduction', 'Editing help for your studio', 'Hi {name},

We''re Zen Edits, a team of photo editors working for studios and agencies: clipping paths, background removal, retouching and colour, all done by hand in Photoshop.

Most batches come back within 24 hours, and prices start at $0.30 a photo. We can also work under your name, so your clients only ever see your studio.

If you''d like to judge the quality first, send us one photo and we''ll edit it for free.

Best regards,', 'Try one photo free', 'https://zenedits.com/free-test/', 7, CURRENT_TIMESTAMP);
