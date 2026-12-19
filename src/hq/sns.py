"""
Amazon SNS messages: checking they really come from AWS, in pure Python (no crypto package on Workers).

SES tells us about bounces and spam complaints through an SNS topic that posts to /hq/ses-events/.
Each message is signed with an RSA key whose certificate lives on sns.<region>.amazonaws.com; we fetch
that certificate, read the public key out of it and check the signature (PKCS#1 v1.5, SHA1 or SHA256).
"""
import base64
import hashlib
import hmac
import re
from urllib.parse import urlparse

from django.conf import settings

from studio.http import request

AWS_HOST = re.compile(r"^sns\.[a-z0-9-]+\.amazonaws\.com$")
DIGEST_INFO = {
    "sha1": bytes.fromhex("3021300906052b0e03021a05000414"),
    "sha256": bytes.fromhex("3031300d060960864801650304020105000420"),
}
RSA_OID = bytes.fromhex("2a864886f70d010101")
_certs = {}


def aws_url(url, suffix=""):
    """True for an https address on Amazon SNS itself (certificates, subscription confirmations)."""
    parts = urlparse(url or "")
    return parts.scheme == "https" and bool(AWS_HOST.match(parts.hostname or "")) and parts.path.endswith(suffix)


def string_to_sign(msg):
    if msg.get("Type") == "Notification":
        keys = ("Message", "MessageId", "Subject", "Timestamp", "TopicArn", "Type")
    else:
        keys = ("Message", "MessageId", "SubscribeURL", "Timestamp", "Token", "TopicArn", "Type")
    return "".join(f"{k}\n{msg[k]}\n" for k in keys if msg.get(k) is not None).encode()


def _tlv(der, i):
    """One DER element at i: (tag, start of its value, end of its value)."""
    tag, length = der[i], der[i + 1]
    i += 2
    if length & 0x80:
        size = length & 0x7F
        length = int.from_bytes(der[i:i + size], "big")
        i += size
    return tag, i, i + length


def _children(der, start, end):
    out, i = [], start
    while i < end:
        item = _tlv(der, i)
        out.append(item)
        i = item[2]
    return out


def rsa_key(pem):
    """(modulus, exponent) of the RSA key in a PEM certificate."""
    der = base64.b64decode("".join(line for line in pem.strip().splitlines() if not line.startswith("-----")))
    _, start, end = _tlv(der, 0)
    _, tbs_start, tbs_end = _children(der, start, end)[0]
    fields = _children(der, tbs_start, tbs_end)
    if fields[0][0] == 0xA0:  # optional version
        fields = fields[1:]
    _, spki_start, spki_end = fields[5]  # serial, signature, issuer, validity, subject, key
    algorithm, bits = _children(der, spki_start, spki_end)
    if RSA_OID not in der[algorithm[1]:algorithm[2]]:
        raise ValueError("Not an RSA key")
    key = der[bits[1] + 1:bits[2]]  # skip the bit string's unused-bits byte
    _, key_start, key_end = _tlv(key, 0)
    (_, n_start, n_end), (_, e_start, e_end) = _children(key, key_start, key_end)[:2]
    return int.from_bytes(key[n_start:n_end], "big"), int.from_bytes(key[e_start:e_end], "big")


def rsa_verify(modulus, exponent, signature, data, digest="sha1"):
    size = (modulus.bit_length() + 7) // 8
    if len(signature) != size:
        return False
    block = pow(int.from_bytes(signature, "big"), exponent, modulus).to_bytes(size, "big")
    tail = DIGEST_INFO[digest] + hashlib.new(digest, data).digest()
    expected = b"\x00\x01" + b"\xff" * (size - len(tail) - 3) + b"\x00" + tail
    return hmac.compare_digest(block, expected)


def certificate(url):
    if url not in _certs:
        status, text = request("GET", url)
        if status != 200:
            raise ValueError(f"Certificate fetch failed: {status}")
        _certs[url] = rsa_key(text)
    return _certs[url]


def verify(msg):
    """True when the message is signed by Amazon SNS and comes from our own topic."""
    if msg.get("TopicArn") != settings.AWS_SES_EVENTS_TOPIC or not settings.AWS_SES_EVENTS_TOPIC:
        return False
    if not aws_url(msg.get("SigningCertURL"), ".pem"):
        return False
    try:
        modulus, exponent = certificate(msg["SigningCertURL"])
        signature = base64.b64decode(msg.get("Signature") or "")
    except Exception:  # noqa: BLE001 - a bad certificate or signature is simply not trusted
        return False
    digest = "sha256" if str(msg.get("SignatureVersion")) == "2" else "sha1"
    return rsa_verify(modulus, exponent, signature, string_to_sign(msg), digest)


def confirm(msg):
    """Accept a subscription to our topic: SNS asks us to visit SubscribeURL once."""
    if not aws_url(msg.get("SubscribeURL")):
        return False
    status, _ = request("GET", msg["SubscribeURL"])
    return status == 200
