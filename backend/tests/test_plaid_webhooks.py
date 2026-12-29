import hashlib
import json
import time
from unittest.mock import MagicMock, call, patch

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from plaid import PlaidError, WebhookVerificationKeyGetResponse
from plaid.errors import BadRequestError

from app.plaid import webhooks


BODY = b'{\n  "webhook_code": "SYNC_UPDATES_AVAILABLE"\n}'
KEY = ec.generate_private_key(ec.SECP256R1())


def sign(body=BODY, key=KEY, age=0, algorithm="ES256", kid="key-1", **claims):
    claims = {
        "iat": int(time.time()) - age,
        "request_body_sha256": hashlib.sha256(body).hexdigest(),
        **claims,
    }
    return jwt.encode(claims, key, algorithm=algorithm, headers={"kid": kid} if kid else {})


def plaid_error(code):
    return BadRequestError(body=PlaidError.model_validate({
        "error_type": "INVALID_INPUT", "error_code": code, "error_message": "message",
        "display_message": None, "request_id": "req-123",
    }))


@pytest.fixture(autouse=True)
def no_cached_keys():
    webhooks._keys.clear()


@pytest.fixture
def client():
    """A Plaid client whose signing key is KEY."""
    jwk = json.loads(jwt.algorithms.ECAlgorithm.to_jwk(KEY.public_key()))
    client = MagicMock()
    client.webhook.get_verification_key.return_value = (
        WebhookVerificationKeyGetResponse.model_validate({
            "key": {**jwk, "alg": "ES256", "kid": "key-1", "use": "sig",
                    "created_at": 1560466150, "expired_at": None},
            "request_id": "req",
        })
    )
    return client


def test_valid_signature_passes_and_the_key_is_cached(client):
    webhooks.verify(client, sign(), BODY)
    webhooks.verify(client, sign(), BODY)
    client.webhook.get_verification_key.assert_called_once_with(key_id="key-1")


@pytest.mark.parametrize("age", [webhooks.MAX_AGE_SECONDS - 5, -30], ids=["old", "clock-skew"])
def test_signature_within_the_age_limit_passes(client, age):
    webhooks.verify(client, sign(age=age), BODY)


@pytest.mark.parametrize(
    "signature",
    [
        "",
        "not-a-jwt",
        sign(key=ec.generate_private_key(ec.SECP256R1())),
        sign(key="a-shared-secret-of-32-bytes-or-more", algorithm="HS256"),
        sign(key=None, algorithm="none"),
        sign(kid=None),
        sign(body=b"another body"),
        sign(body=BODY.replace(b"  ", b"    ")),
        sign(age=webhooks.MAX_AGE_SECONDS + 5),
        sign(age=-3600),
        jwt.encode({"iat": int(time.time())}, KEY, algorithm="ES256", headers={"kid": "key-1"}),
    ],
    ids=["missing", "malformed", "wrong-key", "hs256", "unsigned", "no-key-id", "wrong-body",
         "reindented-body", "too-old", "future", "no-body-hash"],
)
def test_bad_signature_is_rejected(client, signature):
    with pytest.raises(webhooks.InvalidSignature):
        webhooks.verify(client, signature, BODY)


def test_unknown_key_id_is_rejected(client):
    client.webhook.get_verification_key.side_effect = plaid_error(webhooks.UNKNOWN_KEY)
    with pytest.raises(webhooks.InvalidSignature):
        webhooks.verify(client, sign(), BODY)


def test_failing_to_fetch_the_key_is_not_a_bad_signature(client):
    client.webhook.get_verification_key.side_effect = plaid_error("INVALID_API_KEYS")
    with pytest.raises(BadRequestError):
        webhooks.verify(client, sign(), BODY)
    # The failure isn't cached.
    client.webhook.get_verification_key.side_effect = None
    webhooks.verify(client, sign(), BODY)


@pytest.fixture
def plaid(monkeypatch):
    """The Plaid client that main() makes, with two linked banks."""
    monkeypatch.setenv("PLAID_ACCESS_TOKENS", "chase:access-c,my bank:access-b")
    with patch("app.plaid.client.make_client") as make_client:
        yield make_client.return_value


@pytest.mark.parametrize("url", ["https://example.com", "https://example.com/"])
def test_each_bank_gets_its_own_url(plaid, url):
    assert webhooks.main([url]) == 0
    assert plaid.item.update_webhook.call_args_list == [
        call(access_token="access-c", webhook="https://example.com/plaid/webhook/chase"),
        call(access_token="access-b", webhook="https://example.com/plaid/webhook/my%20bank"),
    ]


def test_registration_carries_on_after_a_bank_fails(plaid, caplog):
    plaid.item.update_webhook.side_effect = [plaid_error("INVALID_ACCESS_TOKEN"), None]
    assert webhooks.main(["https://example.com"]) == 1
    assert plaid.item.update_webhook.call_count == 2
    assert "chase failed" in caplog.text
    assert "access-" not in caplog.text


@pytest.mark.parametrize(
    "args",
    [[], ["example.com"], ["http://example.com"], ["https://"], ["https://example.com/app"],
     ["https://example.com?a=b"], ["https://example.com", "extra"]],
)
def test_registration_needs_a_base_url(plaid, args):
    assert webhooks.main(args) == 2
    plaid.item.update_webhook.assert_not_called()


def test_registration_needs_a_bank(plaid, monkeypatch):
    monkeypatch.delenv("PLAID_ACCESS_TOKENS")
    assert webhooks.main(["https://example.com"]) == 1
    plaid.item.update_webhook.assert_not_called()
