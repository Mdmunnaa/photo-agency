"""
The studio address in HQ: mail to hello@ is stored as conversations (copies still go to everyone's
own inbox), and staff reply or write new mail from HQ. Sending goes through the normal email backend
(Amazon SES on the live site).
"""
import email
import email.policy
import html
import logging
import re
from dataclasses import dataclass
from email.utils import formataddr, getaddresses, make_msgid, parseaddr

from django.conf import settings
from django.contrib.auth.models import User
from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.core.mail import EmailMultiAlternatives
from django.template.loader import render_to_string
from django.templatetags.static import static
from django.utils import timezone
from django.utils.text import get_valid_filename

from .emails import paragraphs_html
from .models import MailAttachment, MailMessage, MailSettings, MailThread

log = logging.getLogger(__name__)
MAX_BODY = 200_000
MAX_HTML = 1_000_000
REPLY_PREFIX = re.compile(r"^\s*((re|fw|fwd|aw|sv|antw)\s*(\[\d+\])?\s*:\s*)+", re.I)


def subject_key(subject):
    return REPLY_PREFIX.sub("", subject or "").strip().lower()[:255]


def _html_to_text(markup):
    markup = re.sub(r"(?is)<(script|style|head)[^>]*>.*?</\1>", "", markup)
    markup = re.sub(r"(?i)<br\s*/?>|</p>|</div>|</li>|</tr>|</h\d>", "\n", markup)
    text = html.unescape(re.sub(r"<[^>]+>", "", markup))
    return re.sub(r"\n{3,}", "\n\n", re.sub(r"[ \t]+\n", "\n", text)).strip()


def parse(raw):
    """The parts of a raw email HQ needs. Pure Python, so it's tested without Cloudflare."""
    msg = email.message_from_bytes(raw, policy=email.policy.default)
    name, address = parseaddr(str(msg.get("Reply-To") or msg.get("From") or ""))
    from_name, from_email = parseaddr(str(msg.get("From") or ""))
    text_part = msg.get_body(preferencelist=("plain",))
    html_part = msg.get_body(preferencelist=("html",))
    html_body = html_part.get_content() if html_part is not None else ""
    if text_part is not None:
        body = text_part.get_content()
    elif html_body:
        body = _html_to_text(html_body)
    else:
        body = ""
    # Every file in the mail, nested ones too; pictures shown inside the HTML keep their Content-ID.
    attachments = []
    bodies = {id(p) for p in (text_part, html_part) if p is not None}
    for part in msg.walk():
        if part.is_multipart() or id(part) in bodies:
            continue
        filename = part.get_filename()
        if part.get_content_maintype() == "text" and not filename and part.get_content_disposition() != "attachment":
            continue  # another version of the message text, not a file
        data = part.get_payload(decode=True) or b""
        cid = str(part.get("Content-ID") or "").strip().strip("<>")[:255]
        if data:
            attachments.append((filename or ("picture" if cid else "attachment"), part.get_content_type(), data, cid))
    return {
        "from_email": (address or from_email).lower(),
        "from_name": (name or from_name)[:120],
        "to": ", ".join(a for _, a in getaddresses([str(msg.get("To") or "")]) if a),
        "cc": ", ".join(a for _, a in getaddresses([str(msg.get("Cc") or "")]) if a),
        "subject": str(msg.get("Subject") or "")[:255],
        "body": body.strip()[:MAX_BODY],
        "html": html_body[:MAX_HTML] if len(html_body) <= MAX_HTML else "",
        "message_id": str(msg.get("Message-ID") or "").strip()[:255],
        "in_reply_to": str(msg.get("In-Reply-To") or "").strip()[:255],
        "references": str(msg.get("References") or "").strip(),
        "attachments": attachments,
    }


def _thread_for(data):
    refs = re.findall(r"<[^>]+>", f"{data['in_reply_to']} {data['references']}")
    if refs:
        known = MailMessage.objects.filter(message_id__in=refs, thread__isnull=False).select_related("thread").first()
        if known:
            return known.thread
    key = subject_key(data["subject"])
    thread = MailThread.objects.filter(contact_email=data["from_email"], subject_key=key, archived=False).first()
    return thread or MailThread.objects.create(
        subject=data["subject"] or "(no subject)", subject_key=key,
        contact_email=data["from_email"], contact_name=data["from_name"],
    )


