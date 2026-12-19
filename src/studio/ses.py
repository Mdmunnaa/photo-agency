"""
Amazon SES (API v2) over plain HTTPS, signed with AWS Signature Version 4.

Works on Cloudflare Workers, where neither SMTP nor boto3 is available. Messages are sent as raw
MIME, so attachments (PDF invoices) and headers (List-Unsubscribe) go through unchanged.
"""
import base64
import datetime
import hashlib
import hmac
import json

from django.conf import settings

from .http import HttpError, request

PATH = "/v2/email/outbound-emails"


def configured():
    return bool(settings.AWS_SES_ACCESS_KEY_ID and settings.AWS_SES_SECRET_ACCESS_KEY)


def _hmac(key, text):
    return hmac.new(key, text.encode("utf-8"), hashlib.sha256).digest()


def sign(method, host, path, body, region, access_key, secret_key, now=None):
    """Headers for one SigV4-signed JSON request to the SES API."""
    now = now or datetime.datetime.now(datetime.timezone.utc)
    amz_date = now.strftime("%Y%m%dT%H%M%SZ")
    day = now.strftime("%Y%m%d")
    signed_headers = "content-type;host;x-amz-date"
    canonical = "\n".join([
        method, path, "",
        f"content-type:application/json\nhost:{host}\nx-amz-date:{amz_date}\n",
        signed_headers,
        hashlib.sha256(body.encode("utf-8")).hexdigest(),
    ])
    scope = f"{day}/{region}/ses/aws4_request"
    to_sign = "\n".join(["AWS4-HMAC-SHA256", amz_date, scope, hashlib.sha256(canonical.encode("utf-8")).hexdigest()])
    key = _hmac(("AWS4" + secret_key).encode("utf-8"), day)
    for part in (region, "ses", "aws4_request"):
        key = _hmac(key, part)
    signature = hmac.new(key, to_sign.encode("utf-8"), hashlib.sha256).hexdigest()
    return {
        "Content-Type": "application/json",
        "X-Amz-Date": amz_date,
        "Authorization": f"AWS4-HMAC-SHA256 Credential={access_key}/{scope}, SignedHeaders={signed_headers}, Signature={signature}",
    }


def payload(message):
    """The SendEmail request for a Django EmailMessage."""
    raw = message.message().as_bytes(linesep="\r\n")
    destination = {}
    for field, addresses in (("ToAddresses", message.to), ("CcAddresses", message.cc), ("BccAddresses", message.bcc)):
        if addresses:
            destination[field] = list(addresses)
    data = {
        "FromEmailAddress": message.from_email,
        "Destination": destination,
        "Content": {"Raw": {"Data": base64.b64encode(raw).decode("ascii")}},
    }
    if settings.AWS_SES_CONFIGURATION_SET:
        data["ConfigurationSetName"] = settings.AWS_SES_CONFIGURATION_SET
    return data


def send(message):
    """Send one message. Returns SES's message id; raises HttpError when SES says no."""
    region = settings.AWS_SES_REGION
    host = f"email.{region}.amazonaws.com"
    body = json.dumps(payload(message))
    headers = sign("POST", host, PATH, body, region, settings.AWS_SES_ACCESS_KEY_ID, settings.AWS_SES_SECRET_ACCESS_KEY)
    status, text = request("POST", f"https://{host}{PATH}", headers, body)
    if status >= 400:
        raise HttpError(status, text)
    return (json.loads(text) if text else {}).get("MessageId", "")
