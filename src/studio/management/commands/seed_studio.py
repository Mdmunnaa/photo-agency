"""
Fill the site with starting content: services, FAQs, team and demo before/after pairs.

    python manage.py seed_studio

Safe to run again: it updates existing rows instead of duplicating them.
Demo pairs use stock photos and disappear from the site automatically as soon as
you upload one real before/after pair in the admin.
"""
from django.core.management.base import BaseCommand

from studio.models import FAQ, PortfolioItem, Service, ServicePrice, TeamMember


def unsplash(photo_id, width=1600):
    return f"https://images.unsplash.com/photo-{photo_id}?auto=format&fit=crop&w={width}&q=80"


SERVICES = [
    {
        "slug": "clipping-path",
        "seo_title": "Clipping Path Service: Hand-Drawn in Photoshop",
        "meta_description": "Clipping paths drawn by hand with the Pen tool, saved in PSD or TIFF, with separate paths for recoloring. Back in 24 hours.",
        "title": "Clipping path",
        "tab_label": "Clipping path",
        "color": "#3A5BFF",
        "summary": "A path drawn by hand with the Pen tool around every product and saved in the file, so it can be cut out, recolored or placed in any layout again.",
        "intro": "Automatic tools leave soft halos, chew through laces and straps, and can't save a path you can reuse. We draw every clipping path by hand with Photoshop's pen tool, so the edge sits exactly where it should, and save it in the PSD or TIFF for your team. Products with hair, fur or see-through parts get image masking for those edges.",
        "included": "Hand-drawn path around the product, person or object\nSeparate paths for parts you may want to recolor, like soles or straps\nPath kept inside the file so your team can reuse it\nPure white (#FFFFFF) or transparent background if you need it\nCrop, straighten and resize to your marketplace's rules",
        "deliverables": "PSD or TIFF with the path saved, plus JPG on white or transparent PNG",
        "turnaround": "Usually back in 24 hours",
        "ideal_for": "Online stores, catalogs, photographers and agencies: products, models and portraits",
        "image_url": unsplash("1542291026-7eec264c27ff"),
        "order": 1,
    },
    {
        "slug": "background-removal",
        "seo_title": "Background Removal Service for Product Photos",
        "meta_description": "Product background removal by hand: pure white #FFFFFF for Amazon, transparent PNG or any color. Hair and fur masked.",
        "title": "Background removal",
        "tab_label": "Background",
        "color": "#8A5CF6",
        "summary": "Products cut out by hand and placed on pure white, transparent or a color you choose, with clean edges that pass marketplace checks.",
        "intro": "We take the background out of your product photos by hand in Photoshop and replace it with pure white (#FFFFFF), a transparent background or a color you choose. Hard edges are cut with the pen tool, and hair, fur and see-through parts are masked, so nothing looks pasted on. Every photo is cropped and sized the same, ready for Amazon, Shopify or your own store.",
        "included": "Background removed by hand, no one-click tools\nPure white (#FFFFFF), transparent or a color you choose\nHair, fur and see-through parts masked, not cut\nCropped, centered and sized for your store\nNatural shadow kept if you want it",
        "deliverables": "JPG on white, transparent PNG or WebP, layered PSD",
        "turnaround": "Usually back in 24 hours",
        "ideal_for": "Amazon, Shopify and eBay sellers, online stores and product photographers",
        "image_url": unsplash("1584917865442-de89df76afd3"),
        "order": 2,
    },
    {
        "slug": "ghost-mannequin",
        "seo_title": "Ghost Mannequin & Neck Joint Service",
        "meta_description": "Invisible mannequin editing for clothing: mannequin removed, inner neck joined, creases and lint cleaned. Back in 24 hours.",
        "title": "Ghost mannequin",
        "tab_label": "Ghost mannequin",
        "color": "#13A9E0",
        "summary": "Clothing that keeps its 3D shape with no mannequin in sight, made by joining the outside shot with the inside of the collar.",
        "intro": "Shoot the garment on a mannequin, then shoot the inside of the neck and back. We remove the mannequin, place the inner collar where it belongs, and shape the result so it looks worn by someone who isn't there. This is also called invisible mannequin or neck joint editing.",
        "included": "Mannequin removed and inner neck added\nSleeves, shoulders and hem evened out\nLint, dust, loose threads and creases cleaned\nSoft shadow inside the collar for depth\nColor matched to the real fabric",
        "deliverables": "Layered PSD, JPG on white or grey, transparent PNG",
        "turnaround": "Usually back in 24 hours",
        "ideal_for": "Clothing brands, fashion stores and lookbook studios",
        "image_url": unsplash("1591047139829-d91aecb6caea"),
        "order": 3,
    },
    {
        "slug": "jewelry-retouching",
        "seo_title": "Jewelry Retouching Service",
        "meta_description": "Jewelry and jewellery retouching for rings, chains, watches and gems: dust and scratches removed, metal and stones cleaned up.",
        "title": "Jewelry and watch retouching",
        "tab_label": "Jewelry",
        "color": "#FFC531",
        "summary": "Dust, scratches and studio reflections removed, metal cleaned up and stones given back their sparkle, without a fake, plastic look.",
        "intro": "Macro lenses show everything: dust, fingerprints, tiny scratches, and the lights and camera reflected in polished metal. We clean all of that up and rebuild smooth, believable reflections, so the piece looks the way it does in the hand.",
        "included": "Dust, fingerprints and fine scratches removed\nReflections of lights and camera toned down\nMetal surfaces smoothed with natural gradients\nStones sharpened and their color corrected\nPure white background and a soft shadow if you want one",
        "deliverables": "16-bit TIFF, layered PSD, JPG and transparent PNG",
        "turnaround": "24 to 48 hours, depending on detail",
        "ideal_for": "Jewelers, watch sellers and auction houses",
        "image_url": unsplash("1515562141207-7a88fb7ce338"),
        "order": 4,
    },
    {
        "slug": "color-correction",
        "seo_title": "Photo Color Correction & Color Variants",
        "meta_description": "Photo color (colour) correction matched to your sample, plus new colorways made from one shot so you don't have to reshoot.",
        "title": "Color correction and color variants",
        "tab_label": "Color",
        "color": "#EE3C8F",
        "summary": "Colors matched to the real thing, and extra colorways made from a single shot so you don't have to reshoot.",
        "intro": "Returns often start with 'it looked different online'. We correct white balance and color so the photo matches the product, and if you sell the same item in several colors, we can make the other colorways from one photo, matched to your fabric swatch or Pantone reference.",
        "included": "White balance and exposure fixed\nColor matched to a sample, swatch or Pantone code you send\nNew colorways made from one photo, keeping texture and highlights\nConsistent look across a whole collection\nWeb-ready and print-ready versions",
        "deliverables": "Layered PSD with adjustment layers, JPG, WebP",
        "turnaround": "Usually back in 24 hours",
        "ideal_for": "Clothing, home goods, eyewear, and photographers who want a consistent look",
        "image_url": unsplash("1521572163474-6864f9cf17ab"),
        "order": 5,
    },
    {
        "slug": "shadows-and-reflections",
        "seo_title": "Drop Shadow & Reflection Service",
        "meta_description": "Natural drop shadows, cleaned-up original shadows and mirror reflections for product photos on white or transparent.",
        "title": "Shadows and reflections",
        "tab_label": "Shadows",
        "color": "#1DB97A",
        "summary": "A product on pure white can look like it's floating. We keep the real shadow or add a natural one, plus a mirror reflection if you like.",
        "intro": "A cutout with no shadow looks pasted on. We keep the shadow from your original shot, or build a natural one that matches the light, and can add a soft mirror reflection for glossy products.",
        "included": "Original shadow kept and cleaned\nNew drop shadow that matches the light direction\nMirror reflection for glossy products\nShadow on its own layer so you can switch it off\nGlass and liquid cleaned up for bottles and jars",
        "deliverables": "Layered PSD, JPG on white, transparent PNG",
        "turnaround": "Usually back in 24 hours",
        "ideal_for": "Cosmetics, electronics, packaging and drinkware",
        "image_url": unsplash("1556228578-0d85b1a4d571"),
        "order": 6,
    },
    {
        "slug": "beauty-retouching",
        "seo_title": "Beauty, Portrait & Headshot Retouching Service",
        "meta_description": "Skin, beauty, portrait and headshot retouching by hand in Photoshop, plus chosen wedding photos for the album. Real skin texture kept.",
        "title": "Skin and beauty retouching",
        "tab_label": "Beauty",
        "color": "#FF5A4E",
        "summary": "Even skin tone and tidy hair, while keeping real skin texture. People should still look like themselves.",
        "intro": "Good beauty retouching is hard to spot. We even out blemishes and tone, tidy stray hairs and fabric, and shape light with dodge and burn, while keeping pores and texture so skin still looks like skin. We also retouch headshots for company websites and LinkedIn, and the photos a wedding photographer picks for the album, one at a time in Photoshop.",
        "included": "Blemishes and temporary marks removed\nSkin tone evened out, texture kept\nStray hairs and lint cleaned up\nLight shaped with dodge and burn\nClothing creases and background tidied",
        "deliverables": "16-bit TIFF, layered PSD, JPG",
        "turnaround": "24 to 48 hours",
        "ideal_for": "Model shots, lookbooks, headshots, and beauty, portrait and wedding photographers",
        "image_url": unsplash("1534528741775-53994a69daeb"),
        "order": 7,
    },
]