def receive(raw):
    """Store one incoming email. Returns the MailMessage."""
    data = parse(raw)
    if data["message_id"] and MailMessage.objects.filter(message_id=data["message_id"], direction=MailMessage.IN).exists():
        return MailMessage.objects.filter(message_id=data["message_id"]).first()  # delivered twice
    thread = _thread_for(data)
    now = timezone.now()
    message = MailMessage.objects.create(
        thread=thread, direction=MailMessage.IN, created=now,
        **{k: data[k] for k in ("from_email", "from_name", "to", "cc", "subject", "body", "html", "message_id", "in_reply_to", "references")},
    )
    for name, content_type, content, cid in data["attachments"]:
        try:
            key = default_storage.save(f"mail/{message.pk}/{get_valid_filename(name) or 'file'}", ContentFile(content))
            MailAttachment.objects.create(
                message=message, name=name[:255], key=key, size=len(content), content_type=content_type[:120], content_id=cid,
            )
        except Exception:  # noqa: BLE001 - keep the mail even if a file can't be stored
            log.exception("Couldn't store attachment %s of mail %s", name, message.pk)
    report = is_delivery_report(data)
    MailThread.objects.filter(pk=thread.pk).update(unread=not report, archived=report, last_at=now)
    return message


def is_delivery_report(data):
    """A "couldn't deliver" report from a mail server. HQ already notes bounces in their conversation."""
    sender = (data.get("from_email") or "").lower()
    return sender.startswith(("mailer-daemon@", "postmaster@")) and "deliver" in (data.get("subject") or "").lower()


def studio_from():
    return settings.DEFAULT_FROM_EMAIL


# ---------- Which of our addresses a mail goes out from ----------

def studio_sender():
    """The team address (hello@), there for everyone; made the first time it's needed."""
    from .models import MailSender

    address = parseaddr(settings.DEFAULT_FROM_EMAIL)[1].lower() or settings.STUDIO["email"]
    sender = MailSender.objects.filter(email__iexact=address).first()
    if sender is None:
        sender = MailSender.objects.create(email=address, everyone=True)
    return sender


def senders_for(user):
    """The addresses this person may send from: all of them for the master admin (a superuser)."""
    from django.db.models import Q

    from .models import MailSender

    studio_sender()
    senders = MailSender.objects.all()
    if not (user and user.is_superuser):
        senders = senders.filter(Q(everyone=True) | Q(users=user)).distinct()
    return list(senders.order_by("position", "email"))


def from_header(sender):
    """How the sender shows in the client's inbox: "Matilda from Zen Edits" or just "Zen Edits"."""
    studio = settings.STUDIO["name"]
    if sender is None:
        return settings.DEFAULT_FROM_EMAIL
    return formataddr((f"{sender.name} from {studio}" if sender.name else studio, sender.email))


def default_sender(thread, user, allowed=None):
    """The address to reply from: the one this conversation last went out from, or the one they wrote
    to, so the client keeps hearing from the same address; otherwise the team address."""
    allowed = allowed if allowed is not None else senders_for(user)
    by_email = {s.email.lower(): s for s in allowed}
    if thread is not None:
        last_out = thread.messages.filter(direction=MailMessage.OUT).order_by("-created", "-id").first()
        if last_out and last_out.from_email.lower() in by_email:
            return by_email[last_out.from_email.lower()]
        for msg in thread.messages.filter(direction=MailMessage.IN).order_by("-created", "-id")[:5]:
            for _name, address in getaddresses([msg.to or "", msg.cc or ""]):
                if address.lower() in by_email:
                    return by_email[address.lower()]
    studio = parseaddr(settings.DEFAULT_FROM_EMAIL)[1].lower()
    return by_email.get(studio) or (allowed[0] if allowed else None)


def pick_sender(user, sender_id, thread=None):
    """The sender chosen on the form, if this person may use it; else the default one."""
    allowed = senders_for(user)
    for sender in allowed:
        if str(sender.pk) == str(sender_id or ""):
            return sender
    return default_sender(thread, user, allowed)


