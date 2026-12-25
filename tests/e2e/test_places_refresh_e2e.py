"""The places refresh, from local Overture files into Postgres."""

import time
from unittest.mock import patch

import pytest
from overture_files import square
from sqlalchemy.orm import Session

from app.db import make_engine
from app.places import refresh as places_refresh
from app.places.overture import Overture


pytestmark = pytest.mark.e2e

EAST, WEST = (1, "East", "locality", square(10, 0, 4)), (2, "West", "locality", square(0, 0, 4))
IN_EAST, IN_WEST = (1.0, 11.0), (1.0, 1.0)  # latitude, longitude


@pytest.fixture(autouse=True)
def files(db, overture_files):
    db.execute("TRUNCATE places, place_cities")
    overture_files.write_areas(EAST, WEST)
    overture_files.write_places((1, 11, 1), (2, 12, 2), (3, 1, 1), (4, 100, 1))
    return overture_files


@pytest.fixture
def run(db, database_url, files):
    def run(release="r1", days=30, seconds=60):
        with (
            Overture(release, str(files.root)) as overture,
            Session(make_engine(database_url)) as session,
        ):
            return places_refresh.refresh(session, overture, days, time.monotonic() + seconds)

    return run


def visit(db, point, days_ago=0):
    db.execute(
        "INSERT INTO location_history (username, latitude, longitude, recorded_at)"
        " VALUES ('alice', %s, %s, now() - %s * interval '1 day')",
        [*point, days_ago],
    )


def cities(db):
    return dict(db.execute("SELECT name, release FROM place_cities").fetchall())


def places(db):
    return [i.int for (i,) in db.execute("SELECT id FROM places ORDER BY id").fetchall()]


def test_loads_only_visited_cities_once_per_release(db, run):
    visit(db, IN_EAST)
    assert run()
    assert (cities(db), places(db)) == ({"East": "r1"}, [1, 2])
    with patch.object(Overture, "load_places") as load:
        assert run()
    load.assert_not_called()


def test_new_release_updates_and_adds_but_keeps_dropped_places(db, run, files):
    visit(db, IN_EAST)
    assert run()
    files.write_places((2, 12, 2, {"names": {"primary": "Renamed"}}), (5, 13, 1))
    assert run("r2")
    assert cities(db) == {"East": "r2"}
    names = db.execute("SELECT id, name FROM places ORDER BY id").fetchall()
    assert [(i.int, name) for i, name in names] == [(1, None), (2, "Renamed"), (5, None)]


def test_cities_outside_the_lookback_are_deleted(db, run):
    visit(db, IN_EAST, days_ago=20)
    visit(db, IN_WEST)
    visit(db, (1.0, 100.0))  # In no city.
    assert run()
    assert places(db) == [1, 2, 3]
    assert run(days=15)
    assert (cities(db), places(db)) == ({"West": "r1"}, [3])


def test_one_failing_city_does_not_stop_the_others(db, run):
    visit(db, IN_EAST, days_ago=1)
    visit(db, IN_WEST)
    load = Overture.load_places

    def fail_for_east(self, city):
        if city.name == "East":
            raise RuntimeError
        return load(self, city)

    with patch.object(Overture, "load_places", fail_for_east):
        assert not run()
    assert (cities(db), places(db)) == ({"West": "r1"}, [3])
    assert run()
    assert places(db) == [1, 2, 3]


def test_interrupted_save_leaves_the_old_places(db, run):
    visit(db, IN_EAST)
    assert run()

    def interrupted(self):
        yield {"id": "00000000-0000-0000-0000-000000000009"}

    with patch.object(Overture, "read_places", interrupted):
        assert not run("r2")
    assert (cities(db), places(db)) == ({"East": "r1"}, [1, 2])


def test_failed_lookup_deletes_nothing(db, run):
    visit(db, IN_EAST, days_ago=20)
    assert run()
    with patch.object(Overture, "find_cities", side_effect=OSError), pytest.raises(OSError):
        run(days=15)
    assert places(db) == [1, 2]


def test_no_city_is_started_after_the_deadline(db, run):
    visit(db, IN_EAST)
    assert not run(seconds=-1)
    assert places(db) == []


def test_city_over_the_cap_is_not_loaded(db, run, monkeypatch):
    monkeypatch.setattr(places_refresh, "MAX_PLACES", 2)
    visit(db, IN_EAST, days_ago=1)
    visit(db, IN_WEST)
    assert not run()
    assert (cities(db), places(db)) == ({"East": "r1"}, [1, 2])
