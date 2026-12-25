"""PlaceRepository, and reading recent locations, against Postgres."""

from uuid import UUID

import pytest
from sqlalchemy.orm import Session

from app.db import make_engine
from app.repositories.locations import LocationRepository
from app.repositories.places import COLUMNS, PlaceRepository


pytestmark = pytest.mark.e2e

OAKLAND, PARIS = UUID(int=1), UUID(int=2)


@pytest.fixture
def session(db, database_url):
    db.execute("TRUNCATE places, place_cities")
    with Session(make_engine(database_url)) as session:
        yield session


def place(number, **values):
    row = dict.fromkeys(COLUMNS) | {"id": UUID(int=number), "latitude": 1.5, "longitude": -2.5}
    del row["city_id"]
    return row | values


def save(session, city_id, release, *places):
    with session.begin():
        PlaceRepository(session).save_city(city_id, "City", release, places)


def test_every_column_is_stored_then_updated(session, db):
    new = place(
        1, name="Café \t\\N", basic_category="cafe", category="coffee_shop",
        category_path=["food", "coffee, tea"], confidence=0.9, operating_status="open",
        brand="B", brand_wikidata="Q1", street="1 Main St", locality="L", region="CA",
        postcode="94601", country="US", websites=["https://example.com"], phones=[],
    )
    for release, row in (("r1", place(1)), ("r2", new)):
        save(session, OAKLAND, release, row)
        stored = db.execute(f"SELECT {', '.join(row)} FROM places").fetchall()
        assert [dict(zip(row, values)) for values in stored] == [row]
        assert db.execute("SELECT id, name, release FROM place_cities").fetchall() == [
            (OAKLAND, "City", release)
        ]


def test_only_changed_places_are_rewritten_and_missing_ones_stay(session, db):
    save(session, OAKLAND, "r1", place(1), place(2), place(3))
    versions = "SELECT id, xmin::text FROM places ORDER BY id"
    before = dict(db.execute(versions).fetchall())
    save(session, OAKLAND, "r2", place(1), place(2, name="New"))
    after = dict(db.execute(versions).fetchall())
    assert before.keys() == after.keys()
    assert {i.int for i in after if after[i] != before[i]} == {2}


def test_deleting_other_cities(session, db):
    save(session, OAKLAND, "r1", place(1), place(2))
    save(session, PARIS, "r2", place(3))
    with session.begin():
        repository = PlaceRepository(session)
        assert repository.releases() == {OAKLAND: "r1", PARIS: "r2"}
        assert repository.count_outside(PARIS) == 2
        assert repository.delete_cities_except([PARIS]) == 1
    assert db.execute("SELECT city_id FROM places").fetchall() == [(PARIS,)]
    with session.begin():
        assert PlaceRepository(session).delete_cities_except([]) == 1
    assert db.execute("SELECT count(*) FROM places").fetchone() == (0,)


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
