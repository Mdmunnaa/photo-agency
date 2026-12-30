"""
Written content that lives in code rather than in the admin: the questions on each service page,
the guides, and the two landing pages for product and clothing photos.

The longer text of each page is in its template (templates/studio/service_more/<slug>.html,
templates/studio/guides/<slug>.html). Answers here are plain text, because they also go into the
FAQ data Google reads.
"""
from datetime import date

# ---------- questions on the service pages ----------

SERVICE_FAQS = {
    "clipping-path": [
        ("What is the difference between a clipping path and background removal?",
         "Background removal gives you the finished photo on white, on a color or on a transparent background. "
         "A clipping path is the outline itself, drawn with the Pen tool and saved inside a PSD or TIFF, so you or "
         "your designer can cut the product out again later, change the background or place it in a layout."),
        ("Do you use automatic or AI tools?",
         "No. Every path is drawn by hand with the Pen tool in Photoshop and checked at 200% by a second person. "
         "Automatic tools miss small gaps, round off sharp corners and cannot save a clean path you can reuse."),
        ("Which files do I get back?",
         "A layered PSD or TIFF with the path saved and named, plus a JPG or PNG on white or a transparent "
         "background if you ask for it. We name and size the files the way your brief says."),
        ("Can a clipping path handle hair or fur?",
         "Not well. Hair, fur and other soft edges need a mask rather than a path. We use masks for those parts and "
         "a path for the hard edges, and price the photo as complex."),
        ("How fast is it?",
         "Usually back in 24 hours. Rush jobs can be back in 12 hours, and for large batches we agree a date first."),
    ],
    "background-removal": [
        ("Is the white background really pure white?",
         "Yes. We set the background to #FFFFFF (RGB 255, 255, 255) and check it before the file leaves, so there "
         "are no light grey patches that marketplaces like Amazon reject."),
        ("Can I get a transparent background instead?",
         "Yes. We send a transparent PNG or WebP, or a layered PSD, so the product can go on any color or layout."),
        ("Can you keep the product's shadow?",
         "Yes. We can keep the natural shadow from your photo, or add a soft drop shadow or a reflection. "
         "See our shadow and reflection service for the options."),
        ("Can you crop and size the photos for Amazon or Shopify?",
         "Yes. Tell us the size, the margins and how much of the frame the product should fill, and every photo in "
         "the batch comes back the same."),
        ("What about hair, fur or see-through products?",
         "Those edges are masked by hand rather than cut with a path, so loose hairs, fur and glass keep a natural "
         "edge. They take longer and are priced as complex."),
    ],
    "ghost-mannequin": [
        ("Which photos do I need to send?",
         "A front photo of the garment on the mannequin and, for tops, dresses and jackets, a second photo of the "
         "inside back of the neck with the label. Shoot both with the same light and camera position."),
        ("Can you do it without the inside photo?",
         "Yes, we can build the inside of the neck from the garment itself. A real photo of the inside gives the most "
         "natural result, though, especially when the label should show."),
        ("Can you remove pins, clips and the mannequin stand?",
         "Yes. Pins, clamps, tags you don't want, the stand and the mannequin's arms are removed, and the fabric "
         "behind them is rebuilt."),
        ("Do you work on trousers, socks and swimwear too?",
         "Yes. Anything shot on a mannequin or a form can be made hollow, including trousers, socks, swimwear and "
         "hats."),
        ("Will a whole collection look the same?",
         "Yes. We keep the same crop, margins, angle and white background across the batch, and work from your "
         "style guide if you have one."),
    ],
    "jewelry-retouching": [
        ("Can you make diamonds sparkle without them looking fake?",
         "Yes. We bring back the light and contrast the stones had in real life and remove dust and dull patches, "
         "but we don't paint in sparkle the piece doesn't have, so the photo still matches what the buyer receives."),
        ("Do you change the color of the metal?",
         "Only when you ask, for example to show the same ring in yellow, white and rose gold. Otherwise we keep the "
         "metal true to the piece and make the tone even."),
        ("Can you remove the stand, wax or putty?",
         "Yes. Stands, putty, pins and the reflections they leave are removed, and the piece is placed on white, "
         "grey or the background you choose."),
        ("Do you retouch watches too?",
         "Yes. We clean the glass and the bracelet, fix the dial color and take out the reflections that hide "
         "the hands and markers."),
        ("How long does it take?",
         "24 to 48 hours, depending on how much detail the pieces have. Large batches get a date before we start."),
    ],
    "color-correction": [
        ("How do you match the real color of my product?",
         "Send us a reference: a photo taken in good light, a color code (HEX or Pantone) or a swatch you have "
         "already approved. We match each photo to it and keep the whole batch the same."),
        ("Can you make all the colors from one photo?",
         "Yes. Shoot one color and tell us the others. We change the color and keep the fabric texture, the light "
         "and the shadows, so you don't have to shoot every color."),
        ("Will the texture of the fabric stay?",
         "Yes. We change the color in a way that keeps the weave, seams, folds and shading as they were shot."),
        ("Which color profile do you deliver?",
         "Tell us what you need: sRGB for web shops and marketplaces, or the profile your printer asks for."),
        ("Can you fix white balance and exposure across a whole shoot?",
         "Yes. We even out white balance and brightness across the set, so photos shot at different times look "
         "like one series."),
    ],
    "shadows-and-reflections": [
        ("What is the difference between a natural shadow and a drop shadow?",
         "A natural shadow is the one in your photo, kept when we remove the background. A drop shadow is added "
         "under the product to ground it when the original shadow is missing or messy."),
        ("Can you add a reflection?",
         "Yes. A mirror reflection under the product works well for glass, bottles, cosmetics, shoes and "
         "electronics, and can be soft or strong."),
        ("Will the shadows look the same across my catalog?",
         "Yes. We use the same light direction, softness and strength for every photo in the batch."),
        ("Can I turn the shadow off later?",
         "Yes. In the layered PSD the shadow sits on its own layer, so you can hide it or change it."),
        ("How much does it add to the price?",
         "Shadows are priced per photo, from the starting price on this page, and are part of your quote before we "
         "start."),
    ],
    "beauty-retouching": [
        ("Will the skin look plastic?",
         "No. We keep the skin's texture, pores and freckles. Blemishes, redness, shine and stray hairs are cleaned "
         "up so the person still looks like themselves."),
        ("Can you retouch headshots for a whole team so they match?",
         "Yes. We use the same skin, color and background treatment for every person, so a team page looks like "
         "one shoot."),
        ("Can you change or clean the background?",
         "Yes. We clean up the backdrop, extend it, or replace it with a plain color or the background you send."),
        ("Do you fix glare on glasses?",
         "Yes. Reflections on glasses are reduced or removed so the eyes are clear."),
        ("Do you do high-end retouching for campaigns?",
         "Yes. For ads and editorial work we add dodge and burn, color grading and detailed cleanup. Send a "
         "reference of the look you want with your free test."),
    ],
}


