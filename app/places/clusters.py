"""Group recent locations into clusters, and draw a box around each one.

Boxes, and the areas they combine into, are shapely polygons in degrees, with
points as (longitude, latitude). One that would cross the 180th meridian isn't supported.
"""

from collections.abc import Collection, Mapping
from dataclasses import dataclass
from uuid import UUID

import numpy as np
from shapely import LineString, MultiPoint, Polygon, box, contains_xy, get_parts, union_all
from shapely.affinity import rotate, scale


EARTH_RADIUS_M = 6_371_000
METERS_PER_DEGREE = np.pi * EARTH_RADIUS_M / 180
EPS_M = 2500  # how close two points must be to count as neighbors
PADDING_M = 500  # space between a cluster's outermost points and its box


@dataclass(frozen=True)
class Areas:
    """The areas to have, none of which overlap. Each is a box, or several combined."""

    kept: set[UUID]  # stored areas that are still right
    new: list[Polygon]


def meters_between(longitude, latitude, other_longitude, other_latitude) -> np.ndarray:
    """The haversine distance between points in radians, given as numbers or arrays."""
    h = (
        np.sin((latitude - other_latitude) / 2) ** 2
        + np.cos(latitude) * np.cos(other_latitude)
        * np.sin((longitude - other_longitude) / 2) ** 2
    )
    return 2 * EARTH_RADIUS_M * np.arcsin(np.sqrt(np.minimum(h, 1)))


def group(points: np.ndarray) -> list[np.ndarray]:
    """Split (longitude, latitude) rows into clusters: points within EPS_M of each
    other, directly or through other points, are together.

    The same as scikit-learn's DBSCAN with min_samples=1. scikit-learn itself, with
    SciPy, made the app so big that Vercel installed its packages at each cold start.
    """
    longitude, latitude = np.radians(points).T
    left = np.ones(len(points), bool)  # those not in a cluster yet
    clusters = []
    while left.any():
        frontier = [int(np.argmax(left))]
        left[frontier] = False
        members = []
        while frontier:
            i = frontier.pop()
            members.append(i)
            meters = meters_between(longitude, latitude, longitude[i], latitude[i])
            near = np.flatnonzero(left & (meters <= EPS_M))
            left[near] = False
            frontier.extend(near.tolist())
        clusters.append(points[np.sort(members)])
    return clusters


def smallest_box(points: np.ndarray) -> Polygon:
    """The smallest box, at any angle, that holds the points, plus padding."""
    # Work in meters, on a flat map that is accurate near the middle of the points.
    middle = (points.min(axis=0) + points.max(axis=0)) / 2
    per_degree = METERS_PER_DEGREE * np.array([np.cos(np.radians(middle[1])), 1])
    hull = MultiPoint((points - middle) * per_degree).convex_hull
    # The smallest box always shares a direction with one of the hull's edges.
    outline = hull.exterior if isinstance(hull, Polygon) else hull
    angles = [0.0]  # one spot has no edges
    if isinstance(outline, LineString):
        x, y = np.diff(outline.coords, axis=0).T
        angles = np.degrees(np.arctan2(y, x)).tolist()
    # Turn each edge flat, where the smallest box is just the bounds.
    flat = {angle: rotate(hull, -angle, origin=(0, 0)) for angle in angles}
    angle = min(flat, key=lambda a: flat[a].envelope.area)
    min_x, min_y, max_x, max_y = flat[angle].bounds
    padded = box(min_x - PADDING_M, min_y - PADDING_M, max_x + PADDING_M, max_y + PADDING_M)
    in_meters = rotate(padded, angle, origin=(0, 0))
    in_degrees = scale(in_meters, *(1 / per_degree), origin=(0, 0))
    return Polygon(np.array(in_degrees.exterior.coords) + middle)


def combine(areas: Collection[Polygon]) -> list[Polygon]:
    """Join areas that overlap, so that the results don't. Holes are filled, because
    Postgres's polygons can't have any."""
    filled = [Polygon(area.exterior) for area in get_parts(union_all(areas))]
    # Again, as a filled hole may have had another area in it.
    return list(get_parts(union_all(filled)))


def plan_areas(
    coordinates: Collection[tuple[float, float]], stored: Mapping[UUID, Polygon]
) -> Areas:
    """Areas around the clusters of these (latitude, longitude) points. A stored
    area is kept if it holds a whole cluster, even if it's now larger than needed."""
    kept, boxes = {}, []
    for points in group(np.array(coordinates, float).reshape(-1, 2)[:, ::-1]):
        for cluster_id, area in stored.items():
            if contains_xy(area, points).all():
                kept[cluster_id] = area
                break
        else:
            boxes.append(smallest_box(points))

    # Clusters can be far enough apart while their boxes overlap.
    plan = Areas(kept=set(), new=[])
    for area in combine([*kept.values(), *boxes]):
        inside = [i for i, part in kept.items() if area.contains(part.representative_point())]
        new = any(area.contains(box.representative_point()) for box in boxes)
        if len(inside) == 1 and not new:
            plan.kept.update(inside)
        else:
            plan.new.append(area)
    return plan
