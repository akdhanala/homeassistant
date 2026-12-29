from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient

from app.db import get_session
from app.main import app
from app.repositories.wallet_transactions import get_wallet_transaction_repository


URL = "/wallet/transactions"
TAP = {"input": "Coffee Shop", "amount": "$4.50", "merchant": "Coffee Shop", "latitude": 48.85}

client = TestClient(app)
client.auth = ("alice-iphone", "pw1")


@pytest.fixture(autouse=True)
def add():
    """The repository's `add`; no test here touches a database."""
    # TestClient isn't used as a context manager, so lifespan doesn't run.
    app.state.users = {"alice-iphone": "pw1", "bob-pixel": "pw2"}
    repo = MagicMock()
    app.dependency_overrides[get_session] = lambda: MagicMock()
    app.dependency_overrides[get_wallet_transaction_repository] = lambda: repo
    yield repo.add
    del app.dependency_overrides[get_session]
    del app.dependency_overrides[get_wallet_transaction_repository]


@pytest.mark.parametrize(
    "body",
    [TAP, {}, {"amount": None, "merchant": ""}, {"username": "bob-pixel", "a": [{"b": [1, True]}]}],
    ids=str,
)
def test_any_object_is_stored_as_sent_under_the_logins_username(add, body):
    response = client.post(URL, json=body)
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
    add.assert_called_once_with("alice-iphone", body)


def test_what_jsonb_cannot_hold_is_replaced(add):
    body = rb'{"a\u0000": "x\u0000y", "b": [NaN, {"c": -Infinity}], "d": "\ud800", "e": "\ud83d\ude00"}'
    response = client.post(URL, content=body, headers={"Content-Type": "application/json"})
    assert response.status_code == 200
    add.assert_called_once_with(
        "alice-iphone",
        {"a\ufffd": "x\ufffdy", "b": ["nan", {"c": "-inf"}], "d": "\ufffd", "e": "\U0001f600"},
    )


@pytest.mark.parametrize("body", ["[]", '"tap"', "null", "", "{"])
def test_body_that_is_not_an_object_is_rejected(add, body):
    response = client.post(URL, content=body, headers={"Content-Type": "application/json"})
    assert response.status_code == 422
    add.assert_not_called()


@pytest.mark.parametrize("auth", [("alice-iphone", "pw2"), ("mallory", "pw1")], ids=str)
def test_bad_credentials_are_rejected(add, auth):
    assert client.post(URL, json=TAP, auth=auth).status_code == 401
    add.assert_not_called()


def test_missing_credentials_are_rejected(add):
    assert TestClient(app).post(URL, json=TAP).status_code == 401
    add.assert_not_called()
