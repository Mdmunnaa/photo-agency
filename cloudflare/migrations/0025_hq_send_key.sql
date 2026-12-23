-- HQ email: one key per mail form, so a double click can't send the same mail twice.
CREATE TABLE "hq_sendkey" ("id" integer NOT NULL PRIMARY KEY AUTOINCREMENT, "key" varchar(40) NOT NULL UNIQUE, "created" datetime NOT NULL);
INSERT INTO django_migrations (app, name, applied) VALUES ('hq', '0009_send_key', CURRENT_TIMESTAMP);
