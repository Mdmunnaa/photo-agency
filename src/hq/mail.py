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
from email.utils import getaddresses, make_msgid, parseaddr

from django.conf import settings
from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.core.mail import EmailMessage
from django.utils import timezone
from django.utils.text import get_valid_filename

from .models import MailAttachment, MailMessage, MailSettings, MailThread

log = logging.getLogger(__name__)
MAX_BODY = 200_000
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
    if text_part is not None:
        body = text_part.get_content()
    elif html_part is not None:
        body = _html_to_text(html_part.get_content())
    else:
        body = ""
    attachments = []
    for part in msg.iter_attachments():
        data = part.get_payload(decode=True) or b""
        if data:
            attachments.append((part.get_filename() or "attachment", part.get_content_type(), data))
    return {
        "from_email": (address or from_email).lower(),
        "from_name": (name or from_name)[:120],
        "to": ", ".join(a for _, a in getaddresses([str(msg.get("To") or "")]) if a),
        "cc": ", ".join(a for _, a in getaddresses([str(msg.get("Cc") or "")]) if a),
        "subject": str(msg.get("Subject") or "")[:255],
        "body": body.strip()[:MAX_BODY],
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
        **{k: data[k] for k in ("from_email", "from_name", "to", "cc", "subject", "body", "message_id", "in_reply_to", "references")},
    )
    for name, content_type, content in data["attachments"]:
        try:
            key = default_storage.save(f"mail/{message.pk}/{get_valid_filename(name) or 'file'}", ContentFile(content))
            MailAttachment.objects.create(message=message, name=name[:255], key=key, size=len(content), content_type=content_type[:120])
        except Exception:  # noqa: BLE001 - keep the mail even if a file can't be stored
            log.exception("Couldn't store attachment %s of mail %s", name, message.pk)
    MailThread.objects.filter(pk=thread.pk).update(unread=True, archived=False, last_at=now)
    return message


def studio_from():
    return settings.DEFAULT_FROM_EMAIL


def send(thread, user, body, files=(), subject=None, to=None):
    """Send a reply in a thread (or the first mail of a new one). Raises if the email service refuses."""
    last_in = thread.messages.filter(direction=MailMessage.IN).exclude(message_id="").last()
    if subject is None:
        subject = thread.subject if REPLY_PREFIX.match(thread.subject or "") else f"Re: {thread.subject}"
    domain = settings.STUDIO["site_url"].split("//")[-1].strip("/") or "zenedits.com"
    message_id = make_msgid(domain=domain)
    headers = {"Message-ID": message_id}
    if last_in:
        headers["In-Reply-To"] = last_in.message_id
        headers["References"] = f"{last_in.references} {last_in.message_id}".strip()
    mail = EmailMessage(subject, body, studio_from(), [to or thread.contact_email], headers=headers)
    stored = []
    for upload in files:
        content = upload.read()
        mail.attach(upload.name, content, getattr(upload, "content_type", None) or "application/octet-stream")
        stored.append((upload.name, getattr(upload, "content_type", "") or "", content))
    mail.send()
    now = timezone.now()
    message = MailMessage.objects.create(
        thread=thread, direction=MailMessage.OUT, from_email=parseaddr(studio_from())[1], from_name=settings.STUDIO["name"],
        to=to or thread.contact_email, subject=subject, body=body, message_id=message_id,
        in_reply_to=headers.get("In-Reply-To", ""), references=headers.get("References", ""), sent_by=user, created=now,
    )
    for name, content_type, content in stored:
        key = default_storage.save(f"mail/{message.pk}/{get_valid_filename(name) or 'file'}", ContentFile(content))
        MailAttachment.objects.create(message=message, name=name[:255], key=key, size=len(content), content_type=content_type[:120])
    MailThread.objects.filter(pk=thread.pk).update(last_at=now, unread=False, archived=False)
    return message


def forward_addresses():
    return MailSettings.load().addresses()
