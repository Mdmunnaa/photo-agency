-- Failed log-ins, reset emails and public forms, counted for a short while (studio/limits.py).
CREATE TABLE "studio_loginattempt" ("id" integer NOT NULL PRIMARY KEY AUTOINCREMENT, "key" varchar(200) NOT NULL, "at" datetime NOT NULL);
CREATE INDEX "studio_attempt_key_at" ON "studio_loginattempt" ("key", "at");