# ---------- questions on the two landing pages ----------
# {from_price}, {team_size} and {daily_capacity} are filled in from settings when the page is shown.

LANDING_FAQS = {
    "product": [
        ("How much does product photo editing cost?",
         "You pay per photo, from {from_price} for background removal on a simple product. The price depends on how "
         "much work a photo needs: a box is quicker than a necklace or a bicycle. You get the exact price with your "
         "free test, and it is lower for big batches and monthly work."),
        ("How fast do I get the photos back?",
         "Usually within 24 hours. Rush jobs can be back in 12 hours, and for very large batches we agree a date "
         "before we start."),
        ("Which files can I send, and what do I get back?",
         "Send JPG, PNG, WebP, TIFF, PSD or RAW files, or a Google Drive, Dropbox or WeTransfer link. You get JPG, "
         "transparent PNG or WebP, TIFF, or a layered PSD with paths, named and sized the way you ask."),
        ("Can you handle a whole catalog?",
         "Yes. Our own team of {team_size} retouchers can edit up to {daily_capacity} photos a day, with the same "
         "crop, margins, background and color for every product."),
        ("Do you use AI or automatic tools?",
         "Only for rough first steps, like a first selection. The cutout, the cleanup and the final look are done by "
         "hand in Photoshop, and a second person checks every photo at 200% before it is sent back."),
    ],
    "masking": [
        ("What is image masking?",
         "A way of cutting a subject out of its background by building the edge from the photo itself, instead of "
         "drawing it as a path. It keeps single hairs, fur, lace and the transparency of glass, which a path can't."),
        ("Do I need masking or a clipping path?",
         "A clipping path for hard, clear edges like shoes, furniture or electronics; masking for hair, fur, fluffy or "
         "see-through parts. Many photos need both, and we use each where it fits."),
        ("Can glass stay see-through on a new background?",
         "Yes. Glass and clear plastic are masked so the new background shows through them, and their own highlights "
         "and reflections are kept."),
        ("How much does image masking cost?",
         "It's priced per photo by how much soft edge there is: a model with long, loose hair takes longer than a "
         "bottle. You get the exact price with your free test, and it is lower for big batches."),
        ("Do you use AI or automatic tools?",
         "Only for a rough first selection. Every edge is then refined by hand in Photoshop and checked by a second "
         "person at 200% on dark and light backgrounds."),
    ],
    "clothing": [
        ("What do I need to shoot for ghost mannequin photos?",
         "A front photo of the garment on the mannequin and a photo of the inside back of the neck with the label, "
         "both with the same light and camera position. Our ghost mannequin photography guide shows the setup."),
        ("Can you make the other colors of a style from one photo?",
         "Yes. Shoot one color and send us the color codes or swatches of the others. We change the color and keep "
         "the fabric texture, folds and shadows."),
        ("Do you remove wrinkles and lint?",
         "Yes. Packing creases are smoothed and lint, threads, dust and pins removed, while the fabric keeps its own "
         "texture and drape."),
        ("How long does a collection take?",
         "Most batches are back in 24 hours. For a full seasonal collection we agree a delivery date before we "
         "start, and can edit up to {daily_capacity} photos a day."),
        ("Will our unreleased collection stay private?",
         "Yes. Only our own employees see your photos, we sign your NDA before you send anything, we never post "
         "them, and we delete them 30 days after delivery."),
    ],
}


