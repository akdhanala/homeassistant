from unittest.mock import MagicMock, patch

import pytest
from fastapi.testclient import TestClient

from app.db import get_session
from app.main import app
from app.repositories.locations import get_location_repository


LOCATION = {"_type": "location", "lat": 48.856826, "lon": 2.292713, "tst": 1766246400}

client = TestClient(app)
client.auth = ("alice-iphone", "pw1")
anonymous = TestClient(app)


@pytest.fixture(autouse=True)
def users():
    # TestClient isn't used as a context manager, so lifespan doesn't run.
    app.state.users = {"alice-iphone": "pw1", "bob-pixel": "pw2"}


@pytest.fixture(autouse=True)
def no_plaid(monkeypatch):
    # Keep a developer's real Plaid config out of these tests.
    monkeypatch.delenv("PLAID_ACCESS_TOKENS", raising=False)


@pytest.fixture(autouse=True)
def session():
    mock = MagicMock()
    app.dependency_overrides[get_session] = lambda: mock
    yield mock
    del app.dependency_overrides[get_session]


@pytest.fixture(autouse=True)
def insert():
    """The location repository's `add`; no test here touches a database."""
    repo = MagicMock()
    app.dependency_overrides[get_location_repository] = lambda: repo
    yield repo.add
    del app.dependency_overrides[get_location_repository]


def test_location_is_stored(insert):
    response = client.post("/owntracks/update", json={**LOCATION, "batt": 11})
    assert response.status_code == 200
    assert response.json() == []
    insert.assert_called_once_with("alice-iphone", 48.856826, 2.292713, 1766246400)


def test_other_type_is_ignored(insert):
    response = client.post("/owntracks/update", json={"_type": "transition", "event": "enter"})
    assert response.status_code == 200
    assert response.json() == []
    insert.assert_not_called()


def test_empty_body_is_ignored(insert):
    response = client.post("/owntracks/update", content=b"", headers={"Content-Type": "application/json"})
    assert response.status_code == 200
    assert response.json() == []
    insert.assert_not_called()


def test_location_missing_lat_is_rejected(insert):
    response = client.post("/owntracks/update", json={"_type": "location", "lon": 2.29, "tst": 1766246400})
    assert response.status_code == 422
    insert.assert_not_called()


def test_missing_credentials_are_rejected(insert):
    response = anonymous.post("/owntracks/update", json=LOCATION)
    assert response.status_code == 401
    assert response.headers["WWW-Authenticate"] == "Basic"
    insert.assert_not_called()


@pytest.mark.parametrize(
    "credentials",
    [("alice-iphone", "wrong"), ("alice-iphone", "pw2"), ("mallory", "pw1")],
    ids=["wrong-password", "other-phones-password", "unknown-user"],
)
def test_bad_credentials_are_rejected(insert, credentials):
    response = client.post("/owntracks/update", json=LOCATION, auth=credentials)
    assert response.status_code == 401
    assert response.headers["WWW-Authenticate"] == "Basic"
    insert.assert_not_called()


def test_username_comes_from_credentials_not_payload(insert):
    payload = {**LOCATION, "tid": "AL", "topic": "owntracks/alice-iphone/phone"}
    response = client.post("/owntracks/update", json=payload, auth=("bob-pixel", "pw2"))
    assert response.status_code == 200
    insert.assert_called_once_with("bob-pixel", 48.856826, 2.292713, 1766246400)


def test_location_post_never_syncs_plaid(insert, monkeypatch):
    monkeypatch.setenv("PLAID_ACCESS_TOKENS", "chase:access-x")
    with (
        patch("app.plaid.sync.sync_all") as sync_all,
        patch("app.plaid.sync.sync_alias") as sync_alias,
    ):
        response = client.post("/owntracks/update", json=LOCATION)
    assert response.status_code == 200
    insert.assert_called_once()
    sync_all.assert_not_called()
    sync_alias.assert_not_called()
