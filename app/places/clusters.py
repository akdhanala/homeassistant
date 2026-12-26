"""Group recent locations into clusters, and draw a box around each one.

Boxes are shapely polygons in degrees, with points as (longitude, latitude).
One that would cross the 180th meridian isn't supported.
"""

from collections.abc import Collection, Mapping
from dataclasses import dataclass
from itertools import combinations
from uuid import UUID

import numpy as np
from shapely import LineString, MultiPoint, Polygon, box, contains_xy
from shapely.affinity import rotate, scale


EARTH_RADIUS_M = 6_371_000
METERS_PER_DEGREE = np.pi * EARTH_RADIUS_M / 180
EPS_M = 2500  # how close two points must be to count as neighbors
MIN_SAMPLES = 1  # how many points within EPS_M (itself included) start a cluster
PADDING_M = 500  # space between a cluster's outermost points and its box


@dataclass(frozen=True)
class Boxes:
    """The boxes to have, none of which overlap."""

    kept: set[UUID]  # stored boxes that are still right
    new: list[Polygon]


def group(points: np.ndarray) -> list[np.ndarray]:
    """Split (longitude, latitude) rows into clusters."""
    # Here because it takes a while to import, which would slow every cold start.
    from sklearn.cluster import DBSCAN

    if not len(points):
        return []
    # DBSCAN's memory grows with the number of pairs of neighbors, so count the many
    # fixes of a phone lying still as one. Four decimals are about 11 meters.
    spots, spot_of_point = np.unique(points.round(4), axis=0, return_inverse=True)
    # Haversine distances take (latitude, longitude) in radians, so meters become radians too.
    labels = DBSCAN(
        eps=EPS_M / EARTH_RADIUS_M,
        min_samples=MIN_SAMPLES,
        metric="haversine",
        algorithm="ball_tree",
    ).fit_predict(np.radians(spots[:, ::-1]))[spot_of_point.ravel()]
    # DBSCAN labels the points that belong to no cluster -1.
    return [points[labels == label] for label in np.unique(labels) if label != -1]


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


def plan_boxes(
    coordinates: Collection[tuple[float, float]], stored: Mapping[UUID, Polygon]
) -> Boxes:
    """Boxes around the clusters of these (latitude, longitude) points. A stored
    box is kept if it holds a whole cluster, even if it's now larger than needed."""

    def fit(points: np.ndarray) -> tuple[np.ndarray, Polygon, UUID | None]:
        for cluster_id, area in stored.items():
            if contains_xy(area, points).all():
                return points, area, cluster_id
        return points, smallest_box(points), None

    clusters = [fit(points) for points in group(np.array(coordinates, float).reshape(-1, 2)[:, ::-1])]
    # Clusters can be far enough apart while their boxes overlap. Merging two can
    # make a box that overlaps a third, so start again after each merge.
    while pair := next(
        ((a, b) for a, b in combinations(range(len(clusters)), 2)
         if clusters[a][1].intersects(clusters[b][1])),
        None,
    ):
        second, first = clusters.pop(pair[1]), clusters.pop(pair[0])
        clusters.append(fit(np.concatenate([first[0], second[0]])))
    return Boxes(
        kept={cluster_id for *_, cluster_id in clusters if cluster_id},
        new=[area for _, area, cluster_id in clusters if not cluster_id],
    )
