"""
Invoices and receipts as PDF, written by hand.

A PDF library would add megabytes to the Worker and slow every cold start, for one A4 page of
text, lines and boxes. This module writes that page directly: the built-in Helvetica fonts (no
font files), rectangles, lines, the logo as vector shapes, and clickable links.

Text uses the Windows-1252 character set the built-in fonts cover, so names with accents
(é, ü, ñ) print fine; characters outside it print as "?".
"""
import zlib
from datetime import datetime

from django.conf import settings
from django.utils import timezone

W, H = 595.28, 841.89  # A4 in points
LEFT, RIGHT = 48, W - 48

INK = "#14153A"
SLATE = "#565C78"
LINE = "#DCE1EC"
MIST = "#F2F4F9"
BLUE = "#3A5BFF"
SPECTRUM = ["#FF5A4E", "#FFC531", "#1DB97A", "#13A9E0", "#3A5BFF", "#EE3C8F"]

# Advance widths (1/1000 em) of Helvetica and Helvetica-Bold for printable ASCII, from the AFM files.
_REG = [278, 278, 355, 556, 556, 889, 667, 191, 333, 333, 389, 584, 278, 333, 278, 278] + [556] * 10 + [
    278, 278, 584, 584, 584, 556, 1015, 667, 667, 722, 722, 667, 611, 778, 722, 278, 500, 667, 556, 833, 722,
    778, 667, 778, 722, 667, 611, 722, 667, 944, 667, 667, 611, 278, 278, 278, 469, 556, 333, 556, 556, 500,
    556, 556, 278, 556, 556, 222, 222, 500, 222, 833, 556, 556, 556, 556, 333, 500, 278, 556, 500, 722, 500,
    500, 500, 334, 260, 334, 584]
_BOLD = [278, 333, 474, 556, 556, 889, 722, 238, 333, 333, 389, 584, 278, 333, 278, 278] + [556] * 10 + [
    333, 333, 584, 584, 584, 611, 975, 722, 722, 722, 722, 667, 611, 778, 722, 278, 556, 722, 611, 833, 722,
    778, 667, 778, 722, 667, 611, 722, 667, 944, 667, 667, 611, 333, 278, 333, 584, 556, 333, 556, 611, 556,
    611, 556, 333, 611, 611, 278, 278, 556, 278, 889, 611, 611, 611, 611, 389, 556, 333, 611, 556, 778, 556,
    556, 500, 389, 280, 389, 584]


def _rgb(hex_color):
    h = hex_color.lstrip("#")
    return tuple(int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))


def _encode(text):
    raw = str(text).replace("\u2019", "'").replace("\u2018", "'").replace("\u201c", '"').replace("\u201d", '"')
    data = raw.encode("cp1252", "replace")
    return data.replace(b"\\", b"\\\\").replace(b"(", b"\\(").replace(b")", b"\\)").replace(b"\r", b"").replace(b"\n", b" ")


def text_width(text, size, bold=False):
    table = _BOLD if bold else _REG
    total = 0
    for byte in str(text).encode("cp1252", "replace"):
        total += table[byte - 32] if 32 <= byte <= 126 else 556
    return total * size / 1000


def wrap(text, max_width, size, bold=False):
    """Split text into lines no wider than max_width. Existing line breaks are kept."""
    lines = []
    for para in str(text).splitlines() or [""]:
        words, current = para.split(" "), ""
        for word in words:
            trial = f"{current} {word}" if current else word
            if text_width(trial, size, bold) <= max_width or not current:
                current = trial
            else:
                lines.append(current)
                current = word
        lines.append(current)
    return lines


