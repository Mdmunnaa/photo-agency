"""
What AI assistants and their crawlers read about the studio.

- /llms.txt: a plain summary of who we are, what we do and what it costs, with links to the
  pages that say more (the llms.txt convention: https://llmstxt.org). Built from the same
  services, prices and FAQ the site shows, so it never says something the pages don't.
- Markdown for agents: a request that asks for text/markdown (Accept header) gets the page's
  main content as Markdown instead of HTML, which AI tools read with far fewer tokens. Browsers
  never ask for it, so people always get the normal page.
"""
import re
from html import unescape
from html.parser import HTMLParser
from urllib.parse import urljoin

from django.conf import settings
from django.http import HttpResponse
from django.urls import reverse
from django.utils.cache import patch_vary_headers

from .middleware import _SKIP_PREFIXES

MARKDOWN = "text/markdown; charset=utf-8"


# ---------- /llms.txt ----------

def _usd(value):
    from .templatetags.studio_tags import usd

    return usd(value)


def _clean(text):
    return re.sub(r"\s+", " ", str(text or "")).strip()


def llms_text():
    from .content import GUIDES
    from .models import FAQ
    from .views import active_services, lowest_price

    studio = settings.STUDIO
    site = studio["site_url"].rstrip("/")
    name = studio["name"]

    def url(view, *args):
        return site + reverse(view, args=args)

    services = list(active_services())
    lowest = lowest_price()
    lines = [
        f"# {name}",
        "",
        f"> {name} is a photo editing studio in {studio['location']}. A team of {studio['team_size']} retouchers, "
        "employed and trained in the studio, edits product, clothing, jewelry and portrait photos by hand in "
        "Photoshop for online stores, photographers and agencies, mainly in the United States, the United Kingdom "
        "and Europe.",
        "",
        f"{name} is a done-for-you editing service, not a photo editing app or software.",
        "",
        "## Key facts",
        "",
        f"- Website: {site}/",
        f"- Email: {studio['email']}",
    ]
    if lowest is not None:
        lines.append(f"- Price: per photo, in US dollars, from {_usd(lowest)}. The exact price depends on how "
                     "complex the photo is and comes with a free test; steady monthly volume costs less.")
    lines += [
        "- Turnaround: most batches within 24 hours, 12 hours on request (rush). Very large batches get an "
        "agreed date before work starts.",
        f"- Capacity: up to {studio['daily_capacity']} photos a day across the team.",
        "- Free test: create a free account and send 1 photo; it comes back edited with an exact price for the "
        "rest. No card needed.",
        "- Revisions: free, until the photo matches what was asked for.",
        "- Files in: JPG, PNG, TIFF, PSD and camera RAW. Files out: layered PSD, TIFF, transparent PNG, JPG or WebP.",
        "- How the work is done: automatic tools only for rough first steps; the cutout, cleanup and final check "
        "are done by a person, and a second person checks every file.",
        "- Payment: invoice in US dollars per batch or monthly; card or bank transfer.",
        "- Privacy: photos are never shared or posted without written permission; files are deleted 30 days "
        "after delivery; NDAs are signed on request.",
        "- Agencies: white-label work to each end client's style guide, with one invoice a month.",
        f"- Time zone: Bangladesh Standard Time (GMT+6). Languages: English, Bengali.",
        f"- Business: run by {studio['legal_entity']}, a registered business in Bangladesh. Founded 2026.",
        "",
        "## Services",
        "",
    ]
    for s in services:
        price = f" From {_usd(s.from_price)} per photo." if s.from_price is not None else ""
        lines.append(f"- [{s.title}]({site}{s.get_absolute_url()}): {_clean(s.summary)}{price} "
                     f"Delivered as: {_clean(s.deliverables)}. Turnaround: {_clean(s.turnaround)}.")
    lines += [
        "",
        "## Pages",
        "",
        f"- [Pricing]({url('studio:pricing')}): starting prices per photo and what makes a photo simple, medium or complex",
        f"- [Free test]({url('studio:free_test')}): send 1 photo, get it back edited free",
        f"- [Photo editing for agencies]({url('studio:outsourcing')}): white-label outsourcing for studios and agencies",
        f"- [Product photo editing]({url('studio:product_photo_editing')}): editing for online store product photos",
        f"- [Clothing photo editing]({url('studio:clothing_photo_editing')}): ghost mannequin, flat lay and model photos",
        f"- [Image masking]({url('studio:image_masking')}): hair, fur, lace and glass cut out by hand with natural edges",
        f"- [Our work]({url('studio:work')}): before and after examples edited by the team",
        f"- [How we work]({url('studio:process')}): how photos are sent, edited, checked and delivered",
        f"- [About]({url('studio:about')}): who we are and where the studio is",
        f"- [FAQ]({url('studio:faq')}): questions about files, pricing, privacy and turnaround",
        f"- [Contact]({url('studio:contact')}): email and contact form",
        "",
        "## Guides",
        "",
    ]
    for g in GUIDES:
        lines.append(f"- [{g['title']}]({url('studio:guide_detail', g['slug'])}): {_clean(g['description'])}")
    faqs = list(FAQ.objects.all())
    if faqs:
        lines += ["", "## Questions and answers", ""]
        for f in faqs:
            lines += [f"### {_clean(f.question)}", "", _clean(f.answer), ""]
    lines += [
        "",
        "## Optional",
        "",
        f"- [Privacy policy]({url('studio:privacy')})",
        f"- [Terms]({url('studio:terms')})",
        f"- [Refund and revision policy]({url('studio:refunds')})",
        "",
    ]
    return "\n".join(lines).replace("\n\n\n", "\n\n")


