-- portal.0006_project_deadline
ALTER TABLE "portal_project" ADD COLUMN "deadline" datetime NULL;
CREATE INDEX "portal_project_deadline_56062d50" ON "portal_project" ("deadline");
INSERT INTO django_migrations (app, name, applied) VALUES ('portal', '0006_project_deadline', datetime('now'));
