import pytest

from app.plaid import client as plaid_client
from plaid import PlaidEnvironment


def test_tokens_are_parsed():
    raw = "chase:access-production-1, amex:access-production-2"
    assert plaid_client.load_access_tokens(raw) == {
        "chase": "access-production-1",
        "amex": "access-production-2",
    }


@pytest.mark.parametrize("raw", ["", "  "])
def test_empty_tokens_mean_not_configured(raw):
    assert plaid_client.load_access_tokens(raw) == {}


@pytest.mark.parametrize("raw", ["chase", "chase:", ":access-x", "chase:a,,amex:b"])
def test_malformed_tokens_are_rejected_without_echoing(raw):
    with pytest.raises(ValueError) as e:
        plaid_client.load_access_tokens(raw)
    assert "access-" not in str(e.value)


def test_duplicate_alias_is_rejected():
    with pytest.raises(ValueError, match="twice"):
        plaid_client.load_access_tokens("chase:a,chase:b")


@pytest.fixture
def keys(monkeypatch):
    monkeypatch.setenv("PLAID_CLIENT_ID", "id")
    monkeypatch.setenv("PLAID_SECRET", "secret")


@pytest.mark.parametrize(
    ("env", "expected"),
    [("sandbox", PlaidEnvironment.SANDBOX), ("Production", PlaidEnvironment.PRODUCTION)],
)
def test_client_uses_plaid_env(keys, monkeypatch, env, expected):
    monkeypatch.setenv("PLAID_ENV", env)
    seen = {}
    monkeypatch.setattr(plaid_client, "Plaid", lambda **kw: seen.update(kw))
    plaid_client.make_client()
    assert seen["environment"] is expected
    assert seen["max_retries"] == 0
    assert seen["timeout"] == 30.0


@pytest.mark.parametrize("env", [None, "", "development"])
def test_client_requires_explicit_env(keys, monkeypatch, env):
    if env is None:
        monkeypatch.delenv("PLAID_ENV", raising=False)
    else:
        monkeypatch.setenv("PLAID_ENV", env)
    with pytest.raises(ValueError, match="PLAID_ENV"):
        plaid_client.make_client()
