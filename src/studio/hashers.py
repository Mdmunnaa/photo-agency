"""
Password hashing that works on Cloudflare Workers.

Python on Workers (Pyodide) has no hashlib.pbkdf2_hmac, so Django's normal
PBKDF2 hasher crashes there. This hasher writes exactly the same
"pbkdf2_sha256$iterations$salt$hash" format, but on Workers it computes the hash
with the runtime's Web Crypto API. Elsewhere it behaves like Django's own hasher.
"""
import base64
import hashlib

from django.contrib.auth.hashers import PBKDF2PasswordHasher
from django.utils.crypto import pbkdf2

HAS_NATIVE_PBKDF2 = hasattr(hashlib, "pbkdf2_hmac")

# Web Crypto on Workers accepts at most 100,000 PBKDF2 iterations.
WEBCRYPTO_MAX_ITERATIONS = 100_000


def webcrypto_pbkdf2_sha256(password: bytes, salt: bytes, iterations: int) -> bytes:
    from js import Object, Uint8Array, crypto
    from pyodide.ffi import run_sync, to_js

    subtle = crypto.subtle
    key = run_sync(
        subtle.importKey(
            "raw", Uint8Array.new(to_js(list(password))), "PBKDF2", False, to_js(["deriveBits"])
        )
    )
    params = to_js(
        {
            "name": "PBKDF2",
            "hash": "SHA-256",
            "salt": Uint8Array.new(to_js(list(salt))),
            "iterations": iterations,
        },
        dict_converter=Object.fromEntries,
    )
    bits = run_sync(subtle.deriveBits(params, key, 256))
    return bytes(Uint8Array.new(bits).to_py())


class CompatPBKDF2PasswordHasher(PBKDF2PasswordHasher):
    if not HAS_NATIVE_PBKDF2:
        iterations = WEBCRYPTO_MAX_ITERATIONS

    def encode(self, password, salt, iterations=None):
        self._check_encode_args(password, salt)
        iterations = iterations or self.iterations
        if HAS_NATIVE_PBKDF2:
            raw = pbkdf2(password, salt, iterations, digest=self.digest)
        else:
            raw = webcrypto_pbkdf2_sha256(password.encode(), salt.encode(), iterations)
        encoded = base64.b64encode(raw).decode("ascii").strip()
        return "%s$%d$%s$%s" % (self.algorithm, iterations, salt, encoded)
