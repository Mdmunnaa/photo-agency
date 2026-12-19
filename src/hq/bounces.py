"""What to do when Amazon SES says a mail bounced or was marked as spam."""
import logging

from django.conf import settings
from django.utils import timezone

from .models import Contact, MailMessage, MailThread

log = logging.getLogger(__name__)


def record(event):
    """Handle one SES bounce or complaint notification. Returns the addresses it acted on."""
    kind = event.get("notificationType") or event.get("eventType") or ""
    message_id = ((event.get("mail") or {}).get("commonHeaders") or {}).get("messageId", "")
    done = []
    if kind == "Bounce":
        bounce = event.get("bounce") or {}
        permanent = bounce.get("bounceType") == "Permanent"
        for person in bounce.get("bouncedRecipients") or []:
            address = (person.get("emailAddress") or "").lower()
            reason = person.get("diagnosticCode") or f"{bounce.get('bounceType', '')} bounce, {bounce.get('bounceSubType', '')}".strip(", ")
            if permanent:
                Contact.stop(address, Contact.BOUNCED, reason)
            _note(message_id, address, reason, permanent)
            done.append(address)
    elif kind == "Complaint":
        complaint = event.get("complaint") or {}
        for person in complaint.get("complainedRecipients") or []:
            address = (person.get("emailAddress") or "").lower()
            Contact.stop(address, Contact.COMPLAINED, complaint.get("complaintFeedbackType") or "Marked as spam")
            done.append(address)
    if done:
        log.info("SES %s for %s", kind.lower(), ", ".join(done))
    return done


def _note(message_id, address, reason, permanent):
    """If the bounced mail was written in HQ, say so in its conversation, so nobody waits for an answer."""
    sent = MailMessage.objects.filter(direction=MailMessage.OUT, message_id=message_id).select_related("thread").first() if message_id else None
    if not sent or not sent.thread:
        return
    if permanent:
        body = (
            f"Your email to {address} couldn't be delivered, so they haven't seen it.\n\n"
            f"Their mail server said: {reason}\n\nCheck the address for a typo. Campaigns won't go to it again."
        )
    else:
        body = (
            f"Your email to {address} bounced for now: {reason}\n\n"
            "Their mailbox may be full or their server busy. If it matters, send it again later."
        )
    now = timezone.now()
    MailMessage.objects.create(
        thread=sent.thread, direction=MailMessage.IN, from_email=settings.STUDIO["email"], from_name="Mail delivery",
        to=address, subject=f"Not delivered: {sent.subject}"[:255], body=body, created=now,
    )
    MailThread.objects.filter(pk=sent.thread_id).update(unread=True, archived=False, last_at=now)