# ---------- guides ----------

GUIDES = [
    {
        "slug": "amazon-product-image-requirements",
        "title": "Amazon product image requirements: a checklist",
        "seo_title": "Amazon Product Image Requirements: 2026 Checklist",
        "description": "Amazon's main image rules in one checklist: pure white RGB 255, 85% fill, size for zoom, "
                       "file types, and what gets listings suppressed.",
        "lead": "What your main image and the other photos need before Amazon accepts them, and how to check "
                "each point yourself.",
        "published": date(2026, 12, 22),
        "updated": date(2026, 12, 22),
        "image": "/static/img/work/cap-background-after.webp",
        "services": ["background-removal", "shadows-and-reflections", "color-correction"],
    },
    {
        "slug": "clipping-path-vs-background-removal",
        "title": "Clipping path vs background removal vs image masking",
        "seo_title": "Clipping Path vs Background Removal vs Image Masking",
        "description": "What a clipping path is, how it differs from background removal and image masking, and "
                       "which one your product photos need.",
        "lead": "Three ways to take a product off its background. They sound the same, they are priced "
                "differently, and each one suits different photos.",
        "published": date(2026, 12, 22),
        "updated": date(2026, 12, 22),
        "image": "/static/img/work/mower-clipping-after.webp",
        "services": ["clipping-path", "background-removal"],
    },
    {
        "slug": "white-background-product-photos",
        "title": "How to get white background product photos",
        "seo_title": "White Background Product Photos: Shoot, Edit, Check",
        "description": "How to shoot and edit product photos on a pure white background (#FFFFFF), and how to "
                       "check the white before you upload.",
        "lead": "Why marketplaces ask for pure white, how to light for it, how to finish it in Photoshop, and "
                "a 30-second test for grey patches.",
        "published": date(2026, 12, 22),
        "updated": date(2026, 12, 22),
        "image": "/static/img/work/notebooks-background-after.webp",
        "services": ["background-removal", "shadows-and-reflections"],
    },
    {
        "slug": "ghost-mannequin-photography",
        "title": "Ghost mannequin photography: how to shoot it",
        "seo_title": "Ghost Mannequin Photography: How to Shoot and Edit",
        "description": "How to shoot clothing for the ghost mannequin (invisible mannequin) effect: setup, the "
                       "shots you need, lighting, and how the photos are put together.",
        "lead": "The hollow, 3D look of clothing in online stores comes from two or three photos put together. "
                "Here is how to shoot them so the edit looks real.",
        "published": date(2026, 12, 22),
        "updated": date(2026, 12, 22),
        "image": "/static/img/work/tee-ghost-after.webp",
        "services": ["ghost-mannequin", "color-correction"],
    },
]

