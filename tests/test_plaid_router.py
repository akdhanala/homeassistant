from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient
from plaid.core.api_error import ApiError

from app.main import app
from app.plaid import client as plaid_client
from app.plaid import sync as plaid_sync
from app.plaid import webhooks


SECRET = "a-long-random-cron-secret"
AUTH = {"Authorization": f"Bearer {SECRET}"}

# Report unhandled errors as the 500 a real server sends.
client = TestClient(app, raise_server_exceptions=False)


@pytest.fixture(autouse=True)
def environment(monkeypatch):
    monkeypatch.setenv("CRON_SECRET", SECRET)
    # Keep a developer's real Plaid config, and any cached client, out.
    for name in ("PLAID_ACCESS_TOKENS", "PLAID_ENV", "PLAID_CLIENT_ID", "PLAID_SECRET"):
        monkeypatch.delenv(name, raising=False)
    plaid_client.shared_client.cache_clear()


@pytest.fixture
def sync_all():
    with patch("app.plaid.sync.sync_all", return_value=True) as mock:
        yield mock


def test_sync_runs_with_the_secret(sync_all):
    response = client.post("/plaid/sync", headers=AUTH)
    assert response.status_code == 200
    sync_all.assert_called_once_with()


@pytest.mark.parametrize(
    "headers",
    [{}, {"Authorization": "Bearer wrong"}, {"Authorization": f"Basic {SECRET}"}],
    ids=["missing", "wrong", "not-bearer"],
)
def test_bad_secret_is_rejected(sync_all, headers):
    response = client.post("/plaid/sync", headers=headers)
    assert response.status_code == 401
    assert response.headers["WWW-Authenticate"] == "Bearer"
    sync_all.assert_not_called()


@pytest.mark.parametrize("headers", [{}, AUTH, {"Authorization": "Bearer "}])
@pytest.mark.parametrize("secret", [None, ""])
def test_unset_secret_rejects_everyone(sync_all, monkeypatch, secret, headers):
    if secret is None:
        monkeypatch.delenv("CRON_SECRET")
    else:
        monkeypatch.setenv("CRON_SECRET", secret)
    assert client.post("/plaid/sync", headers=headers).status_code == 401
    sync_all.assert_not_called()


def test_failed_sync_returns_500(sync_all):
    sync_all.return_value = False
    assert client.post("/plaid/sync", headers=AUTH).status_code == 500


@pytest.mark.parametrize(
    "tokens", ["chase", "chase:access-x"], ids=["malformed-tokens", "no-plaid-env"]
)
def test_broken_setup_returns_500(monkeypatch, tokens):
    monkeypatch.setenv("PLAID_ACCESS_TOKENS", tokens)
    assert client.post("/plaid/sync", headers=AUTH).status_code == 500


UPDATE = {"webhook_type": "TRANSACTIONS", "webhook_code": "SYNC_UPDATES_AVAILABLE"}


@pytest.fixture
def verify(monkeypatch):
    """Two linked banks, and a signature check that passes."""
    monkeypatch.setenv("PLAID_ACCESS_TOKENS", "chase:access-c,amex:access-a")
    with (
        patch("app.plaid.client.shared_client", return_value="client"),
        patch("app.plaid.webhooks.verify") as mock,
    ):
        yield mock


@pytest.fixture
def sync_one():
    with patch("app.plaid.sync.sync_one", return_value=plaid_sync.Outcome.SYNCED) as mock:
        yield mock


def post_webhook(alias="chase", payload=UPDATE, headers={"Plaid-Verification": "jwt"}):
    return client.post(f"/plaid/webhook/{alias}", json=payload, headers=headers)


def test_webhook_syncs_only_the_named_bank(verify, sync_one):
    response = post_webhook("amex")
    assert response.status_code == 200
    sync_one.assert_called_once_with("amex", "access-a")
    verify.assert_called_once_with("client", "jwt", response.request.content)


def test_webhook_without_a_signature_is_rejected(verify, sync_one):
    assert post_webhook(headers={}).status_code == 401
    verify.assert_not_called()
    sync_one.assert_not_called()


@pytest.mark.parametrize(
    ("error", "status"),
    [
        (webhooks.InvalidSignature("bad"), 401),
        (ApiError(status_code=500, body={}), 500),
        (RuntimeError("network down"), 500),
    ],
    ids=["bad-signature", "plaid-error", "network-error"],
)
def test_unverified_webhook_does_not_sync(verify, sync_one, error, status):
    verify.side_effect = error
    assert post_webhook().status_code == status
    sync_one.assert_not_called()


def test_webhook_for_an_unknown_bank_is_not_found(verify, sync_one):
    assert post_webhook("citi").status_code == 404
    sync_one.assert_not_called()


@pytest.mark.parametrize(
    "kind", [("TRANSACTIONS", "DEFAULT_UPDATE"), ("ITEM", "WEBHOOK_UPDATE_ACKNOWLEDGED")]
)
def test_other_webhooks_are_ignored(verify, sync_one, kind):
    payload = {"webhook_type": kind[0], "webhook_code": kind[1]}
    assert post_webhook(payload=payload).status_code == 200
    sync_one.assert_not_called()


def test_webhook_soon_after_another_sync_is_put_off(verify, sync_one):
    sync_one.return_value = plaid_sync.Outcome.SKIPPED
    response = post_webhook()
    assert response.status_code == 429
    assert response.headers["Retry-After"] == "600"


def test_webhook_whose_sync_fails_returns_500(verify, sync_one):
    sync_one.return_value = plaid_sync.Outcome.FAILED
    assert post_webhook().status_code == 500
