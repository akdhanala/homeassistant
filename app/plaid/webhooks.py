"""Check that a webhook came from Plaid.

https://plaid.com/docs/api/webhooks/webhook-verification/
"""

import hashlib
import secrets
import time

import jwt
from plaid import Plaid
from plaid.core.api_error import ApiError

from app.plaid.errors import error_code


ALGORITHM = "ES256"
UNKNOWN_KEY = "INVALID_WEBHOOK_VERIFICATION_KEY_ID"
MAX_AGE_SECONDS = 5 * 60
# How far ahead of ours Plaid's clock may be.
CLOCK_SKEW_SECONDS = 60

# Plaid's signing keys by key ID, reused across requests.
_keys: dict[str, jwt.PyJWK] = {}


class InvalidSignature(Exception):
    """The webhook isn't provably a recent one from Plaid."""


def verify(client: Plaid, signature: str, body: bytes) -> None:
    """Raise InvalidSignature unless `signature`, the Plaid-Verification
    header, is Plaid's recent signature of exactly `body`.

    Raises ApiError or a transport error if Plaid's key can't be fetched.
    """
    try:
        header = jwt.get_unverified_header(signature)
        if header.get("alg") != ALGORITHM or not header.get("kid"):
            raise InvalidSignature("not signed with ES256 and a key ID")
        claims = jwt.decode(
            signature,
            _get_key(client, header["kid"]),
            algorithms=[ALGORITHM],
            leeway=CLOCK_SKEW_SECONDS,
            options={"require": ["iat", "request_body_sha256"]},
        )
    except jwt.InvalidTokenError as e:
        raise InvalidSignature(str(e)) from e
    if time.time() - claims["iat"] > MAX_AGE_SECONDS:
        raise InvalidSignature("signed too long ago")
    digest = hashlib.sha256(body).hexdigest()
    if not secrets.compare_digest(digest.encode(), str(claims["request_body_sha256"]).encode()):
        raise InvalidSignature("the body doesn't match")


def _get_key(client: Plaid, key_id: str) -> jwt.PyJWK:
    if key_id not in _keys:
        try:
            key = client.webhook.get_verification_key(key_id=key_id).key
        except ApiError as e:
            # Plaid doesn't know the key, so it didn't sign this. Other errors,
            # such as bad API keys, say nothing about the webhook.
            if error_code(e) == UNKNOWN_KEY:
                raise InvalidSignature("unknown key ID") from e
            raise
        _keys[key_id] = jwt.PyJWK(key.model_dump(include={"kty", "crv", "x", "y"}), ALGORITHM)
    return _keys[key_id]
