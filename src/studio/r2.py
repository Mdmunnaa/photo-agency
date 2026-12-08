"""
Signed links for Cloudflare R2 (its S3-compatible API, AWS Signature Version 4).

Browsers use these to upload files straight to R2 and to download them, so files
of any size skip the Worker and are stored exactly as sent: no resizing, no
re-compression.
"""
import hashlib
import hmac
from datetime import datetime, timezone
from urllib.parse import quote

from django.conf import settings


def configured():
    return bool(settings.R2_ACCOUNT_ID and settings.R2_ACCESS_KEY_ID and settings.R2_SECRET_ACCESS_KEY and settings.R2_BUCKET)


def object_key(storage_name):
    """The R2 key for a file the site's storage knows as `storage_name`."""
    return f"{settings.R2_KEY_PREFIX}{storage_name}"


def _hmac(key, msg):
    return hmac.new(key, msg.encode("utf-8"), hashlib.sha256).digest()


def _enc(value):
    return quote(str(value), safe="-_.~")


def presign(method, key, expires=3600, params=None, now=None, *, account_id=None, access_key=None, secret_key=None, bucket=None):
    """Return a URL that lets its holder `method` (GET or PUT) the object `key` for `expires` seconds."""
    account_id = account_id or settings.R2_ACCOUNT_ID
    access_key = access_key or settings.R2_ACCESS_KEY_ID
    secret_key = secret_key or settings.R2_SECRET_ACCESS_KEY
    bucket = bucket or settings.R2_BUCKET
    now = now or datetime.now(timezone.utc)

    host = f"{account_id}.r2.cloudflarestorage.com"
    amz_date = now.strftime("%Y%m%dT%H%M%SZ")
    datestamp = now.strftime("%Y%m%d")
    scope = f"{datestamp}/auto/s3/aws4_request"
    uri = "/" + bucket + "/" + quote(key, safe="/-_.~")

    query = {
        "X-Amz-Algorithm": "AWS4-HMAC-SHA256",
        "X-Amz-Credential": f"{access_key}/{scope}",
        "X-Amz-Date": amz_date,
        "X-Amz-Expires": str(int(expires)),
        "X-Amz-SignedHeaders": "host",
        **(params or {}),
    }
    canonical_query = "&".join(f"{_enc(k)}={_enc(v)}" for k, v in sorted(query.items()))
    canonical_request = "\n".join([method, uri, canonical_query, f"host:{host}\n", "host", "UNSIGNED-PAYLOAD"])
    string_to_sign = "\n".join(
        ["AWS4-HMAC-SHA256", amz_date, scope, hashlib.sha256(canonical_request.encode("utf-8")).hexdigest()]
    )
    signing_key = _hmac(_hmac(_hmac(_hmac(("AWS4" + secret_key).encode("utf-8"), datestamp), "auto"), "s3"), "aws4_request")
    signature = hmac.new(signing_key, string_to_sign.encode("utf-8"), hashlib.sha256).hexdigest()
    return f"https://{host}{uri}?{canonical_query}&X-Amz-Signature={signature}"


def download_disposition(filename):
    """Content-Disposition that keeps the original file name, including non-ASCII names."""
    ascii_name = filename.encode("ascii", "replace").decode().replace('"', "").replace("?", "_")
    return f"attachment; filename=\"{ascii_name}\"; filename*=UTF-8''{quote(filename)}"
