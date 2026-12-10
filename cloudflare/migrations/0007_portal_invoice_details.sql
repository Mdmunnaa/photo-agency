-- portal.0005_invoice_details
ALTER TABLE "portal_paymentsettings" ADD COLUMN "invoice_details" text NOT NULL DEFAULT '';
INSERT INTO django_migrations (app, name, applied) VALUES ('portal', '0005_invoice_details', datetime('now'));