# Text like [price] in a template is for the sender to fill in; mail isn't sent while any is left.
PLACEHOLDER = re.compile(r"\[[a-z][a-z0-9 ,/'-]{0,40}\]", re.IGNORECASE)
LOGO = "img/email-logo.png"
SIGN_OFF = re.compile(r"^[^\n]{2,30},$")


WROTE = re.compile(r"^(on\b.{4,300}\bwrote:|-{2,} ?(original|forwarded) message ?-{2,})$", re.IGNORECASE)


def split_quote(body):
    """The new part of a plain-text mail, and the earlier mail quoted under it (shown folded in HQ)."""
    lines = (body or "").splitlines()
    for i, line in enumerate(lines):
        stripped = line.strip()
        if WROTE.match(stripped) or (stripped.startswith(">") and all(not l.strip() or l.lstrip().startswith(">") for l in lines[i:])):
            return "\n".join(lines[:i]).strip(), "\n".join(lines[i:]).strip()
        # "On ..., X <x@y> wrote:" is often wrapped over two lines.
        if i + 1 < len(lines) and stripped.lower().startswith("on ") and WROTE.match(f"{stripped} {lines[i + 1].strip()}"):
            return "\n".join(lines[:i]).strip(), "\n".join(lines[i:]).strip()
    return (body or "").strip(), ""


def preview_text(body, limit=160):
    """One line for the inbox list: the new text only, without signature, quotes or long links."""
    text = split_quote((body or "").split("\n-- \n")[0])[0]
    text = re.sub(r"https?://\S+", "", text)
    return re.sub(r"\s+", " ", text).strip()[:limit]


def unfilled(*texts):
    """Bracketed blanks still left in a template, e.g. ['[price]']."""
    return sorted({m for t in texts for m in PLACEHOLDER.findall(t or "")})


def person_name(email, known=""):
    """The person's full name if HQ knows it: the thread's name, else their client account's."""
    if known.strip():
        return known.strip()
    user = User.objects.filter(email__iexact=email or "").first() if email else None
    return user.get_full_name().strip() if user else ""


def sender_name(user):
    name = user.get_full_name().strip() if user else ""
    return name or f"The {settings.STUDIO['name']} team"


@dataclass
class Composed:
    subject: str
    text: str  # what goes out as the plain-text part
    html: str  # empty for plain mail
    stored: str  # what HQ keeps and shows: the message and its button, without signature or quote


OPT_OUT = "Not the right person, or not interested? Just reply and say so, and we won't email you again."


# How a mail from HQ looks: the designed layout (logo, card, button), a simple one that reads like a typed
# mail (Gmail is more likely to put it under Primary), or plain text only.
STYLES = [("designed", "Designed: logo, card and button"), ("simple", "Simple: like a typed mail"), ("plain", "Plain text only")]
STYLE_TEMPLATES = {"designed": "hq/email/direct_branded.html", "simple": "hq/email/direct.html"}


def compose(*, user, body, subject="", button_text="", button_url="", name="", quote=None, design=True, signer="", first_contact=False, style=None):
    """Build an email from HQ: {name} filled in, button, signature, and the mail being answered quoted under it.
    `signer` is the name to sign with when the mail goes out from a named address (like Matilda).
    `first_contact`: they haven't written to us yet, so the mail says how to stop hearing from us."""
    studio = settings.STUDIO
    first = (name.split() or ["there"])[0]
    body = (body or "").replace("{name}", first).strip()
    subject = (subject or "").replace("{name}", first).strip()
    button = (button_text.strip(), button_url.strip()) if (button_text or "").strip() and (button_url or "").strip() else None
    site = studio["site_url"].rstrip("/")
    sender = signer or sender_name(user)
    # A short last line like "Best regards," stays at the end, after the button, right above the name.
    parts = [p for p in re.split(r"\n\s*\n", body) if p.strip()]
    closing = parts.pop() if button and len(parts) > 1 and SIGN_OFF.match(parts[-1].strip()) else ""
    main = "\n\n".join(parts)
    stored = main + (f"\n\n{button[0]}: {button[1]}" if button else "") + (f"\n\n{closing}" if closing else "")
    text = f"{stored}\n\n-- \n{sender}\n{studio['name']}\n{site}/"
    if first_contact:
        text += f"\n\n{OPT_OUT}"
    text += f"\n{studio['name']} is run by {studio['legal_entity']}, {studio['postal_address']}."
    quote_head = ""
    if quote is not None:
        quote_head = f"On {timezone.localtime(quote.created):%a, %d %b %Y at %H:%M}, {quote.from_name or quote.from_email} wrote:"
        text += f"\n\n{quote_head}\n" + "\n".join(f"> {line}" for line in quote.body[:4000].splitlines())
    style = style if style in STYLE_TEMPLATES or style == "plain" else ("designed" if design else "plain")
    html = ""
    if style != "plain":
        html = render_to_string(STYLE_TEMPLATES[style], {
            "subject": subject,
            "paragraphs": paragraphs_html(main),
            "closing": closing,
            "button_text": button[0] if button else "",
            "button_url": button[1] if button else "",
            "sender": sender,
            "quote_head": quote_head,
            "quote": paragraphs_html(quote.body[:4000]) if quote is not None else [],
            "first_contact": first_contact,
            **email_context(),
        })
    return Composed(subject, text, html, stored)


