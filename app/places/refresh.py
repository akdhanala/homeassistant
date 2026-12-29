"""Load places from Overture Maps around the phones' recent locations, and delete
those anywhere else.

Log counts, not coordinates or errors' messages, which could show where we've been.
"""

import logging
import os
import time
import traceback

from shapely import Polygon
from sqlalchemy import func, select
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


def refresh_cluster(session: Session, overture: Overture, area: Polygon) -> int:
    """Load an area's places and save them, all or nothing. Returns how many."""
    places = PlaceRepository(session)
    with overture.load_places(area) as loaded, session.begin():
        if places.count_outside(area) + loaded.count > MAX_PLACES:
            raise TooManyPlaces
        places.save_cluster(area, overture.release, loaded.read())
        return loaded.count


def refresh(session: Session, overture: Overture, days: int, deadline: float) -> bool:
    """Load the places around the last `days` days' locations that aren't already
    loaded from this release, then delete the others. If that all succeeds, save when
    it started, so that charges synced before then can be reported on.

    Returns False if any cluster failed or time ran out. The next run picks up
    those that are left. Raises, having changed nothing, if it can't tell which
    clusters to have.
    """
    with session.begin():
        # By the database's clock, like the time each transaction was synced.
        started_at = session.scalar(select(func.now()))
        coordinates = LocationRepository(session).recent_coordinates(days)
        stored = PlaceRepository(session).clusters()
    areas = plan_areas(coordinates, {c.id: c.area for c in stored if c.release == overture.release})
    old = {c.id: c.area for c in stored if c.id not in areas.kept}
    new = areas.new
    log.info("%d recent clusters, %d to load", len(areas.kept) + len(new), len(new))

    missing = list(new)
    # One at a time, because each download at once would take hundreds of MB more, and
    # Vercel gives the app 2 GB.
    for number, area in enumerate(new, 1):
        if time.monotonic() >= deadline:
            log.error("Places refresh ran out of time at cluster %d of %d", number, len(new))
            break
        try:
            count = refresh_cluster(session, overture, area)
            log.info("Loaded %d places for cluster %d of %d", count, number, len(new))
            missing.remove(area)
        except Exception as e:
            log.error("Loading cluster %d of %d failed: %s", number, len(new), _describe(e))

    # Keep what an area that failed would have replaced.
    retired = [i for i, area in old.items() if not any(area.intersects(m) for m in missing)]
    with session.begin():
        places = PlaceRepository(session)
        places.clean_up(retired, missing)
        if not missing:
            places.save_refresh(started_at)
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