GUIDES += [
    {
        "slug": "shopify-product-image-size",
        "title": "Shopify product image size: what to upload",
        "seo_title": "Shopify Product Image Size: 2048 x 2048 and the Rules",
        "description": "The Shopify product image size that displays best (2048 x 2048), the 5000 px and 20 MB "
                       "limits, file types, aspect ratio and a checklist before you upload.",
        "lead": "What Shopify itself says about product photos, what to add on top so your collection pages line "
                "up, and a checklist to run before you upload.",
        "published": date(2026, 12, 30),
        "updated": date(2026, 12, 30),
        "image": "/static/img/work/skincare-color-after.webp",
        "services": ["background-removal", "shadows-and-reflections", "color-correction"],
    },
    {
        "slug": "hair-masking-photoshop",
        "title": "How to cut out hair in Photoshop (hair masking)",
        "seo_title": "Hair Masking in Photoshop: Cut Out Hair Step by Step",
        "description": "How to cut out hair in Photoshop with Select and Mask, Refine Hair and channel masking, "
                       "remove the color fringe, and check the edge before you deliver.",
        "lead": "Hair is the hardest thing to cut out. Here's how to mask it so every strand stays and nothing "
                "looks pasted on.",
        "published": date(2026, 12, 30),
        "updated": date(2026, 12, 30),
        "image": "/static/img/work/denim-portrait-beauty-after.webp",
        "services": ["background-removal", "beauty-retouching", "clipping-path"],
    },
    {
        "slug": "product-drop-shadow",
        "title": "How to add a natural drop shadow to product photos",
        "seo_title": "Product Drop Shadow in Photoshop: Natural, Not Floating",
        "description": "How to add a realistic drop shadow, contact shadow and reflection to product photos in "
                       "Photoshop, and keep them the same across a whole catalog.",
        "lead": "Photoshop's Drop Shadow effect makes products float. Here's how to build a shadow that puts them "
                "back on the ground.",
        "published": date(2026, 12, 30),
        "updated": date(2026, 12, 30),
        "image": "/static/img/work/perfume-shadow-after.webp",
        "services": ["shadows-and-reflections", "background-removal"],
    },
    {
        "slug": "flat-lay-photography",
        "title": "Flat lay photography for clothing: how to shoot and edit",
        "seo_title": "Flat Lay Photography for Clothing: Shoot and Edit",
        "description": "How to shoot clothing flat lays: gear, styling, camera and light, how the photos are edited, "
                       "and when to use flat lay instead of ghost mannequin.",
        "lead": "Clothing laid flat and shot from above: quick to set up, but easy to get wrong. Here's how to make "
                "a whole collection look shaped and consistent.",
        "published": date(2026, 12, 30),
        "updated": date(2026, 12, 30),
        "image": "/static/img/work/shirt-color-after.webp",
        "services": ["background-removal", "color-correction", "ghost-mannequin"],
    },
]

GUIDES_BY_SLUG = {g["slug"]: g for g in GUIDES}


def guides_for_service(slug):
    return [g for g in GUIDES if slug in g["services"]]
