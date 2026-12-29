"""PlaceRepository, and reading recent locations, against Postgres."""

from datetime import datetime, timedelta, timezone
from uuid import UUID

import pytest
from shapely import box
from shapely.affinity import rotate
from sqlalchemy.orm import Session

from app.db import make_engine
from app.repositories.locations import LocationRepository
from app.repositories.places import COLUMNS, PlaceRepository


pytestmark = pytest.mark.e2e

# Places are at longitude -2.5, latitude 1.5 unless they say otherwise.
BOX = rotate(box(-3, 1, -2, 2), 30)
EAST = box(10, 0, 20, 10)


@pytest.fixture
def session(db, database_url):
    db.execute("TRUNCATE places, place_clusters, credit_card_reports")
    with Session(make_engine(database_url)) as session:
        yield session


def place(number, **values):
    row = dict.fromkeys(COLUMNS) | {"id": UUID(int=number), "latitude": 1.5, "longitude": -2.5}
    return row | values


def save(session, release, *places, area=BOX):
    with session.begin():
        PlaceRepository(session).save_cluster(area, release, places)


def test_every_column_is_stored_then_updated(session, db):
    new = place(
        1, name="Café \t\\N", basic_category="cafe", category="coffee_shop",
        category_path=["food", "coffee, tea"], confidence=0.9, operating_status="open",
        brand="B", brand_wikidata="Q1", street="1 Main St", locality="L", region="CA",
        postcode="94601", country="US", websites=["https://example.com"], phones=[],
    )
    for release, row in (("r1", place(1)), ("r2", new)):
        save(session, release, row)
        stored = db.execute(f"SELECT {', '.join(row)} FROM places").fetchall()
        assert [dict(zip(row, values)) for values in stored] == [row]
        with session.begin():
            cluster = {c.release: c.area for c in PlaceRepository(session).clusters()}
        assert cluster[release] == BOX


def test_only_changed_places_are_rewritten_and_missing_ones_stay(session, db):
    save(session, "r1", place(1), place(2), place(3))
    versions = "SELECT id, xmin::text FROM places ORDER BY id"
    before = dict(db.execute(versions).fetchall())
    save(session, "r2", place(1), place(2, name="New"))
    after = dict(db.execute(versions).fetchall())
    assert before.keys() == after.keys()
    assert {i.int for i in after if after[i] != before[i]} == {2}


def test_count_outside_a_box(session):
    save(session, "r1", place(1), place(2), place(3, longitude=15))
    with session.begin():
        assert PlaceRepository(session).count_outside(BOX) == 1
        assert PlaceRepository(session).count_outside(EAST) == 2


def test_clean_up_keeps_only_places_in_a_remaining_or_missing_area(session, db):
    save(session, "r1", place(1), place(2, longitude=15), place(3, longitude=50))
    save(session, "r2", area=EAST)

    def clean_up(retired, missing):
        with session.begin():
            repository = PlaceRepository(session)
            repository.clean_up([c.id for c in repository.clusters() if c.release in retired], missing)
        ids = db.execute("SELECT id FROM places ORDER BY id").fetchall()
        releases = db.execute("SELECT release FROM place_clusters ORDER BY release").fetchall()
        return [i.int for (i,) in ids], [release for (release,) in releases]

    assert clean_up([], [box(49, 0, 51, 2)]) == ([1, 2, 3], ["r1", "r2"])
    assert clean_up([], []) == ([1, 2], ["r1", "r2"])
    assert clean_up(["r1"], []) == ([2], ["r2"])
    assert clean_up(["r2"], []) == ([], [])


def test_clean_up_keeps_places_that_reports_link_to(session, db):
    save(session, "r1", place(1), place(2))
    db.execute(
        "INSERT INTO credit_card_reports (transaction_id, place_id) VALUES ('t1', %s), ('t2', NULL)",
        [UUID(int=1)],
    )
    with session.begin():
        repository = PlaceRepository(session)
        repository.clean_up([c.id for c in repository.clusters()], [])
    assert db.execute("SELECT id FROM places").fetchall() == [(UUID(int=1),)]
    assert db.execute("SELECT count(*) FROM place_clusters").fetchone() == (0,)


def test_recent_coordinates(session, db):
    db.cursor().executemany(
        "INSERT INTO location_history (username, latitude, longitude, recorded_at)"
        " VALUES (%s, %s, %s, now() - %s * interval '1 day')",
        [("alice", 1, 2, 1), ("bob", 3, 4, 14), ("alice", 5, 6, 16)],
    )
    with session.begin():
        locations = LocationRepository(session)
        assert locations.recent_coordinates(15) == [(3, 4), (1, 2)]
        assert len(locations.recent_coordinates(30)) == 3


def test_recent_coordinates_leave_out_automotive_fixes(session, db):
    db.cursor().executemany(
        "INSERT INTO location_history (username, latitude, longitude, recorded_at, motion_activities)"
        " VALUES ('alice', %s, 0, now() - %s * interval '1 hour', %s::text[])",
        [
            (1, 6, None),
            (2, 5, []),
            (3, 4, ["walking"]),
            (4, 3, ["automotive"]),
            (5, 2, ["stationary", "automotive"]),
        ],
    )
    with session.begin():
        assert LocationRepository(session).recent_coordinates(1) == [(1, 0), (2, 0), (3, 0)]


def test_locations_between_two_times(session, db):
    start = datetime(2026, 12, 1, tzinfo=timezone.utc)
    db.cursor().executemany(
        "INSERT INTO location_history"
        " (username, latitude, longitude, recorded_at, motion_activities)"
        " VALUES ('alice', %s, 0, %s, %s)",
        [
            (1, start + timedelta(hours=1), None),
            (2, start, ["walking"]),
            (3, start - timedelta(seconds=1), None),
            (4, start + timedelta(hours=2), None),
            (5, start + timedelta(hours=1), ["automotive"]),
        ],
    )
    found = LocationRepository(session).between(start, start + timedelta(hours=2))
    assert [fix.latitude for fix in found] == [2, 1]


def test_open_near(session):
    save(
        session, "r1",
        place(1),
        place(2, operating_status="open"),
        place(3, operating_status="temporarily_closed"),
        place(4, operating_status="permanently_closed"),
        place(5, latitude=1.6),  # 11 km away
        place(6, latitude=5),
    )
    places = PlaceRepository(session)

    def near(*circles):
        return [p.id.int for p in places.open_near(circles)]

    assert near((1.5, -2.5, 500)) == [1, 2]
    assert near((1.5, -2.5, 12_000)) == [1, 2, 5]
    assert near((1.5, -2.5, 500), (5, -2.5, 500)) == [1, 2, 6]
    assert near() == []