PORTFOLIO = [
    ("Chronograph watch", "jewelry-retouching", "1523275335684-37898b6baf30", "chronograph_macro_08.tif",
     "Removed dust and fine scratches on the glass\nToned down the softbox reflections on the case\nCleaned up the strap stitching\nCut out on pure white with a soft shadow",
     "24 to 48 hours", True),
    ("Denim jacket", "ghost-mannequin", "1591047139829-d91aecb6caea", "jacket_aw26_014.psd",
     "Removed the mannequin and added the inner collar\nCleaned off lint, dust and loose threads\nEvened out the sleeves and shoulders\nAdded a soft shadow inside the neck",
     "Usually back in 24 hours", False),
    ("Ring and necklace set", "jewelry-retouching", "1515562141207-7a88fb7ce338", "pave_ring_108.tif",
     "Removed dust and fingerprints\nSmoothed the gold without making it look plastic\nBrought back sparkle in the stones\nEvened out the background",
     "24 to 48 hours", False),
    ("Running shoe", "clipping-path", "1542291026-7eec264c27ff", "runner_sku44.psd",
     "Hand-drawn path, with a separate one for the sole\nCleaned glue marks and scuffs\nPure white background for Amazon\nKept a natural shadow under the shoe",
     "Usually back in 24 hours", False),
    ("Serum bottle", "shadows-and-reflections", "1556228578-0d85b1a4d571", "serum_glass_09.tif",
     "Cleaned the glass edges and reflections\nSharpened the label text\nMatched the color to the real product\nAdded a soft reflection underneath",
     "Usually back in 24 hours", False),
    ("Plain tee colorways", "color-correction", "1521572163474-6864f9cf17ab", "tee_basic_red.psd",
     "Fixed white balance from the studio lights\nMatched red to the fabric swatch\nKept the knit texture and folds\nExported web and print versions",
     "Usually back in 24 hours", False),
    ("Wireless headphones", "shadows-and-reflections", "1505740420928-5e560c06d30e", "headphones_hero_02.psd",
     "Removed dust and fingerprints on the ear cups\nBuilt a soft contact shadow\nShadow kept on its own layer\nBrightened the background evenly",
     "Usually back in 24 hours", False),
    ("Portrait for a lookbook", "beauty-retouching", "1534528741775-53994a69daeb", "lookbook_portrait_11.tif",
     "Evened out skin tone, kept texture\nTidied stray hairs\nShaped light with dodge and burn\nCleaned up the background",
     "24 to 48 hours", False),
    ("Leather handbag", "clipping-path", "1584917865442-de89df76afd3", "handbag_black_022.psd",
     "Hand-drawn path, with the handle gap cut out\nRemoved dust and creases on the leather\nToned down glare on the metal clasp\nPure white background with a soft shadow",
     "Usually back in 24 hours", False),
    ("Sunglasses", "clipping-path", "1572635196237-14b3f281503f", "sunglasses_05.psd",
     "Separate paths for frame and lenses\nKept the lenses see-through\nRemoved fingerprints and dust\nEvened out the background",
     "Usually back in 24 hours", False),
    ("Instant camera", "shadows-and-reflections", "1526170375885-4d8ecf77b99f", "instant_camera_01.tif",
     "Cleaned dust and scuffs on the body\nSharpened the lens ring and buttons\nBuilt a soft contact shadow\nMatched the color to the real product",
     "Usually back in 24 hours", False),
    ("Pair of sneakers", "clipping-path", "1549298916-b41d501d3772", "sneakers_pair_17.psd",
     "Cut out both shoes, laces traced by hand\nCleaned glue marks and creases\nEvened out the white midsoles\nKept a natural shadow under each shoe",
     "Usually back in 24 hours", False),
    ("Leather jacket", "ghost-mannequin", "1551028719-00167b16eac5", "leather_jacket_031.psd",
     "Removed the mannequin and added the inner collar\nToned down shine on the leather\nEvened out the sleeves\nCleaned dust and lint",
     "Usually back in 24 hours", False),
    ("Smartwatch", "jewelry-retouching", "1546868871-7041f2a55e12", "smartwatch_12.tif",
     "Removed reflections on the screen glass\nCleaned dust on the case and strap\nSharpened the edges of the case\nMatched the strap color to the sample",
     "24 to 48 hours", False),
    ("Skincare set", "shadows-and-reflections", "1608571423902-eed4a5ad8108", "skincare_set_04.tif",
     "Cleaned the bottles and caps\nSharpened the label text\nEvened out the light across the set\nAdded soft reflections underneath",
     "Usually back in 24 hours", False),
    ("Clothing rail", "color-correction", "1489987707025-afc232f7ea0f", "rail_spring_06.psd",
     "Fixed the warm cast from the studio lights\nMatched each garment to its swatch\nKept fabric texture and folds\nSame look across the whole set",
     "Usually back in 24 hours", False),
]

