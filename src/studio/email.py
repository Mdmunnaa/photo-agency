"""
Sending email over HTTP APIs (Cloudflare Workers can't use SMTP): Amazon SES or Resend.
SES is used when its keys are set, otherwise Resend.
"""
import base64

from django.conf import settings
from django.core.mail.backends.base import BaseEmailBackend

from .http import post_json

API_URL = "https://api.resend.com/emails"
BATCH_URL = "https://api.resend.com/emails/batch"


def resend_payload(message):
    payload = {
        "from": message.from_email,
        "to": list(message.to),
        "subject": message.subject,
        "text": message.body,
    }
    for content, mimetype in getattr(message, "alternatives", []) or []:
        if mimetype == "text/html":
            payload["html"] = content
    if message.cc:
        payload["cc"] = list(message.cc)
    if message.bcc:
        payload["bcc"] = list(message.bcc)
    if message.reply_to:
        payload["reply_to"] = list(message.reply_to)
    if message.extra_headers:
        payload["headers"] = dict(message.extra_headers)
    files = []
    for item in message.attachments or []:
        if isinstance(item, (tuple, list)) and len(item) >= 2:  # (filename, content, mimetype)
            content = item[1].encode() if isinstance(item[1], str) else item[1]
            files.append({"filename": item[0], "content": base64.b64encode(content).decode()})
    if files:
        payload["attachments"] = files
    return payload


class ResendEmailBackend(BaseEmailBackend):
    def send_messages(self, email_messages):
        sent = 0
        headers = {"Authorization": f"Bearer {settings.RESEND_API_KEY}"}
        for message in email_messages:
            try:
                post_json(API_URL, resend_payload(message), headers)
                sent += 1
            except Exception:
                if not self.fail_silently:
                    raise
        return sent


class SESEmailBackend(BaseEmailBackend):
    def send_messages(self, email_messages):
        from . import ses

        sent = 0
        for message in email_messages:
            try:
                ses.send(message)
                sent += 1
            except Exception:
                if not self.fail_silently:
                    raise
        return sent


def send_batch(messages):
    """
    Send up to 100 messages in one Resend API call (used for campaigns).
    Without a Resend key the normal email backend is used, one message at a time.
    Returns how many were accepted.
    """
    if not messages:
        return 0
    if settings.RESEND_API_KEY and not settings.EMAIL_BACKEND.endswith("SESEmailBackend"):
        headers = {"Authorization": f"Bearer {settings.RESEND_API_KEY}"}
        reply = post_json(BATCH_URL, [resend_payload(m) for m in messages[:100]], headers)
        return len(reply.get("data") or []) or len(messages[:100])
    from django.core.mail import get_connection

    return get_connection().send_messages(messages)
