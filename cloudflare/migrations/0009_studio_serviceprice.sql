-- studio.0002_serviceprice
CREATE TABLE "studio_serviceprice" ("id" integer NOT NULL PRIMARY KEY AUTOINCREMENT, "label" varchar(80) NOT NULL, "note" varchar(160) NOT NULL, "simple" decimal NOT NULL, "medium" decimal NOT NULL, "complex" decimal NOT NULL, "order" integer unsigned NOT NULL CHECK ("order" >= 0), "service_id" bigint NOT NULL REFERENCES "studio_service" ("id") DEFERRABLE INITIALLY DEFERRED);
CREATE INDEX "studio_serviceprice_service_id_99d3d1a7" ON "studio_serviceprice" ("service_id");
-- Starting prices (same as STARTING_PRICES in the migration)
INSERT INTO "studio_serviceprice" ("service_id", "label", "note", "simple", "medium", "complex", "order") SELECT id, 'Background removal', 'Product cut out and placed on white or a transparent background.', 0.30, 0.80, 2.00, 1 FROM "studio_service" WHERE slug = 'clipping-path';
INSERT INTO "studio_serviceprice" ("service_id", "label", "note", "simple", "medium", "complex", "order") SELECT id, 'Clipping path', 'The same, plus a hand-drawn Photoshop path saved in the file.', 0.50, 1.50, 2.00, 2 FROM "studio_service" WHERE slug = 'clipping-path';
INSERT INTO "studio_serviceprice" ("service_id", "label", "note", "simple", "medium", "complex", "order") SELECT id, '', '', 0.80, 2.20, 3.00, 3 FROM "studio_service" WHERE slug = 'ghost-mannequin';
INSERT INTO "studio_serviceprice" ("service_id", "label", "note", "simple", "medium", "complex", "order") SELECT id, '', '', 1.50, 3.00, 4.00, 4 FROM "studio_service" WHERE slug = 'jewelry-retouching';
INSERT INTO "studio_serviceprice" ("service_id", "label", "note", "simple", "medium", "complex", "order") SELECT id, '', '', 0.50, 1.50, 2.50, 5 FROM "studio_service" WHERE slug = 'color-correction';
INSERT INTO "studio_serviceprice" ("service_id", "label", "note", "simple", "medium", "complex", "order") SELECT id, '', '', 0.50, 1.50, 2.00, 6 FROM "studio_service" WHERE slug = 'shadows-and-reflections';
INSERT INTO "studio_serviceprice" ("service_id", "label", "note", "simple", "medium", "complex", "order") SELECT id, '', '', 1.00, 2.80, 4.00, 7 FROM "studio_service" WHERE slug = 'beauty-retouching';
INSERT INTO django_migrations (app, name, applied) VALUES ('studio', '0002_serviceprice', datetime('now'));
