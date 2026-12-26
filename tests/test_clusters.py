"""Clustering locations and drawing boxes around them, near the equator, where a
degree is about 111 km both ways. Points are (latitude, longitude)."""

from itertools import combinations
from uuid import UUID

import numpy as np
import pytest
from shapely import Point, box

from app.places.clusters import METERS_PER_DEGREE, plan_boxes, smallest_box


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
    boxes = plan_boxes([], {A: box(0, 0, 1, 1)})
    assert (boxes.kept, boxes.new) == (set(), [])


def test_points_within_reach_of_each_other_share_a_box():
    points = km((0, 0), (2.4, 0), (4.8, 0), (20, 0))
    boxes = plan_boxes(points, {}).new
    assert [[holds(area, p) for p in points] for area in boxes] == [
        [True, True, True, False], [False, False, False, True],
    ]


@pytest.mark.parametrize("latitude", [0, 60, -45])
def test_one_spot_gets_only_padding(latitude):
    [area] = plan_boxes([(latitude, 10)] * 3, {}).new
    assert size_km(area, latitude) == pytest.approx([1, 1], rel=1e-3)
    assert holds(area, (latitude, 10))


def test_box_is_turned_to_fit():
    # A diagonal line, 2 * sqrt(2) km long.
    [area] = plan_boxes(km((0, 0), (1, 1), (2, 2)), {}).new
    assert size_km(area) == pytest.approx([1, 1 + 8**0.5], rel=1e-3)


def test_box_holds_every_point():
    points = np.random.default_rng(0).normal([10, 50], 0.02, (200, 2))
    area = smallest_box(points)
    assert all(area.contains(Point(p)) for p in points)


def test_overlapping_boxes_are_merged():
    # An L of points, and one between its arms, over 2.5 km from the rest.
    ell = [(0, y) for y in range(0, 11, 2)] + [(x, 0) for x in range(2, 11, 2)]
    points = km(*ell, (5.2, 5.2))
    [area] = plan_boxes(points, {}).new
    assert all(holds(area, p) for p in points)


def test_new_boxes_never_overlap():
    points = np.random.default_rng(1).uniform(0, 60 * KM, (150, 2))
    boxes = plan_boxes([tuple(p) for p in points], {}).new
    assert len(boxes) > 1
    assert not any(a.intersects(b) for a, b in combinations(boxes, 2))
    assert all(sum(holds(area, p) for area in boxes) == 1 for p in points)


def test_stored_box_is_kept_while_it_holds_its_cluster():
    stored = {A: box(0, 0, 20 * KM, 20 * KM), B: box(1, 1, 2, 2)}
    # Two clusters in the same box, as the points between them are too old now.
    boxes = plan_boxes(km((0.1, 0.1), (15, 15)), stored)
    assert (boxes.kept, boxes.new) == ({A}, [])


def test_point_outside_the_stored_box_makes_a_new_one():
    points = km((1, 1), (3, 1))
    boxes = plan_boxes(points, {A: box(0, 0, 2 * KM, 2 * KM)})
    assert boxes.kept == set()
    [area] = boxes.new
    assert all(holds(area, p) for p in points)


def test_new_box_that_overlaps_a_stored_one_replaces_it():
    points = km((1, 1), (10.2, 5))
    boxes = plan_boxes(points, {A: box(0, 0, 10 * KM, 10 * KM)})
    assert boxes.kept == set()
    [area] = boxes.new
    assert all(holds(area, p) for p in points)