class Page:
    """One A4 page. Coordinates are measured from the top-left corner, in points."""

    def __init__(self):
        self.ops = []
        self.links = []

    def _op(self, text):
        self.ops.append(text.encode("latin-1"))

    def rect(self, x, y, w, h, color):
        self._op("%.3f %.3f %.3f rg %.2f %.2f %.2f %.2f re f" % (*_rgb(color), x, H - y - h, w, h))

    def round_rect(self, x, y, w, h, r, color):
        k = 0.5523 * r
        x0, y0, x1, y1 = x, H - y - h, x + w, H - y
        self._op("%.3f %.3f %.3f rg" % _rgb(color))
        self._op(
            f"{x0 + r:.2f} {y0:.2f} m {x1 - r:.2f} {y0:.2f} l "
            f"{x1 - r + k:.2f} {y0:.2f} {x1:.2f} {y0 + r - k:.2f} {x1:.2f} {y0 + r:.2f} c "
            f"{x1:.2f} {y1 - r:.2f} l {x1:.2f} {y1 - r + k:.2f} {x1 - r + k:.2f} {y1:.2f} {x1 - r:.2f} {y1:.2f} c "
            f"{x0 + r:.2f} {y1:.2f} l {x0 + r - k:.2f} {y1:.2f} {x0:.2f} {y1 - r + k:.2f} {x0:.2f} {y1 - r:.2f} c "
            f"{x0:.2f} {y0 + r:.2f} l {x0:.2f} {y0 + r - k:.2f} {x0 + r - k:.2f} {y0:.2f} {x0 + r:.2f} {y0:.2f} c f"
        )

    def line(self, x1, y1, x2, y2, color=LINE, width=0.8):
        self._op("%.3f %.3f %.3f RG %.2f w %.2f %.2f m %.2f %.2f l S" % (*_rgb(color), width, x1, H - y1, x2, H - y2))

    def text(self, x, y, value, size=10, bold=False, color=INK, align="left"):
        """Write one line; y is the baseline."""
        if align == "right":
            x -= text_width(value, size, bold)
        elif align == "center":
            x -= text_width(value, size, bold) / 2
        font = b"/F2" if bold else b"/F1"
        self.ops.append(
            ("%.3f %.3f %.3f rg " % _rgb(color)).encode() + b"BT " + font
            + (" %.1f Tf %.2f %.2f Td (" % (size, x, H - y)).encode() + _encode(value) + b") Tj ET"
        )

    def lines(self, x, y, values, size=10, bold=False, color=INK, leading=None):
        """Several lines down from baseline y. Returns the baseline after the last one."""
        leading = leading or size * 1.45
        for value in values:
            self.text(x, y, value, size, bold, color)
            y += leading
        return y

    def link(self, x, y, w, h, url):
        """A clickable area (top-left x, y)."""
        self.links.append((x, H - y - h, x + w, H - y, url))

    def logo(self, x, y, size):
        """The app icon: the enso on an ink square, with its yellow anchor (same shapes as favicon.svg)."""
        import math

        s = size / 64
        self.round_rect(x, y, size, size, 15 * s, INK)

        def pt(px, py):
            return x + px * s, H - (y + py * s)

        def arc(cx, cy, r, a0, a1):
            """Cubic Bezier pieces of a circle arc from angle a0 to a1 (degrees, clockwise on screen)."""
            pieces = max(1, math.ceil(abs(a1 - a0) / 90))
            step = (a1 - a0) / pieces
            out = []
            for n in range(pieces):
                t1, t2 = math.radians(a0 + n * step), math.radians(a0 + (n + 1) * step)
                k = 4 / 3 * math.tan((t2 - t1) / 4)
                p0 = (cx + r * math.cos(t1), cy + r * math.sin(t1))
                p3 = (cx + r * math.cos(t2), cy + r * math.sin(t2))
                p1 = (p0[0] - k * r * math.sin(t1), p0[1] + k * r * math.cos(t1))
                p2 = (p3[0] + k * r * math.sin(t2), p3[1] - k * r * math.cos(t2))
                out.append("%.2f %.2f %.2f %.2f %.2f %.2f c" % (*pt(*p1), *pt(*p2), *pt(*p3)))
            return out

        a, b = -22, 282
        start = pt(32 + 22 * math.cos(math.radians(a)), 33 + 22 * math.sin(math.radians(a)))
        inner_b = pt(33.8 + 15.4 * math.cos(math.radians(b)), 31.2 + 15.4 * math.sin(math.radians(b)))
        path = ["1 1 1 rg", "%.2f %.2f m" % start] + arc(32, 33, 22, a, b)
        path += ["%.2f %.2f l" % inner_b] + arc(33.8, 31.2, 15.4, b, a) + ["h f"]
        self._op(" ".join(path))
        self.round_rect(x + 32.04 * s, y + 9.06 * s, 9.5 * s, 9.5 * s, 1.3 * s, "#FFC531")

    def render(self, title):
        content = zlib.compress(b"\n".join(self.ops))
        stamp = timezone.now().strftime("D:%Y%m%d%H%M%SZ")
        objects = [
            b"<< /Type /Catalog /Pages 2 0 R >>",
            b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            None,  # the page, once the links are numbered
            b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>",
            b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>",
            b"<< /Length %d /Filter /FlateDecode >>\nstream\n" % len(content) + content + b"\nendstream",
            b"<< /Title (" + _encode(title) + b") /Author (" + _encode(settings.STUDIO["name"])
            + b") /Creator (" + _encode(settings.STUDIO["name"]) + b") /CreationDate (" + stamp.encode() + b") >>",
        ]
        annots = []
        for x1, y1, x2, y2, url in self.links:
            objects.append(
                b"<< /Type /Annot /Subtype /Link /Rect [%.2f %.2f %.2f %.2f] /Border [0 0 0] /A << /S /URI /URI ("
                % (x1, y1, x2, y2) + _encode(url) + b") >> >>"
            )
            annots.append(b"%d 0 R" % len(objects))
        objects[2] = (
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 %.2f %.2f] /Resources << /Font << /F1 4 0 R /F2 5 0 R >> >>"
            % (W, H) + b" /Contents 6 0 R" + (b" /Annots [" + b" ".join(annots) + b"]" if annots else b"") + b" >>"
        )
        out = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
        offsets = []
        for number, body in enumerate(objects, start=1):
            offsets.append(len(out))
            out += b"%d 0 obj\n" % number + body + b"\nendobj\n"
        xref = len(out)
        out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
        for offset in offsets:
            out += b"%010d 00000 n \n" % offset
        out += b"trailer\n<< /Size %d /Root 1 0 R /Info 7 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, xref)
        return bytes(out)


