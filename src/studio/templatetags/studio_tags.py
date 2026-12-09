"""Small helpers for the public pages: sized photo links and text color on a hue."""
import re

from django import template

register = template.Library()

UNSPLASH = "images.unsplash.com"


def _sized(url, width):
    """Ask Unsplash's image service for a photo at this width (in a modern format)."""
    if not url or UNSPLASH not in url:
        return url
    base, _, query = url.partition("?")
    params = [p for p in query.split("&") if p and not re.match(r"^(w|q|auto|fm|dpr)=", p)]
    params += ["auto=format", f"w={int(width)}", "q=72"]
    return base + "?" + "&".join(params)


@register.filter
def img_w(url, width):
    """{{ item.after_src|img_w:800 }}: the photo at 800px wide when the host can resize it."""
    return _sized(url, width)


@register.filter
def img_srcset(url, widths):
    """{{ url|img_srcset:"400,800,1200" }}: a srcset for resizable photos, empty otherwise."""
    if not url or UNSPLASH not in url:
        return ""
    return ", ".join(f"{_sized(url, w)} {w}w" for w in str(widths).split(","))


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
