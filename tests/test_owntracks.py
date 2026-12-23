from unittest.mock import ANY, MagicMock, patch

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


def sent_details(insert):
    """The optional columns passed to the repository, without the None ones."""
    details = insert.call_args.args[4]
    return {k: v for k, v in details.items() if v is not None}


def test_location_is_stored(insert):
    response = client.post("/owntracks/update", json={**LOCATION, "batt": 11})
    assert response.status_code == 200
    assert response.json() == []
    insert.assert_called_once_with("alice-iphone", 48.856826, 2.292713, 1766246400, ANY)
    assert sent_details(insert) == {"battery": 11}


@pytest.mark.parametrize(
    "bad",
    [
        {"acc": "far"},
        {"acc": 2**31},
        {"batt": None},
        {"p": "high"},
        {"ssid": 5},
        {"poi": "nul\0"},
        {"inregions": "Home"},
        {"inregions": ["Home", 1]},
        {"created_at": "yesterday"},
        {"created_at": 10**30},
    ],
    ids=str,
)
def test_bad_optional_field_is_dropped_but_the_location_is_kept(insert, bad):
    response = client.post("/owntracks/update", json={**LOCATION, **bad, "vel": 5})
    assert response.status_code == 200
    assert sent_details(insert) == {"velocity": 5}


def test_zero_and_empty_values_are_kept(insert):
    client.post("/owntracks/update", json={**LOCATION, "vel": 0, "inregions": []})
    assert sent_details(insert) == {"velocity": 0, "regions": []}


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
    insert.assert_called_once_with("bob-pixel", 48.856826, 2.292713, 1766246400, ANY)


@pytest.fixture
def maybe_sync():
    with patch("app.plaid.sync.maybe_sync") as mock:
        yield mock


def test_location_is_committed_before_plaid_sync(insert, session, maybe_sync):
    order = []
    insert.side_effect = lambda *a: order.append("insert")
    session.begin.return_value.__exit__.side_effect = lambda *a: order.append("commit")
    maybe_sync.side_effect = lambda: order.append("sync")
    response = client.post("/owntracks/update", json=LOCATION)
    assert response.status_code == 200
    assert order == ["insert", "commit", "sync"]


def test_ignored_messages_do_not_trigger_plaid_sync(insert, maybe_sync):
    client.post("/owntracks/update", json={"_type": "transition", "event": "enter"})
    anonymous.post("/owntracks/update", json=LOCATION)
    maybe_sync.assert_not_called()


def test_plaid_sync_failure_does_not_fail_the_update(insert, monkeypatch):
    # The real maybe_sync, with every database call failing.
    monkeypatch.setenv("PLAID_ACCESS_TOKENS", "chase:access-x")
    with patch("app.plaid.sync.db.new_session", side_effect=RuntimeError("db down")):
        response = client.post("/owntracks/update", json=LOCATION)
    assert response.status_code == 200
    assert response.json() == []
    insert.assert_called_once()
