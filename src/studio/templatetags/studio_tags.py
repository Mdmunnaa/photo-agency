"""Small helpers for the public pages: sized photo links and text color on a hue."""
import re

from django import template

register = template.Library()

UNSPLASH = "images.unsplash.com"


# Our own work photos live in static/img/work/ as <name>.webp (1600px on the long side), with smaller
# copies made beside them: <name>-w480.webp, <name>-w960.webp, and 4:5 crops <name>-c240x300.webp and
# <name>-c480x600.webp (see the before/after pairs in the admin).
LOCAL_WORK = "/static/img/work/"
LOCAL_WIDTHS = (480, 960)
LOCAL_CROPS = ((240, 300), (480, 600))


def _is_local(url):
    return bool(url) and url.startswith(LOCAL_WORK) and url.endswith(".webp")


def _local_sized(url, width, height=None):
    base = url[: -len(".webp")]
    if height:
        w, h = next(((w, h) for w, h in LOCAL_CROPS if w >= int(width)), LOCAL_CROPS[-1])
        return f"{base}-c{w}x{h}.webp"
    w = next((w for w in LOCAL_WIDTHS if w >= int(width)), None)
    return f"{base}-w{w}.webp" if w else url


def _local_srcset(url, widths):
    picked = {}
    for width in widths:
        w = next((w for w in LOCAL_WIDTHS if w >= width), 1600)
        picked[w] = _local_sized(url, w) if w != 1600 else url
    return ", ".join(f"{src} {w}w" for w, src in sorted(picked.items()))


def _sized(url, width, height=None):
    """Ask Unsplash's image service for a photo at this width (and height, cropped), in a modern format.
    Our own work photos get the nearest ready-made size instead."""
    if _is_local(url):
        return _local_sized(url, width, height)
    if not url or UNSPLASH not in url:
        return url
    base, _, query = url.partition("?")
    params = [p for p in query.split("&") if p and not re.match(r"^(w|h|q|auto|fm|dpr|fit|crop)=", p)]
    params += ["auto=format", "fit=crop", f"w={int(width)}"]
    if height:
        params.append(f"h={int(height)}")
    params.append("q=72")
    return base + "?" + "&".join(params)


@register.filter
def img_w(url, width):
    """{{ item.after_src|img_w:800 }}: the photo at 800px wide when the host can resize it."""
    return _sized(url, width)


@register.filter
def img_srcset(url, widths):
    """{{ url|img_srcset:"400,800,1200" }}: a srcset for resizable photos, empty otherwise."""
    if _is_local(url):
        return _local_srcset(url, [int(w) for w in str(widths).split(",")])
    if not url or UNSPLASH not in url:
        return ""
    return ", ".join(f"{_sized(url, w)} {w}w" for w in str(widths).split(","))


def _wh(size):
    w, _, h = str(size).partition("x")
    return int(w), int(h)


@register.filter
def img_crop(url, size):
    """{{ url|img_crop:"480x600" }}: the photo cropped to exactly this size when the host can."""
    return _sized(url, *_wh(size))


@register.filter
def img_crop_srcset(url, sizes):
    """{{ url|img_crop_srcset:"240x300,480x600" }}: a srcset of cropped sizes, empty for other hosts."""
    if _is_local(url):
        picked = {}
        for size in str(sizes).split(","):
            w, h = _wh(size)
            src = _local_sized(url, w, h)
            picked[int(src.rsplit("-c", 1)[1].split("x")[0])] = src
        return ", ".join(f"{src} {w}w" for w, src in sorted(picked.items()))
    if not url or UNSPLASH not in url:
        return ""
    return ", ".join(f"{_sized(url, *_wh(s))} {_wh(s)[0]}w" for s in str(sizes).split(","))


@register.filter
def on_hue(color):
    """'is-light' when a background color is light enough to need dark text."""
    m = re.fullmatch(r"#?([0-9a-fA-F]{6})", (color or "").strip())
    if not m:
        return ""
    r, g, b = (int(m.group(1)[i:i + 2], 16) / 255 for i in (0, 2, 4))

    def lin(c):
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4

    lum = 0.2126 * lin(r) + 0.7152 * lin(g) + 0.0722 * lin(b)
    # White text needs about 4.5:1 contrast; below that, use ink.
    return "is-light" if (1.05 / (lum + 0.05)) < 4.0 else ""


@register.filter
def usd(amount):
    """A price in dollars: $0.30, $1.50, $2 (whole dollars without cents). Empty for None."""
    if amount is None or amount == "":
        return ""
    from decimal import Decimal

    value = Decimal(str(amount))
    if value == value.to_integral_value():
        return f"${int(value)}"
    return f"${value:.2f}"


# ---------- Structured data for search engines (schema.org JSON-LD) ----------

AREA_SERVED = [
    {"@type": "Country", "name": "United States"},
    {"@type": "Country", "name": "United Kingdom"},
    {"@type": "Place", "name": "European Union"},
]


def _json_ld(data):
    import json

    from django.utils.safestring import mark_safe

    text = json.dumps(data, ensure_ascii=False).replace("</", "<\\/")
    return mark_safe(f'<script type="application/ld+json">{text}</script>')


def _site():
    from django.conf import settings

    return settings.STUDIO, settings.STUDIO.get("site_url", "").rstrip("/")