def _date(value):
    if not value:
        return ""
    if isinstance(value, datetime):
        value = timezone.localtime(value)
    return f"{value.day} {value.strftime('%b %Y')}"


def document_kind(payment):
    return "Receipt" if payment.status == payment.Status.CONFIRMED else "Invoice"


def filename(payment):
    name = settings.STUDIO["name"].replace(" ", "-")
    return f"{name}-{document_kind(payment).lower()}-{payment.number}.pdf"


def payment_pdf(payment, pay_settings):
    """The invoice for a payment request, or its receipt once the money is confirmed."""
    from .models import Payment, Quote

    studio = settings.STUDIO
    project = payment.project
    client = project.client
    quote = payment.quote
    paid = payment.status == Payment.Status.CONFIRMED
    cancelled = payment.status == Payment.Status.CANCELLED
    kind = document_kind(payment)
    page = Page()

    # Colour strip, logo and title
    band = W / len(SPECTRUM)
    for i, color in enumerate(SPECTRUM):
        page.rect(i * band, 0, band + 0.5, 5, color)
    page.logo(LEFT, 40, 34)
    page.text(LEFT + 44, 63, studio["name"], 17, bold=True)
    page.text(RIGHT, 60, kind.upper(), 22, bold=True, align="right")
    page.text(RIGHT, 78, payment.number, 10.5, color=SLATE, align="right")
    label, fill, ink = ("PAID", "#DDF6EA", "#11603F") if paid else (
        ("CANCELLED", MIST, SLATE) if cancelled else ("AMOUNT DUE", "#FFF3CF", "#6B4E00"))
    pill_w = text_width(label, 8.5, True) + 18
    page.round_rect(RIGHT - pill_w, 88, pill_w, 18, 9, fill)
    page.text(RIGHT - pill_w / 2, 100.5, label, 8.5, bold=True, color=ink, align="center")

    # From, billed to, details
    top = 140
    col2, col3 = 232, 404
    page.text(LEFT, top, "FROM", 7.5, bold=True, color=SLATE)
    page.text(col2, top, "BILLED TO", 7.5, bold=True, color=SLATE)
    page.text(col3, top, "DETAILS", 7.5, bold=True, color=SLATE)
    from_lines = [line.strip() for line in (pay_settings.invoice_details or "").splitlines() if line.strip()]
    if not from_lines:
        from_lines = [f"Run by {studio['legal_entity']}", studio.get("postal_address") or studio.get("location", "")]
    from_lines.append(studio["email"])
    y_from = page.lines(LEFT, top + 17, [studio["name"]], 10, bold=True)
    y_from = page.lines(LEFT, y_from, [w for line in from_lines[:6] for w in wrap(line, 170, 9.5)], 9.5, color=SLATE)

    profile = getattr(client, "client_profile", None)
    billed = [client.get_full_name() or client.email]
    if profile and profile.company:
        billed.append(profile.company)
    if client.get_full_name():
        billed.append(client.email)
    y_to = page.lines(col2, top + 17, wrap(billed[0], 160, 10, True)[:2], 10, bold=True)
    y_to = page.lines(col2, y_to, [w for line in billed[1:] for w in wrap(line, 160, 9.5)], 9.5, color=SLATE)

    details = [("Issued", _date(payment.created))]
    if paid:
        details.append(("Paid", _date(payment.confirmed_at)))
    details.append(("Project", project.title))
    if quote:
        details.append(("Quote", quote.number))
    y_det = top + 17
    for name, value in details:
        page.text(col3, y_det, name, 9.5, color=SLATE)
        for i, part in enumerate(wrap(value, RIGHT - col3 - 52, 9.5, True)[:2]):
            page.text(RIGHT, y_det + i * 13, part, 9.5, bold=True, align="right")
            if i:
                y_det += 13
        y_det += 14
    y = max(y_from, y_to, y_det) + 22

    # The line item
    page.rect(LEFT, y, RIGHT - LEFT, 24, MIST)
    page.text(LEFT + 12, y + 15.5, "DESCRIPTION", 7.5, bold=True, color=SLATE)
    page.text(RIGHT - 12, y + 15.5, "AMOUNT (USD)", 7.5, bold=True, color=SLATE, align="right")
    y += 44
    page.text(LEFT + 12, y, payment.label, 11, bold=True)
    page.text(RIGHT - 12, y, payment.amount, 11, bold=True, align="right")
    y += 15
    sub = []
    if payment.note:
        sub.append(payment.note)
    if quote:
        work = f"{quote.photos} photo{'s' if quote.photos != 1 else ''} \u00d7 {quote.price}"
        if quote.extras_cents:
            work += f", {quote.extras_note or 'extras'} {quote.extras}"
        sub.append(f"Photo retouching: {work}. Quote total {quote.total}.")
    for part in [w for line in sub for w in wrap(line, RIGHT - LEFT - 140, 9.5)]:
        page.text(LEFT + 12, y, part, 9.5, color=SLATE)
        y += 13.5
    y += 10
    page.line(LEFT, y, RIGHT, y)

    # Totals
    y += 22
    rows = []
    if quote:
        others = project.payments.filter(status=Payment.Status.CONFIRMED).exclude(pk=payment.pk)
        if paid:  # a receipt shows what was paid before this payment, not after it
            others = others.filter(confirmed_at__lte=payment.confirmed_at)
        before = sum(p.amount_cents for p in others)
        after = max(quote.total_cents - before - (payment.amount_cents if not cancelled else 0), 0)
        rows += [("Quote total", quote.total), ("Paid before", Quote.money(before))]
    rows.append(("Paid" if paid else ("Cancelled" if cancelled else "Amount due"), payment.amount))
    for i, (name, value) in enumerate(rows):
        last = i == len(rows) - 1
        if last:
            y += 6 if len(rows) > 1 else 0
            page.rect(330, y - 15, RIGHT - 330, 26, INK if not cancelled else MIST)
            color = "#FFFFFF" if not cancelled else SLATE
            page.text(342, y + 2, name, 11, bold=True, color=color)
            page.text(RIGHT - 12, y + 2, value, 13, bold=True, color=color, align="right")
            y += 26
        else:
            page.text(342, y, name, 9.5, color=SLATE)
            page.text(RIGHT - 12, y, value, 9.5, bold=True, align="right")
            y += 17
    if quote and not cancelled:
        y += 4
        page.text(342, y + 6, "Left to pay after this", 9.5, color=SLATE)
        page.text(RIGHT - 12, y + 6, Quote.money(after), 9.5, bold=True, align="right")
        y += 20
    y += 26

    # How to pay, or proof of payment
    page.line(LEFT, y, RIGHT, y)
    y += 26
    if paid:
        page.text(LEFT, y, "Payment received", 12, bold=True)
        y += 18
        how = f"{payment.amount} received on {_date(payment.confirmed_at)}"
        if payment.method:
            how += f", by {payment.method_text}"
        if payment.reference:
            how += f" (reference {payment.reference})"
        y = page.lines(LEFT, y, wrap(how + ".", RIGHT - LEFT, 10), 10, color=SLATE)
        y = page.lines(LEFT, y + 4, ["Thank you for working with us."], 10, color=SLATE)
    elif cancelled:
        page.text(LEFT, y, "This payment request was cancelled. Nothing is due on it.", 10.5, color=SLATE)
    else:
        page.text(LEFT, y, "How to pay", 12, bold=True)
        y += 20
        link = payment.pay_link or pay_settings.card_link
        if link:
            page.text(LEFT, y, "Card or PayPal", 10, bold=True)
            shown = link if len(link) <= 70 else link[:67] + "..."
            page.text(LEFT + 110, y, shown, 10, color=BLUE)
            page.link(LEFT + 108, y - 11, text_width(shown, 10) + 4, 15, link)
            y += 20
        if pay_settings.bank_details:
            page.text(LEFT, y, "Bank transfer", 10, bold=True)
            bank_lines = [w for line in pay_settings.bank_details.splitlines() for w in wrap(line, RIGHT - LEFT - 110, 10)]
            y = page.lines(LEFT + 110, y, bank_lines[:9], 10, color=INK, leading=14)
            y += 4
        if not link and not pay_settings.bank_details:
            y = page.lines(LEFT, y, ["We'll send the payment details in your project chat."], 10, color=SLATE)
        y = page.lines(LEFT, y + 4, wrap(f"Please write {payment.number} as the payment reference, then press \"I've paid\" "
                                         "in your project chat so we can confirm it.", RIGHT - LEFT, 9.5), 9.5, color=SLATE)
        if pay_settings.instructions:
            page.lines(LEFT, y + 2, [w for line in pay_settings.instructions.splitlines() for w in wrap(line, RIGHT - LEFT, 9.5)][:4],
                       9.5, color=SLATE)

    # Footer
    page.line(LEFT, H - 62, RIGHT, H - 62)
    page.text(LEFT, H - 44, f"{studio['name']} is run by {studio['legal_entity']}, {studio.get('postal_address') or studio.get('location', '')}.", 8.5, color=SLATE)
    site = studio["site_url"].replace("https://", "").replace("http://", "").rstrip("/")
    page.text(RIGHT, H - 44, f"{site}   {studio['email']}", 8.5, color=SLATE, align="right")
    return page.render(f"{kind} {payment.number}, {studio['name']}")
