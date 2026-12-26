"""Load places from Overture Maps around the phones' recent locations, and delete
those anywhere else.

Log counts, not coordinates or errors' messages, which could show where we've been.
"""

import logging
import os
import time
import traceback
from uuid import UUID, uuid4

from shapely import Polygon
from sqlalchemy.orm import Session

from app import db
from app.places.clusters import plan_areas
from app.places.overture import Overture, latest_release
from app.repositories.locations import LocationRepository
from app.repositories.places import PlaceRepository


log = logging.getLogger(__name__)

DEFAULT_LOOKBACK_DAYS = 30
# About 400 MB, of the 1 GB that Neon's free plan allows.
MAX_PLACES = 1_000_000
# No cluster is started after this long. Leaves room to finish the last one before
# Vercel's 300-second limit.
BUDGET_SECONDS = 240.0


class TooManyPlaces(Exception):
    """Loading a cluster would take the table over MAX_PLACES."""


def lookback_days() -> int:
    """PLACES_LOOKBACK_DAYS: how many days of locations count as recent."""
    raw = os.environ.get("PLACES_LOOKBACK_DAYS", "").strip()
    if not raw:
        return DEFAULT_LOOKBACK_DAYS
    try:
        days = int(raw)
    except ValueError:
        days = 0
    if days < 1:
        log.warning("PLACES_LOOKBACK_DAYS isn't a positive whole number; using %d", DEFAULT_LOOKBACK_DAYS)
        return DEFAULT_LOOKBACK_DAYS
    return days


def _describe(error: Exception) -> str:
    """The error's type and where it happened, without its message."""
    frames = "".join(traceback.format_tb(error.__traceback__))
    return f"{type(error).__name__}\n{frames}"


def _replacements(
    areas: list[Polygon], old: dict[UUID, Polygon]
) -> tuple[dict[UUID, Polygon], set[UUID]]:
    """An ID for each new area, and the IDs of the old clusters that are left over.

    An area takes over the ID of the old one it overlaps most, if any. The places in
    both then keep their cluster, so they aren't all rewritten for a new release.
    """
    left = dict(old)
    new = {}
    for area in areas:
        shared = {i: a.intersection(area).area for i, a in left.items() if a.intersects(area)}
        cluster_id = max(shared, key=shared.get) if shared else uuid4()
        left.pop(cluster_id, None)
        new[cluster_id] = area
    return new, set(left)


def refresh_cluster(session: Session, overture: Overture, cluster_id: UUID, area: Polygon) -> int:
    """Load an area's places and save them, all or nothing. Returns how many."""
    places = PlaceRepository(session)
    with overture.load_places(area) as loaded, session.begin():
        if places.count_outside(area) + loaded.count > MAX_PLACES:
            raise TooManyPlaces
        places.save_cluster(cluster_id, area, overture.release, loaded.read())
        return loaded.count


def refresh(session: Session, overture: Overture, days: int, deadline: float) -> bool:
    """Load the places around the last `days` days' locations that aren't already
    loaded from this release, then delete the others.

    Returns False if any cluster failed or time ran out. The next run picks up
    those that are left. Raises, having changed nothing, if it can't tell which
    clusters to have.
    """
    with session.begin():
        coordinates = LocationRepository(session).recent_coordinates(days)
        stored = PlaceRepository(session).clusters()
    areas = plan_areas(coordinates, {c.id: c.area for c in stored if c.release == overture.release})
    old = {c.id: c.area for c in stored if c.id not in areas.kept}
    new, retired = _replacements(areas.new, old)
    log.info("%d recent clusters, %d to load", len(areas.kept) + len(new), len(new))

    missing = dict(new)
    # One at a time, because each download at once would take hundreds of MB more, and
    # Vercel gives the app 2 GB.
    for number, (cluster_id, area) in enumerate(new.items(), 1):
        if time.monotonic() >= deadline:
            log.error("Places refresh ran out of time at cluster %d of %d", number, len(new))
            break
        try:
            count = refresh_cluster(session, overture, cluster_id, area)
            log.info("Loaded %d places for cluster %d of %d", count, number, len(new))
            del missing[cluster_id]
        except Exception as e:
            log.error("Loading cluster %d of %d failed: %s", number, len(new), _describe(e))

    # Keep what an area that failed would have replaced.
    retired = {i for i in retired if not any(old[i].intersects(area) for area in missing.values())}
    with session.begin():
        PlaceRepository(session).clean_up(retired, missing.values())
    log.info("Deleted %d clusters", len(retired))
    return not missing


def refresh_all() -> bool:
    """Refresh from the latest release. Returns False, having logged why, if
    anything failed."""
    deadline = time.monotonic() + BUDGET_SECONDS
    days = lookback_days()
    try:
        with Overture(latest_release()) as overture, db.new_session() as session:
            return refresh(session, overture, days, deadline)
    except Exception as e:
        log.error("Places refresh failed: %s", _describe(e))
        return False
