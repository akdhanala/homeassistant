from datetime import UTC, datetime

import httpx
import pytest


pytestmark = pytest.mark.e2e

LOCATION = {"_type": "location", "lat": 48.856826, "lon": 2.292713, "tst": 1766246400}
ALICE = ("alice-iphone", "pw1")


def post(server, body=None, auth=ALICE, **kwargs):
    if body is not None:
        kwargs["json"] = body
    return httpx.post(f"{server}/owntracks/update", auth=auth, **kwargs)


def rows(db):
    return db.execute(
        "SELECT username, latitude, longitude, recorded_at FROM location_history ORDER BY id"
    ).fetchall()


def test_startup_creates_the_schema(db):
    assert db.execute("SELECT to_regclass('location_history')").fetchone()[0] is not None


def test_location_is_stored(server, db):
    response = post(server, {**LOCATION, "batt": 11})
    assert response.status_code == 200
    assert response.json() == []
    assert rows(db) == [
        ("alice-iphone", 48.856826, 2.292713, datetime.fromtimestamp(1766246400, UTC)),
    ]


def test_username_comes_from_credentials_not_payload(server, db):
    payload = {**LOCATION, "tid": "AL", "topic": "owntracks/alice-iphone/phone"}
    response = post(server, payload, auth=("bob-pixel", "pw2"))
    assert response.status_code == 200
    assert [r[0] for r in rows(db)] == ["bob-pixel"]


@pytest.mark.parametrize(
    "auth",
    [None, ("alice-iphone", "wrong"), ("mallory", "pw1")],
    ids=["missing", "wrong-password", "unknown-user"],
)
def test_bad_credentials_are_rejected(server, db, auth):
    response = post(server, LOCATION, auth=auth)
    assert response.status_code == 401
    assert response.headers["WWW-Authenticate"] == "Basic"
    assert rows(db) == []


def test_other_type_is_ignored(server, db):
    response = post(server, {"_type": "transition", "event": "enter"})
    assert response.status_code == 200
    assert response.json() == []
    assert rows(db) == []


def test_empty_body_is_ignored(server, db):
    response = post(server, content=b"", headers={"Content-Type": "application/json"})
    assert response.status_code == 200
    assert response.json() == []
    assert rows(db) == []


def test_location_missing_lat_is_rejected(server, db):
    response = post(server, {"_type": "location", "lon": 2.29, "tst": 1766246400})
    assert response.status_code == 422
    assert rows(db) == []


def test_each_post_is_stored_in_order(server, db):
    for tst in (1766246400, 1766246460):
        assert post(server, {**LOCATION, "tst": tst}).status_code == 200
    assert [r[3] for r in rows(db)] == [
        datetime.fromtimestamp(1766246400, UTC),
        datetime.fromtimestamp(1766246460, UTC),
    ]