# Outline of the demo watch's case (the left watch in the photo), used for the "Pen path"
# layer in the home page hero. Measured on the photo itself, on the hero's 800x600 canvas.
WATCH_PATH = (
    "M 405 190 C 442 190, 472 220, 472 257 C 472 294, 442 324, 405 324 "
    "C 368 324, 338 294, 338 257 C 338 220, 368 190, 405 190 Z"
)

FAQS = [
    ("files", "What files can I send?", "JPG, PNG, TIFF, PSD, and RAW files from most cameras. We send back whatever you need: layered PSD, TIFF, transparent PNG, or JPG sized for your store.", True, 1),
    ("files", "How do I send my photos?", "Create a free account and upload them in your project page, at full quality: RAW, TIFF and PSD are fine. Big shoots can also come as a Google Drive, Dropbox or WeTransfer link in the chat.", True, 2),
    ("files", "Can you work from my style guide?", "Yes, please send it. Background color, margins, shadow, crop, file names and sizes: we save it as a checklist for your account and follow it on every batch.", False, 3),
    ("work", "How fast will I get them back?", "Within 24 hours for most batches, or 12 hours if you ask for rush. Very large batches get an agreed date before we start. We're on Bangladesh time (GMT+6), so photos sent at the end of your day in Europe or the US are usually back by your morning.", True, 4),
    ("work", "What if I don't like the result?", "Tell us what's off and we'll redo it at no charge. Revisions are free until the photo matches what you asked for.", True, 5),
    ("work", "Do you use AI or automatic tools?", "We use automatic tools to speed up boring steps, like a first rough mask. The cutout, the cleanup and the final check are done by hand, by a person, in Photoshop.", False, 6),
    ("work", "Who actually edits my photos?", "Our own team of 50+ retouchers, working from our studio near Dhaka. We don't pass your photos on to freelancers or other companies.", False, 7),
    ("work", "How many photos can you handle?", "Up to 1,000 photos a day across the team. For a big launch or a seasonal catalog, tell us the volume a few days ahead and we'll plan the batch and agree the date.", False, 13),
    ("pricing", "How much does it cost?", "You pay per photo, and the price depends on how complex the photo is. After your free test we'll tell you the exact per-photo price for your kind of work. Regular monthly volume gets a lower price.", True, 8),
    ("pricing", "How do I pay?", "We email an invoice in US dollars for each batch, or once a month if you're on a monthly plan. You can pay by card or bank transfer.", False, 9),
    ("pricing", "Do I have to pay for the free test?", "No. Create a free account, send 1 photo, and you'll get it back retouched with an exact price for the rest. No payment details needed.", False, 10),
    ("privacy", "Are my photos kept private?", "We never share or post your photos without your written permission. Files are deleted 30 days after delivery unless you ask us to keep them longer.", False, 11),
    ("privacy", "Will you sign an NDA?", "Yes. Send us yours before you send any photos, or ask for ours.", False, 12),
]