@register.simple_tag
def org_schema():
    """The studio as a business: name, contact details, where it is and who it serves."""
    studio, site = _site()
    parts = [p.strip() for p in studio.get("location", "").split(",") if p.strip()]
    address = {"@type": "PostalAddress", "addressCountry": "BD" if parts and parts[-1] == "Bangladesh" else (parts[-1] if parts else "")}
    if len(parts) >= 2:
        address["addressLocality"] = parts[0]
    if len(parts) >= 3:
        address["addressRegion"] = parts[1]
    data = {
        "@context": "https://schema.org",
        "@type": "ProfessionalService",
        "@id": f"{site}/#studio",
        "name": studio.get("name"),
        "url": f"{site}/",
        "logo": f"{site}/static/img/logo-512.png",
        "image": f"{site}/static/img/og-image.png",
        "email": studio.get("email"),
        "description": (
            f"{studio.get('name')} is a photo editing studio in {studio.get('location')} whose own team of "
            f"{studio.get('team_size')} retouchers edits product, clothing, jewelry and portrait photos by hand "
            "in Photoshop for online stores, photographers and agencies."
        ),
        "disambiguatingDescription": "A done-for-you photo editing and retouching service, not a photo editing app.",
        "alternateName": [studio.get("name", "").replace(" ", ""), site.split("//")[-1]],
        "foundingDate": "2026",
        "address": address,
        "areaServed": AREA_SERVED,
        "availableLanguage": ["English", "Bengali"],
        "contactPoint": {
            "@type": "ContactPoint",
            "contactType": "customer service",
            "email": studio.get("email"),
            "availableLanguage": ["English", "Bengali"],
        },
        "knowsAbout": [
            "Photo editing", "Clipping path", "Background removal", "Image masking", "Ghost mannequin",
            "Jewelry retouching", "Color correction", "Drop shadow", "Beauty retouching",
        ],
    }
    if studio.get("phone_link"):
        data["telephone"] = studio["phone_link"]
    if studio.get("owner"):
        data["founder"] = {"@type": "Person", "name": studio["owner"]}
    if studio.get("legal_entity"):
        data["parentOrganization"] = {"@type": "Organization", "name": studio["legal_entity"]}
    team = "".join(c for c in str(studio.get("team_size") or "") if c.isdigit())
    if team:
        data["numberOfEmployees"] = {"@type": "QuantitativeValue", "minValue": int(team)}
    if studio.get("social"):
        data["sameAs"] = [url for _, url in studio["social"]]
    return _json_ld(data)


@register.simple_tag
def website_schema():
    """The site itself, so search engines and AI tools tie the name Zen Edits to this address."""
    studio, site = _site()
    return _json_ld({
        "@context": "https://schema.org",
        "@type": "WebSite",
        "@id": f"{site}/#website",
        "name": studio.get("name"),
        "url": f"{site}/",
        "inLanguage": "en",
        "publisher": {"@id": f"{site}/#studio"},
    })


@register.simple_tag
def service_schema(service):
    """One service with its starting prices per photo."""
    studio, site = _site()
    offers = [
        {
            "@type": "Offer",
            "name": price.name,
            "priceCurrency": "USD",
            "price": f"{price.simple:.2f}",
            "priceSpecification": {
                "@type": "UnitPriceSpecification",
                "price": f"{price.simple:.2f}",
                "priceCurrency": "USD",
                "unitText": "photo",
                "description": "Starting price per photo",
            },
        }
        for price in service.prices.all()
    ]
    data = {
        "@context": "https://schema.org",
        "@type": "Service",
        "name": service.title,
        "serviceType": service.title,
        "description": service.summary,
        "url": f"{site}{service.get_absolute_url()}",
        "provider": {"@id": f"{site}/#studio", "@type": "ProfessionalService", "name": studio.get("name")},
        "areaServed": AREA_SERVED,
    }
    if offers:
        data["offers"] = offers
    return _json_ld(data)


@register.simple_tag
def faq_schema(groups):
    """The FAQ page's questions, so Google can show them as rich results."""
    questions = [q for g in groups for q in g["questions"]]
    if not questions:
        return ""
    return _json_ld({
        "@context": "https://schema.org",
        "@type": "FAQPage",
        "mainEntity": [
            {"@type": "Question", "name": q.question, "acceptedAnswer": {"@type": "Answer", "text": q.answer}}
            for q in questions
        ],
    })


@register.simple_tag
def faq_pairs_schema(pairs):
    """FAQ data for a list of (question, answer) pairs written in code (studio/content.py)."""
    if not pairs:
        return ""
    return _json_ld({
        "@context": "https://schema.org",
        "@type": "FAQPage",
        "mainEntity": [
            {"@type": "Question", "name": q, "acceptedAnswer": {"@type": "Answer", "text": a}} for q, a in pairs
        ],
    })


@register.simple_tag
def breadcrumb_schema(*pairs):
    """Breadcrumbs for Google: breadcrumb_schema "Services" "/services/" "Clipping path" "/services/x/"."""
    studio, site = _site()
    trail = [("Home", "/")] + [(pairs[i], pairs[i + 1]) for i in range(0, len(pairs) - 1, 2)]
    return _json_ld({
        "@context": "https://schema.org",
        "@type": "BreadcrumbList",
        "itemListElement": [
            {"@type": "ListItem", "position": n, "name": str(name), "item": f"{site}{url}"}
            for n, (name, url) in enumerate(trail, start=1)
        ],
    })


@register.simple_tag
def article_schema(guide, path):
    """A guide as an Article, written and published by the studio."""
    studio, site = _site()
    return _json_ld({
        "@context": "https://schema.org",
        "@type": "Article",
        "headline": guide["title"],
        "description": guide["description"],
        "image": f"{site}{guide['image']}",
        "datePublished": guide["published"].isoformat(),
        "dateModified": guide["updated"].isoformat(),
        "author": {"@type": "Organization", "@id": f"{site}/#studio", "name": studio.get("name"), "url": f"{site}/"},
        "publisher": {"@id": f"{site}/#studio"},
        "mainEntityOfPage": f"{site}{path}",
        "inLanguage": "en",
    })
