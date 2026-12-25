"""Load places from Overture Maps for the cities the phones were in recently, and
delete those of other cities.

Log counts, not city names or errors' messages, which could show where we've been.
"""

import logging
import os
import time
import traceback

from sqlalchemy.orm import Session

from app import db
from app.places.overture import City, Overture, latest_release
from app.repositories.locations import LocationRepository
from app.repositories.places import PlaceRepository


log = logging.getLogger(__name__)

DEFAULT_LOOKBACK_DAYS = 30
# About 400 MB, of the 1 GB that Neon's free plan allows.
MAX_PLACES = 1_000_000
# No city is started after this long. Leaves room to finish the last one before
# Vercel's 300-second limit.
BUDGET_SECONDS = 240.0


class TooManyPlaces(Exception):
    """Loading a city would take the table over MAX_PLACES."""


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


def refresh_city(session: Session, overture: Overture, city: City) -> int:
    """Load a city's places and save them, all or nothing. Returns how many."""
    count = overture.load_places(city)
    places = PlaceRepository(session)
    with session.begin():
        if places.count_outside(city.id) + count > MAX_PLACES:
            raise TooManyPlaces
        places.save_city(city.id, city.name, overture.release, overture.read_places())
    return count


def refresh(session: Session, overture: Overture, days: int, deadline: float) -> bool:
    """Refresh the cities of the last `days` days that aren't already loaded from
    this release, then delete the others.

    Returns False if any city failed or time ran out. The next run picks up
    those that are left. Raises, having changed nothing, if it can't tell which
    cities are recent.
    """
    with session.begin():
        coordinates = LocationRepository(session).recent_coordinates(days)
        releases = PlaceRepository(session).releases()
    cities = overture.find_cities(coordinates)
    stale = [city for city in cities if releases.get(city.id) != overture.release]
    log.info("%d recent cities, %d to load", len(cities), len(stale))
    ok = True
    for number, city in enumerate(stale, 1):
        if time.monotonic() >= deadline:
            log.error("Places refresh ran out of time at city %d of %d", number, len(stale))
            ok = False
            break
        try:
            count = refresh_city(session, overture, city)
            log.info("Loaded %d places for city %d of %d", count, number, len(stale))
        except Exception as e:
            log.error("Loading city %d of %d failed: %s", number, len(stale), _describe(e))
            ok = False
    with session.begin():
        deleted = PlaceRepository(session).delete_cities_except([city.id for city in cities])
    log.info("Deleted %d cities", deleted)
    return ok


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
