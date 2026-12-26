"""Load places from Overture Maps around the phones' recent locations, and delete
those anywhere else.

Log counts, not coordinates or errors' messages, which could show where we've been.
"""

import logging
import os
import time
import traceback
from concurrent.futures import ThreadPoolExecutor, as_completed
from uuid import UUID, uuid4

from shapely import Polygon
from sqlalchemy.orm import Session

from app import db
from app.places.clusters import plan_boxes
from app.places.overture import LoadedPlaces, Overture, latest_release
from app.repositories.locations import LocationRepository
from app.repositories.places import PlaceRepository


log = logging.getLogger(__name__)

DEFAULT_LOOKBACK_DAYS = 30
# About 400 MB, of the 1 GB that Neon's free plan allows.
MAX_PLACES = 1_000_000
# No cluster is started or saved after this long. Leaves room to finish those under
# way before Vercel's 300-second limit.
BUDGET_SECONDS = 240.0
# How many clusters to download at once. More are faster, but each adds hundreds of
# MB, some of it outside DuckDB's memory limit, and Vercel gives the app 2 GB.
DOWNLOADS = 2


class TooManyPlaces(Exception):
    """Loading a cluster would take the table over MAX_PLACES."""


class OutOfTime(Exception):
    """The deadline has passed."""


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
    boxes: list[Polygon], old: dict[UUID, Polygon]
) -> tuple[dict[UUID, Polygon], set[UUID]]:
    """An ID for each new box, and the IDs of the old clusters that are left over.

    A box takes over the ID of the old one it overlaps most, if any. The places in
    both then keep their cluster, so they aren't all rewritten for a new release.
    """
    left = dict(old)
    new = {}
    for box in boxes:
        shared = {i: area.intersection(box).area for i, area in left.items() if area.intersects(box)}
        cluster_id = max(shared, key=shared.get) if shared else uuid4()
        left.pop(cluster_id, None)
        new[cluster_id] = box
    return new, set(left)


def _load(overture: Overture, box: Polygon, deadline: float) -> LoadedPlaces:
    if time.monotonic() >= deadline:
        raise OutOfTime
    return overture.load_places(box)


def _save(session: Session, release: str, cluster_id: UUID, box: Polygon, loaded: LoadedPlaces) -> None:
    """Save a box's places, all or nothing."""
    places = PlaceRepository(session)
    with session.begin():
        if places.count_outside(box) + loaded.count > MAX_PLACES:
            raise TooManyPlaces
        places.save_cluster(cluster_id, box, release, loaded.read())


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
    boxes = plan_boxes(coordinates, {c.id: c.box for c in stored if c.release == overture.release})
    old = {c.id: c.box for c in stored if c.id not in boxes.kept}
    new, retired = _replacements(boxes.new, old)
    log.info("%d recent clusters, %d to load", len(boxes.kept) + len(new), len(new))

    missing = dict(new)
    # Download several at once, but save one at a time, on this thread's session.
    with ThreadPoolExecutor(DOWNLOADS) as pool:
        downloads = {pool.submit(_load, overture, box, deadline): i for i, box in new.items()}
        for number, download in enumerate(as_completed(downloads), 1):
            cluster_id = downloads.pop(download)
            try:
                with download.result() as loaded:
                    if time.monotonic() >= deadline:
                        raise OutOfTime
                    _save(session, overture.release, cluster_id, new[cluster_id], loaded)
                    log.info("Loaded %d places for cluster %d of %d", loaded.count, number, len(new))
                del missing[cluster_id]
            except OutOfTime:
                log.error("Places refresh ran out of time at cluster %d of %d", number, len(new))
            except Exception as e:
                log.error("Loading cluster %d of %d failed: %s", number, len(new), _describe(e))

    # Keep what a box that failed would have replaced.
    retired = {i for i in retired if not any(old[i].intersects(box) for box in missing.values())}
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
