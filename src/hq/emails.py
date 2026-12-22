"""Campaign emails: one personal copy per contact, with a working unsubscribe link."""
import re

from django.conf import settings
from django.core.mail import EmailMultiAlternatives
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils.html import escape, urlize


def personalize(text, contact):
    return (text or "").replace("{name}", contact.first_name if contact else "there")


def paragraphs_html(text):
    blocks = [b.strip() for b in re.split(r"\n\s*\n", text or "") if b.strip()]
    return [urlize(escape(b)).replace("\n", "<br>") for b in blocks]


def build(campaign, contact, base_url):
    unsubscribe = f"{base_url}{reverse('unsubscribe', args=[contact.token])}" if contact else f"{base_url}/"
    body = personalize(campaign.body, contact)
    text = body.strip() + "\n\n"
    if campaign.button_text and campaign.button_url:
        text += f"{campaign.button_text}: {campaign.button_url}\n\n"
    studio = settings.STUDIO
    text += (
        f"--\n{studio['name']} is run by {studio['legal_entity']}, {studio['postal_address']}.\n"
        f"You're getting this because you're in touch with {studio['name']}. "
        f"Unsubscribe: {unsubscribe}\n"
    )
    from .mail import email_context

    html = render_to_string("hq/email/campaign.html", {
        "campaign": campaign,
        "subject": personalize(campaign.subject, contact),
        "preview": personalize(campaign.preview_text, contact),
        "paragraphs": paragraphs_html(body),
        "unsubscribe": unsubscribe,
        "button_text": campaign.button_text,
        "button_url": campaign.button_url,
        **email_context(),
    })
    msg = EmailMultiAlternatives(
        subject=personalize(campaign.subject, contact),
        body=text,
        from_email=settings.MARKETING_FROM_EMAIL,
        to=[contact.email] if contact else [],
        reply_to=[studio["email"]],
        headers={"List-Unsubscribe": f"<{unsubscribe}>", "List-Unsubscribe-Post": "List-Unsubscribe=One-Click"},
    )
    msg.attach_alternative(html, "text/html")
    return msg
