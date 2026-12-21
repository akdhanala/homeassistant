from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from main import app


client = TestClient(app)


@pytest.fixture
def insert():
    with patch("db.insert_location") as mock:
        yield mock


def test_location_is_stored(insert):
    response = client.post(
        "/owntracks/update",
        json={"_type": "location", "lat": 48.856826, "lon": 2.292713, "tst": 1766246400, "batt": 11},
    )
    assert response.status_code == 200
    assert response.json() == []
    insert.assert_called_once_with(48.856826, 2.292713, 1766246400)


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
