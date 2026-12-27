"""Helpers shared by otherwise unrelated parts of the app."""

import numpy as np


EARTH_RADIUS_M = 6_371_000
METERS_PER_DEGREE = np.pi * EARTH_RADIUS_M / 180  # of latitude


def meters_between(longitude, latitude, other_longitude, other_latitude) -> np.ndarray:
    """The haversine distance between points in radians, given as numbers or arrays."""
    h = (
        np.sin((latitude - other_latitude) / 2) ** 2
        + np.cos(latitude) * np.cos(other_latitude)
        * np.sin((longitude - other_longitude) / 2) ** 2
    )
    return 2 * EARTH_RADIUS_M * np.arcsin(np.sqrt(np.minimum(h, 1)))