def llms_txt(request):
    response = HttpResponse(llms_text(), content_type="text/plain; charset=utf-8")
    response["Cache-Control"] = "public, max-age=3600"
    response["X-Robots-Tag"] = "noindex"  # for AI tools to read; the real pages are what search shows
    return response


# ---------- Markdown for agents ----------

def _q(accept, wanted):
    """The quality the Accept header gives one media type (0 if not listed)."""
    best = 0.0
    for part in accept.split(","):
        bits = [b.strip() for b in part.split(";")]
        if bits[0].lower() != wanted:
            continue
        q = 1.0
        for b in bits[1:]:
            if b.lower().startswith("q="):
                try:
                    q = float(b[2:])
                except ValueError:
                    q = 0.0
        best = max(best, q)
    return best


def wants_markdown(accept):
    """True when the client names text/markdown at least as high as HTML. Browsers never do."""
    if not accept:
        return False
    markdown = max(_q(accept, "text/markdown"), _q(accept, "text/x-markdown"))
    if markdown <= 0:
        return False
    return markdown >= _q(accept, "text/html")


SKIP_TAGS = {"script", "style", "svg", "noscript", "template", "form", "button", "select", "textarea",
             "iframe", "canvas", "video", "audio", "picture", "nav", "dialog"}
VOID_TAGS = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"}
# Screen furniture around the before/after sliders: labels and hints that only make sense on screen.
SKIP_CLASSES = {"compare__tag", "compare__line", "sample-chip", "lab__readout", "lab__stage-foot", "reel__hint"}
INLINE_GAP_TAGS = {"span", "small", "a", "output", "time"}
BLOCK_TAGS = {"p", "div", "section", "article", "aside", "header", "footer", "main", "ul", "ol", "li", "dl",
              "dt", "dd", "table", "thead", "tbody", "tr", "blockquote", "figure", "figcaption", "h1", "h2",
              "h3", "h4", "h5", "h6", "details", "summary"}


