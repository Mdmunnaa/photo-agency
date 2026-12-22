-- Reviews written by clients in the portal remember who wrote them (portal/views.py review).
ALTER TABLE "studio_testimonial" ADD COLUMN "client_id" integer NULL REFERENCES "auth_user" ("id") DEFERRABLE INITIALLY DEFERRED;
CREATE INDEX "studio_testimonial_client_id_dbd4ffc7" ON "studio_testimonial" ("client_id");
