from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from main import app


LOCATION = {"_type": "location", "lat": 48.856826, "lon": 2.292713, "tst": 1766246400}

client = TestClient(app)
client.auth = ("alice-iphone", "pw1")
anonymous = TestClient(app)


@pytest.fixture(autouse=True)
def users():
    # TestClient isn't used as a context manager, so lifespan doesn't run.
    app.state.users = {"alice-iphone": "pw1", "bob-pixel": "pw2"}


@pytest.fixture
def insert():
    with patch("db.insert_location") as mock:
        yield mock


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
