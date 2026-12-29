"""Receive Plaid's webhooks: check that they're genuine, and register for them.

Tell Plaid to send each bank in PLAID_ACCESS_TOKENS's webhooks to the app
(run this once it's deployed, and again after adding or renaming a bank):

    uv run --env-file ../.env python -m app.plaid.webhooks https://<host>
"""

import hashlib
import logging
import os
import secrets
import sys
import time
from urllib.parse import quote, urlsplit

import jwt
from plaid import Plaid
from plaid.core.api_error import ApiError

from app.plaid import client as plaid_client
from app.plaid.errors import describe, error_code


log = logging.getLogger(__name__)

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

    See https://plaid.com/docs/api/webhooks/webhook-verification/.
    Raises ApiError or a transport error if Plaid's key can't be fetched.
    """
    try:
        header = jwt.get_unverified_header(signature)
        if header.get("alg") != ALGORITHM or not header.get("kid"):
            raise InvalidSignature(f"not signed with {ALGORITHM} and a key ID")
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


def register(client: Plaid, tokens: dict[str, str], base_url: str) -> bool:
    """Point each bank's webhooks at `base_url`. Returns False if any failed."""
    ok = True
    for alias, token in tokens.items():
        url = f"{base_url}/plaid/webhook/{quote(alias, safe='')}"
        try:
            client.item.update_webhook(access_token=token, webhook=url)
        except ApiError as e:
            log.error("Registering %s failed: %s", alias, describe(e))
            ok = False
        else:
            log.info("Registered %s: %s", alias, url)
    return ok


def _is_base_url(url: str) -> bool:
    parts = urlsplit(url)
    return parts.scheme == "https" and bool(parts.netloc) and url == f"https://{parts.netloc}"


def main(args: list[str]) -> int:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    # The HTTP client logs every request at INFO.
    logging.getLogger("httpx").setLevel(logging.WARNING)
    base_url = args[0].rstrip("/") if len(args) == 1 else ""
    if not _is_base_url(base_url):
        log.error("Usage: python -m app.plaid.webhooks https://<host>")
        return 2
    tokens = plaid_client.load_access_tokens(os.environ.get("PLAID_ACCESS_TOKENS", ""))
    if not tokens:
        log.error("PLAID_ACCESS_TOKENS is empty")
        return 1
    return 0 if register(plaid_client.make_client(), tokens, base_url) else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
