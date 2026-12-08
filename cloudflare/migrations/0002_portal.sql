-- portal.0001_initial
--
-- Create model ClientProfile
--
CREATE TABLE "portal_clientprofile" ("id" integer NOT NULL PRIMARY KEY AUTOINCREMENT, "company" varchar(120) NOT NULL, "google_sub" varchar(64) NOT NULL, "created" datetime NOT NULL, "user_id" integer NOT NULL UNIQUE REFERENCES "auth_user" ("id") DEFERRABLE INITIALLY DEFERRED);
--
-- Create model Project
--
CREATE TABLE "portal_project" ("id" integer NOT NULL PRIMARY KEY AUTOINCREMENT, "title" varchar(120) NOT NULL, "status" varchar(20) NOT NULL, "created" datetime NOT NULL, "updated" datetime NOT NULL, "last_message_at" datetime NULL, "last_client_message_at" datetime NULL, "last_staff_message_at" datetime NULL, "client_read_at" datetime NULL, "staff_read_at" datetime NULL, "client_id" integer NOT NULL REFERENCES "auth_user" ("id") DEFERRABLE INITIALLY DEFERRED, "service_id" bigint NULL REFERENCES "studio_service" ("id") DEFERRABLE INITIALLY DEFERRED);
--
-- Create model Message
--
CREATE TABLE "portal_message" ("id" integer NOT NULL PRIMARY KEY AUTOINCREMENT, "from_staff" bool NOT NULL, "body" text NOT NULL, "created" datetime NOT NULL, "sender_id" integer NULL REFERENCES "auth_user" ("id") DEFERRABLE INITIALLY DEFERRED, "project_id" bigint NOT NULL REFERENCES "portal_project" ("id") DEFERRABLE INITIALLY DEFERRED);
--
-- Create model Attachment
--
CREATE TABLE "portal_attachment" ("id" integer NOT NULL PRIMARY KEY AUTOINCREMENT, "from_staff" bool NOT NULL, "name" varchar(255) NOT NULL, "key" varchar(500) NOT NULL UNIQUE, "size" bigint NOT NULL, "content_type" varchar(120) NOT NULL, "is_uploaded" bool NOT NULL, "created" datetime NOT NULL, "uploaded_by_id" integer NULL REFERENCES "auth_user" ("id") DEFERRABLE INITIALLY DEFERRED, "message_id" bigint NULL REFERENCES "portal_message" ("id") DEFERRABLE INITIALLY DEFERRED, "project_id" bigint NOT NULL REFERENCES "portal_project" ("id") DEFERRABLE INITIALLY DEFERRED);
CREATE INDEX "portal_clientprofile_google_sub_5ef7eead" ON "portal_clientprofile" ("google_sub");
CREATE INDEX "portal_project_last_message_at_39564b8d" ON "portal_project" ("last_message_at");
CREATE INDEX "portal_project_client_id_7e75cb7a" ON "portal_project" ("client_id");
CREATE INDEX "portal_project_service_id_b5d720d3" ON "portal_project" ("service_id");
CREATE INDEX "portal_message_created_f22f05f7" ON "portal_message" ("created");
CREATE INDEX "portal_message_sender_id_70003406" ON "portal_message" ("sender_id");
CREATE INDEX "portal_message_project_id_a652d9bd" ON "portal_message" ("project_id");
CREATE INDEX "portal_attachment_uploaded_by_id_8577705c" ON "portal_attachment" ("uploaded_by_id");
CREATE INDEX "portal_attachment_message_id_a7d27e4a" ON "portal_attachment" ("message_id");
CREATE INDEX "portal_attachment_project_id_ed12edf1" ON "portal_attachment" ("project_id");
INSERT INTO django_migrations (app, name, applied) VALUES ('portal', '0001_initial', datetime('now'));
