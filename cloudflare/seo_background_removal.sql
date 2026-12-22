-- Data, not a migration: background removal gets its own service page, and clipping path keeps its own.
-- Applied by hand after deploy.
UPDATE studio_service SET "order" = "order" + 1 WHERE "order" >= 2;
INSERT INTO studio_service (title, slug, tab_label, color, summary, intro, included, deliverables, turnaround, ideal_for, seo_title, meta_description, image, image_url, "order", is_active)
VALUES ('Background removal', 'background-removal', 'Background', '#8A5CF6',
'Products cut out by hand and placed on pure white, transparent or a color you choose, with clean edges that pass marketplace checks.',
'We take the background out of your product photos by hand in Photoshop and replace it with pure white (#FFFFFF), a transparent background or a color you choose. Hard edges are cut with the pen tool, and hair, fur and see-through parts are masked, so nothing looks pasted on. Every photo is cropped and sized the same, ready for Amazon, Shopify or your own store.',
'Background removed by hand, no one-click tools
Pure white (#FFFFFF), transparent or a color you choose
Hair, fur and see-through parts masked, not cut
Cropped, centered and sized for your store
Natural shadow kept if you want it',
'JPG on white, transparent PNG or WebP, layered PSD', 'Usually back in 24 hours',
'Amazon, Shopify and eBay sellers, online stores and product photographers',
'Background Removal Service for Product Photos',
'Product background removal by hand: pure white #FFFFFF for Amazon, transparent PNG or any color. Hair and fur masked.',
'', '/static/img/work/cap-background-after.webp', 2, 1);
UPDATE studio_serviceprice SET service_id = (SELECT id FROM studio_service WHERE slug = 'background-removal'), label = '', "order" = 0
  WHERE service_id = (SELECT id FROM studio_service WHERE slug = 'clipping-path') AND label = 'Background removal';
UPDATE studio_serviceprice SET label = '' WHERE service_id = (SELECT id FROM studio_service WHERE slug = 'clipping-path') AND label = 'Clipping path';
UPDATE studio_portfolioitem SET service_id = (SELECT id FROM studio_service WHERE slug = 'background-removal')
  WHERE service_id = (SELECT id FROM studio_service WHERE slug = 'clipping-path') AND before_url LIKE '%-background-before.webp';
UPDATE studio_service SET
  title = 'Clipping path', tab_label = 'Clipping path',
  summary = 'A path drawn by hand with the Pen tool around every product and saved in the file, so it can be cut out, recolored or placed in any layout again.',
  intro = 'Automatic tools leave soft halos, chew through laces and straps, and can''t save a path you can reuse. We draw every clipping path by hand with Photoshop''s pen tool, so the edge sits exactly where it should, and save it in the PSD or TIFF for your team. Products with hair, fur or see-through parts get image masking for those edges.',
  included = 'Hand-drawn path around the product, person or object
Separate paths for parts you may want to recolor, like soles or straps
Path kept inside the file so your team can reuse it
Pure white (#FFFFFF) or transparent background if you need it
Crop, straighten and resize to your marketplace''s rules',
  deliverables = 'PSD or TIFF with the path saved, plus JPG on white or transparent PNG',
  seo_title = 'Clipping Path Service: Hand-Drawn in Photoshop',
  meta_description = 'Clipping paths drawn by hand with the Pen tool, saved in PSD or TIFF, with separate paths for recoloring. Back in 24 hours.'
  WHERE slug = 'clipping-path';
UPDATE studio_service SET seo_title = 'Jewelry Retouching Service: Rings, Watches, Gems' WHERE slug = 'jewelry-retouching';
UPDATE studio_service SET seo_title = 'Drop Shadow & Reflection Service for Products' WHERE slug = 'shadows-and-reflections';
