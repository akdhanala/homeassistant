"""Pair transactions with the places the phones were near on the day of each one.

Call these inside a transaction, or before the session is closed: they return rows
that belong to it.
"""

import datetime as dt
from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass
from zoneinfo import ZoneInfo

import numpy as np
from sqlalchemy.orm import Session
from tzfpy import get_tz

from app.models import BankTransaction, LocationHistory, Place
from app.repositories.credit_card_reports import CreditCardReportRepository
from app.repositories.locations import LocationRepository
from app.repositories.places import PlaceRepository
from app.utils import meters_between


MIN_RADIUS_M = 500
# A date starts first where clocks are 14 hours ahead of UTC, and ends last where
# they're 12 behind.
MOST_AHEAD = dt.timedelta(hours=14)
MOST_BEHIND = dt.timedelta(hours=12)


@dataclass(frozen=True)
class NearbyPlace:
    place: Place
    fix: LocationHistory  # the nearest one that it's within reach of
    meters: float  # from that fix


def transactions_to_report(session: Session) -> list[BankTransaction]:
    """The transactions without a report that we'd report on, oldest first.

    Online ones are left out for now, as where the phones were says little about them.
    """
    unreported = CreditCardReportRepository(session).unreported_transactions()
    return [t for t in unreported if t.payment_channel != "online"]


def local_date(fix: LocationHistory) -> dt.date:
    """The date where and when the fix was taken."""
    zone = ZoneInfo(get_tz(fix.longitude, fix.latitude))
    return fix.recorded_at.astimezone(zone).date()


def reach(fix: LocationHistory) -> int:
    """How far from a fix, in meters, the phone may have been to a place it was at."""
    return max(MIN_RADIUS_M, fix.accuracy or 0)


def locations_by_date(
    session: Session, transactions: Iterable[BankTransaction]
) -> dict[dt.date, list[LocationHistory]]:
    """The fixes taken on each date that a transaction was authorized, oldest first.
    Transactions without that date are skipped.

    The bank gives the date where the purchase was made, so each fix is dated in its
    own time zone. On a day of travel, those can differ.
    """
    dates = {t.authorized_date for t in transactions if t.authorized_date is not None}
    locations = LocationRepository(session)
    by_date = {}
    for date in sorted(dates):
        midnight = dt.datetime.combine(date, dt.time.min, dt.UTC)
        fixes = locations.between(
            midnight - MOST_AHEAD, midnight + dt.timedelta(days=1) + MOST_BEHIND
        )
        by_date[date] = [fix for fix in fixes if local_date(fix) == date]
    return by_date


def within_reach(
    places: Collection[Place], fixes: Sequence[LocationHistory]
) -> list[NearbyPlace]:
    """The places within reach of any of the fixes, nearest first."""
    if not places or not fixes:
        return []
    # A row per place, and a column per fix.
    place_points = np.radians([(p.longitude, p.latitude) for p in places])
    fix_points = np.radians([(f.longitude, f.latitude) for f in fixes])
    meters = meters_between(*place_points.T[:, :, None], *fix_points.T)
    # A place can be nearest to a fix that it's out of reach of, so ignore those.
    meters[meters > [reach(fix) for fix in fixes]] = np.inf
    nearest = zip(places, meters.argmin(axis=1), meters.min(axis=1).tolist())
    nearby = [NearbyPlace(p, fixes[i], m) for p, i, m in nearest if m < np.inf]
    return sorted(nearby, key=lambda n: n.meters)


def pois_by_date(
    session: Session, locations: Mapping[dt.date, Sequence[LocationHistory]]
) -> dict[dt.date, list[NearbyPlace]]:
    """The places that aren't closed within reach of each date's fixes, nearest first."""
    places = PlaceRepository(session)
    return {
        date: within_reach(
            places.open_near((fix.latitude, fix.longitude, reach(fix)) for fix in fixes), fixes
        )
        for date, fixes in locations.items()
    }
