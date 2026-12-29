"""Pairing transactions with places against Postgres."""

from datetime import date
from uuid import UUID

import numpy as np
import pytest
from shapely import box
from sqlalchemy.orm import Session

from app.db import make_engine
from app.models import BankTransaction, LocationHistory
from app.reporting.nearby import locations_by_date, pois_by_date, within_reach
from app.repositories.places import COLUMNS, PlaceRepository
from app.utils import METERS_PER_DEGREE


pytestmark = pytest.mark.e2e

DENVER = (39.74, -104.99)
NEW_YORK = (40.71, -74.01)
KIRITIMATI = (1.87, -157.43)  # UTC+14
BAKER_ISLAND = (0.19, -176.48)  # UTC-12
DAY = date(2026, 12, 2)


@pytest.fixture
def session(db, database_url):
    db.execute("TRUNCATE places, place_clusters, credit_card_reports")
    with Session(make_engine(database_url)) as session:
        yield session


def add_fixes(db, *fixes):
    db.cursor().executemany(
        "INSERT INTO location_history"
        " (username, latitude, longitude, recorded_at, motion_activities)"
        " VALUES ('alice', %s, %s, %s, %s)",
        [(*where, at, activities) for where, at, activities in fixes],
    )


def save_places(session, *places):
    rows = [dict.fromkeys(COLUMNS) | {"id": UUID(int=i)} | p for i, p in enumerate(places)]
    with session.begin():
        PlaceRepository(session).save_cluster(box(-1, -1, 1, 1), "r1", rows)


def authorized(*dates):
    return [BankTransaction(authorized_date=d) for d in dates]


def test_fixes_are_dated_where_they_were_taken(session, db):
    add_fixes(
        db,
        (KIRITIMATI, "2026-12-01T09:59:59Z", None),
        (KIRITIMATI, "2026-12-01T10:00:00Z", None),
        (NEW_YORK, "2026-12-02T05:00:00Z", None),
        (DENVER, "2026-12-02T06:00:00Z", None),  # still December 1 there
        (DENVER, "2026-12-02T20:00:00Z", ["automotive"]),
        (DENVER, "2026-12-03T06:59:59Z", None),
        (BAKER_ISLAND, "2026-12-03T11:59:59Z", None),
        (BAKER_ISLAND, "2026-12-03T12:00:00Z", None),
    )
    empty = date(2026, 11, 1)
    found = locations_by_date(session, authorized(DAY, None, empty, DAY))
    assert list(found) == [empty, DAY]
    assert found[empty] == []
    assert [(f.latitude, f.longitude) for f in found[DAY]] == [
        KIRITIMATI, NEW_YORK, DENVER, BAKER_ISLAND,
    ]


def test_each_date_gets_the_open_places_near_its_fixes(session, db):
    add_fixes(db, (DENVER, "2026-12-02T20:00:00Z", None), (NEW_YORK, "2026-12-03T20:00:00Z", None))
    denver = {"latitude": DENVER[0], "longitude": DENVER[1]}
    save_places(
        session,
        denver | {"name": "300 m", "latitude": DENVER[0] + 300 / METERS_PER_DEGREE},
        denver | {"name": "here", "operating_status": "open"},
        denver | {"name": "closed", "operating_status": "permanently_closed"},
        # In the box around the fix, but not in the circle.
        denver | {"name": "corner", "latitude": DENVER[0] + 490 / METERS_PER_DEGREE,
                  "longitude": DENVER[1] + 490 / METERS_PER_DEGREE},
        {"name": "New York", "latitude": NEW_YORK[0], "longitude": NEW_YORK[1]},
    )
    days = [DAY, date(2026, 12, 3), date(2026, 12, 4)]
    found = pois_by_date(session, locations_by_date(session, authorized(*days)))
    assert {d: [n.place.name for n in nearby] for d, nearby in found.items()} == dict(
        zip(days, [["here", "300 m"], ["New York"], []])
    )


@pytest.mark.parametrize("latitude", [0, 40, 70])
def test_the_search_misses_nothing_within_reach(session, latitude):
    rng = np.random.default_rng(latitude)
    spots = rng.uniform([latitude - 0.1, -0.3], [latitude + 0.1, 0.3], (3000, 2)).tolist()
    save_places(session, *({"latitude": lat, "longitude": lon} for lat, lon in spots))
    fixes = [
        LocationHistory(latitude=latitude, longitude=0, accuracy=9000),
        LocationHistory(latitude=latitude + 0.05, longitude=0.1, accuracy=None),
    ]
    [found] = pois_by_date(session, {DAY: fixes}).values()
    everywhere = PlaceRepository(session).open_near([(latitude, 0, 1_000_000)])
    assert len(everywhere) == 3000
    assert 0 < len(found) < 3000
    assert found == within_reach(everywhere, fixes)