def email_context():
    """What every branded email layout needs: the studio, its address and the logo's full URL."""
    site = settings.STUDIO["site_url"].rstrip("/")
    return {"STUDIO": settings.STUDIO, "site_url": site, "site_host": site.split("//")[-1], "logo": site + static(LOGO)}


def send(thread, user, body, files=(), subject=None, to=None, button_text="", button_url="", design=True, sender=None, style=None):
    """Send a reply in a thread (or the first mail of a new one), from `sender` (one of our addresses;
    the default one if not given). Raises if the email service refuses."""
    sender = sender or default_sender(thread, user)
    last_in = thread.messages.filter(direction=MailMessage.IN).last()
    if subject is None:
        subject = thread.subject if REPLY_PREFIX.match(thread.subject or "") else f"Re: {thread.subject}"
    to = to or thread.contact_email
    built = compose(
        user=user, body=body, subject=subject, button_text=button_text, button_url=button_url,
        name=person_name(to, thread.contact_name), quote=last_in, design=design, signer=sender.name if sender else "",
        first_contact=last_in is None, style=style,
    )
    domain = settings.STUDIO["site_url"].split("//")[-1].strip("/") or "zenedits.com"
    message_id = make_msgid(domain=domain)
    headers = {"Message-ID": message_id}
    if last_in and last_in.message_id:
        headers["In-Reply-To"] = last_in.message_id
        headers["References"] = f"{last_in.references} {last_in.message_id}".strip()
    mail = EmailMultiAlternatives(built.subject, built.text, from_header(sender), [to], headers=headers)
    if built.html:
        mail.attach_alternative(built.html, "text/html")
    stored = []
    for upload in files:
        content = upload.read()
        mail.attach(upload.name, content, getattr(upload, "content_type", None) or "application/octet-stream")
        stored.append((upload.name, getattr(upload, "content_type", "") or "", content))
    mail.send()
    now = timezone.now()
    message = MailMessage.objects.create(
        thread=thread, direction=MailMessage.OUT, from_email=parseaddr(from_header(sender))[1], from_name=parseaddr(from_header(sender))[0],
        to=to, subject=built.subject, body=built.stored, html=built.html, message_id=message_id,
        in_reply_to=headers.get("In-Reply-To", ""), references=headers.get("References", ""), sent_by=user, created=now,
    )
    for name, content_type, content in stored:
        key = default_storage.save(f"mail/{message.pk}/{get_valid_filename(name) or 'file'}", ContentFile(content))
        MailAttachment.objects.create(message=message, name=name[:255], key=key, size=len(content), content_type=content_type[:120])
    MailThread.objects.filter(pk=thread.pk).update(last_at=now, unread=False, archived=False, replying_by=None, replying_at=None)
    # The first person to answer looks after the conversation, unless someone already does.
    MailThread.objects.filter(pk=thread.pk, assigned_to__isnull=True).update(assigned_to=user)
    return message


def forward_addresses():
    return MailSettings.load().addresses()
