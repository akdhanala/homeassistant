from datetime import UTC, datetime

import httpx
import pytest
from psycopg.rows import dict_row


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


# Shaped like the iOS app's message with extended data on, and the columns it fills.
IOS_DETAILS = {
    "created_at": (1766246460, "created_at", datetime.fromtimestamp(1766246460, UTC)),
    "acc": (5, "accuracy", 5),
    "alt": (-3, "altitude", -3),
    "vac": (4, "vertical_accuracy", 4),
    "vel": (0, "velocity", 0),
    "cog": (270, "course", 270),
    "p": (101.325, "pressure", 101.325),
    "batt": (83, "battery", 83),
    "bs": (2, "battery_status", 2),
    "m": (-1, "monitoring_mode", -1),
    "t": ("u", "trigger", "u"),
    "conn": ("w", "connection", "w"),
    "ssid": ("Café 📶", "ssid", "Café 📶"),
    "bssid": ("aa:bb:cc:dd:ee:ff", "bssid", "aa:bb:cc:dd:ee:ff"),
    "inregions": (["Home", "Garage"], "regions", ["Home", "Garage"]),
    "inrids": (["6da9cf", "3defa7"], "region_ids", ["6da9cf", "3defa7"]),
    "motionactivities": (["cycling"], "motion_activities", ["cycling"]),
    "poi": ("Eiffel Tower", "poi", "Eiffel Tower"),
    "tag": ("holiday", "tag", "holiday"),
}


def details(db):
    """The one stored row's columns, apart from those every location has."""
    row = db.cursor(row_factory=dict_row).execute("SELECT * FROM location_history").fetchone()
    return {
        k: v for k, v in row.items()
        if k not in ("id", "username", "latitude", "longitude", "recorded_at")
    }


def test_every_detail_is_stored(server, db):
    sent = {key: value for key, (value, _, _) in IOS_DETAILS.items()}
    # Photos and the phone's own identity aren't kept.
    sent |= {"tid": "AL", "topic": "owntracks/a/b", "image": "aGk=", "imagename": "a.jpg"}
    assert post(server, {**LOCATION, **sent}).status_code == 200
    assert details(db) == {column: stored for _, column, stored in IOS_DETAILS.values()}


def test_missing_details_are_null(server, db):
    assert post(server, LOCATION).status_code == 200
    assert details(db) == {column: None for _, column, _ in IOS_DETAILS.values()}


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