class _Markdown(HTMLParser):
    """Turns the <main> part of one of our pages into Markdown. Small on purpose: it only has to
    handle the markup these templates use (headings, paragraphs, lists, links, tables, bold)."""

    def __init__(self, base):
        super().__init__(convert_charrefs=True)
        self.base = base
        self.title = ""
        self.description = ""
        self._in_title = False
        self.depth_main = 0  # >0 while inside <main>
        self.skip = []  # tags we are skipping inside, innermost last
        self.blocks = []  # finished lines
        self.line = []  # pieces of the line being built
        self.prefix = ""
        self.links = []  # (start index in self.line, href)
        self.lists = []
        self.row = None  # cells of the table row being read
        self.cell = None
        self.table_rows = 0
        self.em = []  # for each open <em>/<i>: whether it printed an underscore

    # -- helpers --
    def _flush(self):
        text = re.sub(r"[ \t]+", " ", "".join(self.line)).strip()
        if text:
            self.blocks.append(self.prefix + text)
        self.line, self.prefix, self.links = [], "", []

    def _out(self, text):
        if self.cell is not None:
            self.cell.append(text)
        else:
            self.line.append(text)

    # -- parser hooks --
    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "title":
            self._in_title = True
        if tag == "meta" and attrs.get("name") == "description":
            self.description = _clean(attrs.get("content"))
        if tag == "main":
            self.depth_main += 1
            return
        if not self.depth_main:
            return
        classes = set((attrs.get("class") or "").split())
        hidden = ("hidden" in attrs or attrs.get("aria-hidden") == "true" or attrs.get("data-agent") == "skip"
                  or "data-viewport-status" in attrs or classes & SKIP_CLASSES)
        if self.skip or tag in SKIP_TAGS or hidden:
            if tag not in VOID_TAGS:
                self.skip.append(tag)
            return
        if tag in BLOCK_TAGS and self.cell is None:
            self._flush()
        if tag in INLINE_GAP_TAGS:
            # Two spans side by side on screen ("From $0.50" "What's included") need a space in text.
            target = self.cell if self.cell is not None else self.line
            last = "".join(target[-1:])[-1:]
            if last and not last.isspace() and last not in "([/\"'":
                target.append(" ")
        if tag in ("h1", "h2", "h3", "h4", "h5", "h6"):
            self.prefix = "#" * int(tag[1]) + " "
        elif tag in ("ul", "ol"):
            self.lists.append(tag)
        elif tag == "li":
            self.prefix = "  " * max(0, len(self.lists) - 1) + "- "
        elif tag in ("dt", "summary"):
            self.prefix = "**"
        elif tag == "blockquote":
            self.prefix = "> "
        elif tag == "tr":
            self.row = []
        elif tag in ("td", "th"):
            self.cell = []
        elif tag in ("strong", "b"):
            self._out("**")
        elif tag in ("em", "i"):
            plain = not attrs.get("class")  # <i class="..."> is an icon, not emphasis
            self.em.append(plain)
            if plain:
                self._out("_")
        elif tag == "br":
            self._out(" ")
        elif tag == "a" and attrs.get("href") and self.cell is None:
            self.links.append((len(self.line), attrs["href"]))
        elif tag == "table":
            self.table_rows = 0

    def handle_endtag(self, tag):
        if tag == "title":
            self._in_title = False
        if tag == "main":
            self._flush()
            self.depth_main = max(0, self.depth_main - 1)
            return
        if not self.depth_main:
            return
        if self.skip:
            if self.skip[-1] == tag:
                self.skip.pop()
            return
        if tag in ("strong", "b"):
            self._out("**")
        elif tag in ("em", "i"):
            if self.em and self.em.pop():
                self._out("_")
        elif tag == "a" and self.links and self.cell is None:
            start, href = self.links.pop()
            text = re.sub(r"\s+", " ", "".join(self.line[start:])).strip()
            href = urljoin(self.base, href)
            if text and not href.startswith(("javascript:", "#")):
                self.line[start:] = [f"[{text}]({href})"]
        elif tag in ("td", "th") and self.cell is not None:
            if self.row is not None:
                self.row.append(re.sub(r"\s+", " ", "".join(self.cell)).replace("|", "/").strip())
            self.cell = None
        elif tag == "tr" and self.row is not None:
            if any(self.row):
                self.blocks.append("| " + " | ".join(self.row) + " |")
                self.table_rows += 1
                if self.table_rows == 1:
                    self.blocks.append("|" + " --- |" * len(self.row))
            self.row = None
        elif tag in ("ul", "ol"):
            self._flush()
            if self.lists:
                self.lists.pop()
        elif tag in ("dt", "summary"):
            self.line.append("**")
            self._flush()
        elif tag in BLOCK_TAGS and self.cell is None:
            self._flush()

    def handle_data(self, data):
        if self._in_title:
            self.title += data
            return
        if not self.depth_main or self.skip:
            return
        self._out(data.replace("\n", " "))

    def markdown(self):
        self._flush()
        body = []
        for line in self.blocks:
            table = line.startswith("|")
            if body and not (table and body[-1].startswith("|")):
                body.append("")
            body.append(line)
        return "\n".join(body).strip()


def html_to_markdown(html, url):
    parser = _Markdown(url)
    parser.feed(html)
    parser.close()
    head = ["---", f"title: {_clean(unescape(parser.title))}"]
    if parser.description:
        head.append(f"description: {parser.description}")
    head += [f"url: {url}", "---", ""]
    return "\n".join(head) + parser.markdown() + "\n"


class MarkdownForAgents:
    """Public pages as Markdown for clients that ask for it in the Accept header."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        eligible = request.method in ("GET", "HEAD") and not request.path.startswith(_SKIP_PREFIXES)
        markdown = eligible and wants_markdown(request.headers.get("Accept", ""))
        response = self.get_response(request)
        if not eligible:
            return response
        is_page = response.status_code == 200 and not response.streaming and \
            response.get("Content-Type", "").startswith("text/html")
        if not is_page:
            return response
        patch_vary_headers(response, ["Accept"])
        if not markdown:
            return response
        site = settings.STUDIO["site_url"].rstrip("/")
        text = html_to_markdown(response.content.decode(response.charset or "utf-8"), site + request.path)
        md = HttpResponse(text, content_type=MARKDOWN, status=200)
        for name in ("Cache-Control", "Vary", "Content-Language", "Link"):
            if name in response:
                md[name] = response[name]
        md["X-Markdown-Tokens"] = str(len(text) // 4)  # rough count, as Cloudflare's version reports
        return md
