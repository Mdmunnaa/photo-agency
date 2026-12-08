"""
Small HTTP client that works both on Cloudflare Workers and on a normal server.

On Workers (Pyodide) Python's sockets aren't available, so requests go through the
runtime's own fetch(). Everywhere else urllib is used.
"""
import json
import urllib.error
import urllib.request

from django.conf import settings


class HttpError(Exception):
    def __init__(self, status, text):
        super().__init__(f"HTTP {status}: {text[:300]}")
        self.status = status
        self.text = text


def request(method, url, headers=None, body=None, timeout=20):
    """Send a request and return (status, response text). body is str or bytes."""
    headers = dict(headers or {})
    if getattr(settings, "ON_CLOUDFLARE", False):
        return _fetch(method, url, headers, body)
    data = body.encode() if isinstance(body, str) else body
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, resp.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read().decode("utf-8", "replace")


def _fetch(method, url, headers, body):
    from js import Object, fetch
    from pyodide.ffi import run_sync, to_js

    init = {"method": method, "headers": headers}
    if body is not None:
        init["body"] = body if isinstance(body, str) else body.decode("utf-8")
    resp = run_sync(fetch(url, to_js(init, dict_converter=Object.fromEntries)))
    return int(resp.status), str(run_sync(resp.text()))


def post_json(url, payload, headers=None):
    """POST JSON and return the decoded JSON reply. Raises HttpError on 4xx/5xx."""
    status, text = request(
        "POST", url, {"Content-Type": "application/json", **(headers or {})}, json.dumps(payload)
    )
    if status >= 400:
        raise HttpError(status, text)
    return json.loads(text) if text else {}


def post_form(url, fields, headers=None):
    """POST a url-encoded form and return the decoded JSON reply."""
    from urllib.parse import urlencode

    status, text = request(
        "POST", url, {"Content-Type": "application/x-www-form-urlencoded", **(headers or {})}, urlencode(fields)
    )
    if status >= 400:
        raise HttpError(status, text)
    return json.loads(text) if text else {}
