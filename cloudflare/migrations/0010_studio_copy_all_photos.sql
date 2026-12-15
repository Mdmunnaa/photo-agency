-- Content only: service texts no longer say the studio edits product photos only.
UPDATE "studio_service" SET "summary" = 'Products, people and anything else cut out by hand with the pen tool, on pure white or transparent, with clean edges that hold up when zoomed in.' WHERE "slug" = 'clipping-path';
UPDATE "studio_service" SET "intro" = REPLACE("intro", 'We trace every product by hand with Photoshop''s pen tool, so the edge sits exactly where the product ends.', 'We trace every product, person or object by hand with Photoshop''s pen tool, so the edge sits exactly where it should.') WHERE "slug" = 'clipping-path';
UPDATE "studio_service" SET "included" = REPLACE("included", 'Hand-drawn path around the product', 'Hand-drawn path around the product, person or object') WHERE "slug" = 'clipping-path';
UPDATE "studio_service" SET "ideal_for" = 'Online stores, catalogs, photographers and agencies: products, models and portraits' WHERE "slug" = 'clipping-path';
UPDATE "studio_service" SET "summary" = 'Colors matched to the real thing, and extra colorways made from a single shot so you don''t have to reshoot.' WHERE "slug" = 'color-correction';
UPDATE "studio_service" SET "ideal_for" = 'Clothing, home goods, eyewear, and photographers who want a consistent look' WHERE "slug" = 'color-correction';
UPDATE "studio_serviceprice" SET "note" = 'Product, person or object cut out and placed on white or a transparent background.' WHERE "label" = 'Background removal';
