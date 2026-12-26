"""PlaceRepository, and reading recent locations, against Postgres."""

from uuid import UUID

import pytest
from shapely import box
from shapely.affinity import rotate
from sqlalchemy.orm import Session

from app.db import make_engine
from app.repositories.locations import LocationRepository
from app.repositories.places import COLUMNS, PlaceRepository


pytestmark = pytest.mark.e2e

A, B = UUID(int=1), UUID(int=2)
# Places are at longitude -2.5, latitude 1.5 unless they say otherwise.
BOX = rotate(box(-3, 1, -2, 2), 30)
EAST = box(10, 0, 20, 10)


@pytest.fixture
def session(db, database_url):
    db.execute("TRUNCATE places, place_clusters")
    with Session(make_engine(database_url)) as session:
        yield session


def place(number, **values):
    row = dict.fromkeys(COLUMNS) | {"id": UUID(int=number), "latitude": 1.5, "longitude": -2.5}
    del row["cluster_id"]
    return row | values


def save(session, cluster_id, release, *places, area=BOX):
    with session.begin():
        PlaceRepository(session).save_cluster(cluster_id, area, release, places)


def test_every_column_is_stored_then_updated(session, db):
    new = place(
        1, name="Café \t\\N", basic_category="cafe", category="coffee_shop",
        category_path=["food", "coffee, tea"], confidence=0.9, operating_status="open",
        brand="B", brand_wikidata="Q1", street="1 Main St", locality="L", region="CA",
        postcode="94601", country="US", websites=["https://example.com"], phones=[],
    )
    for release, row in (("r1", place(1)), ("r2", new)):
        save(session, A, release, row)
        stored = db.execute(f"SELECT {', '.join(row)} FROM places").fetchall()
        assert [dict(zip(row, values)) for values in stored] == [row]
        with session.begin():
            [cluster] = PlaceRepository(session).clusters()
        assert (cluster.id, cluster.area, cluster.release) == (A, BOX, release)


def test_only_changed_places_are_rewritten_and_missing_ones_stay(session, db):
    save(session, A, "r1", place(1), place(2), place(3))
    versions = "SELECT id, xmin::text FROM places ORDER BY id"
    before = dict(db.execute(versions).fetchall())
    save(session, A, "r2", place(1), place(2, name="New"))
    after = dict(db.execute(versions).fetchall())
    assert before.keys() == after.keys()
    assert {i.int for i in after if after[i] != before[i]} == {2}


def owners(db):
    return {i.int: owner for i, owner in db.execute("SELECT id, cluster_id FROM places").fetchall()}


def clean_up(session, retired=(), missing=()):
    with session.begin():
        PlaceRepository(session).clean_up(retired, missing)


def test_count_outside_a_box(session):
    save(session, A, "r1", place(1), place(2), place(3, longitude=15))
    with session.begin():
        assert PlaceRepository(session).count_outside(BOX) == 1
        assert PlaceRepository(session).count_outside(EAST) == 2


def test_retired_clusters_places_move_or_are_deleted(session, db):
    save(session, A, "r1", place(1), place(2, longitude=15))
    save(session, B, "r1", place(3, longitude=16), area=EAST)
    clean_up(session, retired=[A])
    assert owners(db) == {2: B, 3: B}
    assert db.execute("SELECT id FROM place_clusters").fetchall() == [(B,)]
    clean_up(session, retired=[B])
    assert owners(db) == {}


def test_places_outside_their_clusters_box_move_or_are_deleted(session, db):
    save(session, A, "r1", place(1), place(2, longitude=15), place(3, longitude=50))
    save(session, B, "r1", area=EAST)
    clean_up(session, missing=[box(49, 0, 51, 2)])
    assert owners(db) == {1: A, 2: B, 3: A}
    clean_up(session)
    assert owners(db) == {1: A, 2: B}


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
