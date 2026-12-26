"""Clustering locations and drawing boxes around them, near the equator, where a
degree is about 111 km both ways. Points are (latitude, longitude)."""

from itertools import combinations
from uuid import UUID

import numpy as np
import pytest
from shapely import Point, box
from shapely.affinity import scale
from sklearn.cluster import DBSCAN

from app.places.clusters import EARTH_RADIUS_M, EPS_M, METERS_PER_DEGREE
from app.places.clusters import group, plan_areas, smallest_box


KM = 1000 / METERS_PER_DEGREE  # in degrees
A, B = UUID(int=1), UUID(int=2)


def km(*points):
    return [(y * KM, x * KM) for x, y in points]


def holds(area, point):
    return area.contains(Point(point[1], point[0]))


def size_km(area, latitude=0.0):
    """The lengths of a box's sides, shortest first."""
    corners = np.array(area.exterior.coords) * [np.cos(np.radians(latitude)), 1] / KM
    return sorted(np.hypot(*np.diff(corners, axis=0).T))[::2]


def test_no_points_have_no_boxes():
    boxes = plan_areas([], {A: box(0, 0, 1, 1)})
    assert (boxes.kept, boxes.new) == (set(), [])


@pytest.mark.parametrize("seed", range(50))
def test_clusters_are_the_same_as_dbscans(seed):
    rng = np.random.default_rng(seed)
    corner = rng.uniform([-170, -65], [170, 65])
    points = corner + rng.uniform(0, rng.uniform(0.01, 1.5), (rng.integers(1, 400), 2))
    labels = DBSCAN(
        eps=EPS_M / EARTH_RADIUS_M, min_samples=1, metric="haversine", algorithm="ball_tree"
    ).fit_predict(np.radians(points[:, ::-1]))
    expected = [points[labels == label].tolist() for label in np.unique(labels)]
    assert sorted(cluster.tolist() for cluster in group(points)) == sorted(expected)


def test_points_within_reach_of_each_other_share_a_box():
    points = km((0, 0), (2.4, 0), (4.8, 0), (20, 0))
    boxes = plan_areas(points, {}).new
    assert [[holds(area, p) for p in points] for area in boxes] == [
        [True, True, True, False], [False, False, False, True],
    ]


@pytest.mark.parametrize("latitude", [0, 60, -45])
def test_one_spot_gets_only_padding(latitude):
    [area] = plan_areas([(latitude, 10)] * 3, {}).new
    assert size_km(area, latitude) == pytest.approx([1, 1], rel=1e-3)
    assert holds(area, (latitude, 10))


def test_box_is_turned_to_fit():
    # A diagonal line, 2 * sqrt(2) km long.
    [area] = plan_areas(km((0, 0), (1, 1), (2, 2)), {}).new
    assert size_km(area) == pytest.approx([1, 1 + 8**0.5], rel=1e-3)


def test_box_holds_every_point():
    points = np.random.default_rng(0).normal([10, 50], 0.02, (200, 2))
    area = smallest_box(points)
    assert all(area.contains(Point(p)) for p in points)


# A U of points, 10 km wide and 4 km high.
U = [(x, 0) for x in range(0, 11, 2)] + [(x, y) for x in (0, 10) for y in (2, 4)]


def test_overlapping_boxes_are_combined_into_their_shape():
    # A line that starts between the arms, over 2.5 km from them.
    points = km(*U, (5, 4), (5, 6), (5, 8))
    [area] = plan_areas(points, {}).new
    assert all(holds(area, p) for p in points)
    # 11 x 5 km and, sticking out of it, 1 x 4 km.
    assert area.area / KM**2 == pytest.approx(59, rel=1e-3)


def test_holes_are_filled_along_with_what_is_in_them():
    sides = [box(0, 0, 20, 1), box(0, 19, 20, 20), box(0, 0, 1, 20), box(19, 0, 20, 20)]
    stored = {UUID(int=i): scale(side, KM, KM, origin=(0, 0)) for i, side in enumerate(sides)}
    points = km((10, 0.5), (10, 19.5), (0.5, 10), (19.5, 10), (10, 10))
    areas = plan_areas(points, stored)
    assert areas.kept == set()
    [area] = areas.new
    assert area.area / KM**2 == pytest.approx(400)


def test_new_boxes_never_overlap():
    points = np.random.default_rng(1).uniform(0, 60 * KM, (150, 2))
    boxes = plan_areas([tuple(p) for p in points], {}).new
    assert len(boxes) > 1
    assert not any(a.intersects(b) for a, b in combinations(boxes, 2))
    assert all(sum(holds(area, p) for area in boxes) == 1 for p in points)


def test_stored_box_is_kept_while_it_holds_its_cluster():
    stored = {A: box(0, 0, 20 * KM, 20 * KM), B: box(1, 1, 2, 2)}
    # Two clusters in the same box, as the points between them are too old now.
    boxes = plan_areas(km((0.1, 0.1), (15, 15)), stored)
    assert (boxes.kept, boxes.new) == ({A}, [])


def test_point_outside_the_stored_box_makes_a_new_one():
    points = km((1, 1), (3, 1))
    boxes = plan_areas(points, {A: box(0, 0, 2 * KM, 2 * KM)})
    assert boxes.kept == set()
    [area] = boxes.new
    assert all(holds(area, p) for p in points)


def test_new_box_is_combined_with_a_stored_one_it_overlaps():
    areas = plan_areas(km((1, 1), (10.2, 5)), {A: box(0, 0, 10 * KM, 10 * KM)})
    assert areas.kept == set()
    [area] = areas.new
    # The stored 10 x 10 km, and 0.7 of the new 1 x 1 km.
    assert area.area / KM**2 == pytest.approx(100.7, rel=1e-3)