TEAM = [
    {"name": "", "role": "Lead retoucher", "order": 1,
     "bio": "Worked full-time in Photoshop at a Dhaka photo-editing agency before we started Zen Edits. Does the hardest cutouts and checks every file before it goes out."},
    {"name": "Munna", "role": "Operations and technology", "order": 2,
     "bio": "Software developer. Answers your emails, sends quotes and invoices, and built the tools we use to move your files safely."},
]


class Command(BaseCommand):
    help = "Add starting content (services, FAQs, team, demo before/after pairs)."

    def handle(self, *args, **options):
        services = {}
        for data in SERVICES:
            slug = data["slug"]
            obj, _ = Service.objects.update_or_create(slug=slug, defaults=data)
            services[slug] = obj

        from importlib import import_module

        prices = import_module("studio.migrations.0002_serviceprice").STARTING_PRICES
        # Background removal has its own page now; the clipping path row is that page's only price.
        moved = {("clipping-path", "Background removal"): ("background-removal", ""), ("clipping-path", "Clipping path"): ("clipping-path", "")}
        for order, (slug, label, note, simple, medium, complex_) in enumerate(prices, 1):
            if (slug, label) in moved:
                slug, label = moved[(slug, label)]
                note = ""
            if slug in services:
                ServicePrice.objects.update_or_create(
                    service=services[slug], label=label,
                    defaults={"note": note, "simple": simple, "medium": medium, "complex": complex_, "order": order},
                )

        for order, (title, service_slug, photo_id, file_name, steps, turnaround, featured) in enumerate(PORTFOLIO, 1):
            url = unsplash(photo_id)
            PortfolioItem.objects.update_or_create(
                title=title,
                is_demo=True,
                defaults={
                    "service": services[service_slug],
                    "before_url": url,
                    "after_url": url,
                    "raw_look": True,
                    "file_name": file_name,
                    "what_we_did": steps,
                    "turnaround": turnaround,
                    "featured": featured,
                    "pen_path": WATCH_PATH if featured else "",
                    "order": order,
                },
            )

        for topic, question, answer, on_home, order in FAQS:
            FAQ.objects.update_or_create(
                question=question,
                defaults={"topic": topic, "answer": answer, "show_on_home": on_home, "order": order},
            )

        for member in TEAM:
            TeamMember.objects.update_or_create(role=member["role"], defaults=member)

        self.stdout.write(self.style.SUCCESS(
            f"Ready: {Service.objects.count()} services, {PortfolioItem.objects.count()} portfolio pairs, "
            f"{FAQ.objects.count()} FAQs, {TeamMember.objects.count()} team members."
        ))
