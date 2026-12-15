-- studio.0003_service_seo (columns) + search titles, descriptions and two intro sentences
ALTER TABLE "studio_service" ADD COLUMN "meta_description" varchar(160) NOT NULL DEFAULT '';
ALTER TABLE "studio_service" ADD COLUMN "seo_title" varchar(70) NOT NULL DEFAULT '';
UPDATE "studio_service" SET "seo_title" = 'Clipping Path & Background Removal Service', "meta_description" = 'Hand-drawn clipping paths, background removal and image masking for hair and fur, on white or transparent. Back in 24 hours.' WHERE "slug" = 'clipping-path';
UPDATE "studio_service" SET "seo_title" = 'Ghost Mannequin & Neck Joint Service', "meta_description" = 'Invisible mannequin editing for clothing: mannequin removed, inner neck joined, creases and lint cleaned. Back in 24 hours.' WHERE "slug" = 'ghost-mannequin';
UPDATE "studio_service" SET "seo_title" = 'Jewelry Retouching Service', "meta_description" = 'Jewelry and jewellery retouching for rings, chains, watches and gems: dust and scratches removed, metal and stones cleaned up.' WHERE "slug" = 'jewelry-retouching';
UPDATE "studio_service" SET "seo_title" = 'Photo Color Correction & Color Variants', "meta_description" = 'Photo color (colour) correction matched to your sample, plus new colorways made from one shot so you don''t have to reshoot.' WHERE "slug" = 'color-correction';
UPDATE "studio_service" SET "seo_title" = 'Drop Shadow & Reflection Service', "meta_description" = 'Natural drop shadows, cleaned-up original shadows and mirror reflections for product photos on white or transparent.' WHERE "slug" = 'shadows-and-reflections';
UPDATE "studio_service" SET "seo_title" = 'Beauty & Portrait Retouching Service', "meta_description" = 'Skin, beauty and portrait retouching for model shots and photographers: even skin, real texture, tidy hair.' WHERE "slug" = 'beauty-retouching';
UPDATE "studio_service" SET "intro" = "intro" || ' For hair, fur and see-through fabric we use image masking instead of a path, so fine edges stay soft and real.' WHERE "slug" = 'clipping-path' AND "intro" NOT LIKE '%For hair, fur and see-through %';
UPDATE "studio_service" SET "intro" = "intro" || ' This is also called invisible mannequin or neck joint editing.' WHERE "slug" = 'ghost-mannequin' AND "intro" NOT LIKE '%This is also called invisible %';
INSERT INTO django_migrations (app, name, applied) VALUES ('studio', '0003_service_seo', datetime('now'));
