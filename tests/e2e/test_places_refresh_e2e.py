"""The places refresh, from local Overture files into Postgres."""

import time
from unittest.mock import patch

import pytest
from shapely import Point
from sqlalchemy.orm import Session

from app.db import make_engine
from app.places import refresh as places_refresh
from app.places.overture import Overture


pytestmark = pytest.mark.e2e

# Latitude, longitude. A box reaches 0.0045 degrees (500 m) past its points, and
# points up to 0.022 degrees (2,500 m) apart share one.
EAST, EAST_2, EAST_3, WEST = (0.0, 10.0), (0.0, 10.02), (0.0, 10.04), (0.0, 1.0)


@pytest.fixture(autouse=True)
def files(db, overture_files):
    db.execute("TRUNCATE places, place_clusters, places_refresh, credit_card_reports")
    overture_files.write_places((1, 10, 0), (2, 10.001, 0), (3, 10.021, 0), (4, 1, 0), (5, 10, 1))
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


def clusters(db):
    return dict(db.execute("SELECT id, release FROM place_clusters").fetchall())


def places(db):
    return [i.int for (i,) in db.execute("SELECT id FROM places ORDER BY id").fetchall()]


def last_refresh(db):
    return db.execute("SELECT started_at FROM places_refresh").fetchall()


def failing_near(point):
    """Make downloads of a box that holds this point fail."""
    load = Overture.load_places

    def load_places(self, box):
        if box.contains(Point(point[1], point[0])):
            raise RuntimeError
        return load(self, box)

    return patch.object(Overture, "load_places", load_places)


def test_loads_only_around_visits_once_per_release(db, run):
    visit(db, EAST)
    assert run()
    assert (list(clusters(db).values()), places(db)) == (["r1"], [1, 2])
    visit(db, (0.001, 10.001))  # Inside the box.
    with patch.object(Overture, "load_places") as load:
        assert run()
    load.assert_not_called()


def test_visit_outside_the_box_grows_it(db, run):
    visit(db, EAST)
    assert run()
    visit(db, EAST_2)
    assert run()
    assert (len(clusters(db)), places(db)) == (1, [1, 2, 3])


def test_visit_between_two_clusters_merges_them(db, run):
    visit(db, EAST)
    visit(db, EAST_3)
    assert run()
    assert (len(clusters(db)), places(db)) == (2, [1, 2])
    visit(db, EAST_2)
    assert run()
    assert (len(clusters(db)), places(db)) == (1, [1, 2, 3])


def test_new_release_updates_and_adds_but_keeps_dropped_places(db, run, files):
    visit(db, EAST)
    assert run()
    files.write_places((2, 10.001, 0, {"names": {"primary": "Renamed"}}), (6, 10, 0.001))
    assert run("r2")
    assert list(clusters(db).values()) == ["r2"]
    names = db.execute("SELECT id, name FROM places ORDER BY id").fetchall()
    assert [(i.int, name) for i, name in names] == [(1, None), (2, "Renamed"), (6, None)]


def test_box_shrinks_only_with_a_new_release(db, run):
    visit(db, EAST, days_ago=20)
    visit(db, EAST_2)
    assert run()
    assert run(days=15)
    assert places(db) == [1, 2, 3]
    assert run("r2", days=15)
    assert places(db) == [3]


def test_clusters_outside_the_lookback_are_deleted(db, run):
    visit(db, EAST, days_ago=20)
    visit(db, WEST)
    assert run()
    assert places(db) == [1, 2, 4]
    assert run(days=15)
    assert (len(clusters(db)), places(db)) == (1, [4])
    db.execute("TRUNCATE location_history, credit_card_reports")
    assert run()
    assert (clusters(db), places(db)) == ({}, [])


def test_only_a_successful_refresh_saves_when_it_started(db, run):
    visit(db, EAST)
    with failing_near(EAST):
        assert not run()
    assert last_refresh(db) == []

    before = db.execute("SELECT now()").fetchone()
    loaded = []

    def load_places(self, box, load=Overture.load_places):
        loaded.append(db.execute("SELECT clock_timestamp()").fetchone())
        return load(self, box)

    with patch.object(Overture, "load_places", load_places):
        assert run()
    first = last_refresh(db)
    assert before < first[0] < loaded[0]

    # Nothing new to load.
    assert run()
    second = last_refresh(db)
    assert len(second) == 1 and second > first

    visit(db, WEST)
    with failing_near(WEST):
        assert not run()
    assert last_refresh(db) == second


def test_one_failing_cluster_does_not_stop_the_others(db, run):
    visit(db, EAST)
    visit(db, WEST)
    with failing_near(EAST):
        assert not run()
    assert places(db) == [4]
    assert run()
    assert places(db) == [1, 2, 4]


def test_failed_merge_keeps_the_boxes_it_would_have_replaced(db, run):
    visit(db, EAST)
    visit(db, EAST_3)
    visit(db, WEST, days_ago=20)
    assert run()
    assert (len(clusters(db)), places(db)) == (3, [1, 2, 4])
    visit(db, EAST_2)
    with failing_near(EAST_2):
        assert not run(days=15)
    # West goes, as it has nothing to do with the failure.
    assert (len(clusters(db)), places(db)) == (2, [1, 2])


def test_failed_part_of_a_split_keeps_its_places(db, run):
    visit(db, EAST)
    visit(db, EAST_2, days_ago=20)
    visit(db, EAST_3)
    assert run()
    assert (len(clusters(db)), places(db)) == (1, [1, 2, 3])
    # In the new release, the two ends get a box each.
    with failing_near(EAST):
        assert not run("r2", days=15)
    assert {1, 2} <= set(places(db))
    assert run("r2", days=15)
    assert (list(clusters(db).values()), places(db)) == (["r2", "r2"], [1, 2])


def test_interrupted_save_leaves_the_old_places(db, run):
    visit(db, EAST)
    assert run()

    def interrupted(self):
        yield {"id": "00000000-0000-0000-0000-000000000009"}

    with patch("app.places.overture.LoadedPlaces.read", interrupted):
        assert not run("r2")
    assert (list(clusters(db).values()), places(db)) == (["r1"], [1, 2])


def test_failed_planning_deletes_nothing(db, run):
    visit(db, EAST, days_ago=20)
    assert run()
    with patch.object(places_refresh, "plan_areas", side_effect=OSError), pytest.raises(OSError):
        run(days=15)
    assert places(db) == [1, 2]


def test_no_cluster_is_loaded_after_the_deadline(db, run):
    visit(db, EAST)
    with patch.object(Overture, "load_places") as load:
        assert not run(seconds=-1)
    load.assert_not_called()
    assert places(db) == []


def test_cluster_over_the_cap_is_not_loaded(db, run, monkeypatch):
    monkeypatch.setattr(places_refresh, "MAX_PLACES", 2)
    visit(db, EAST)
    assert run()
    # Places that are already loaded don't count twice.
    assert run("r2")
    visit(db, WEST)
    assert not run("r2")
    assert (list(clusters(db).values()), places(db)) == (["r2"], [1, 2])
