from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.plaid import client as plaid_client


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
