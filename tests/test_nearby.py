"""Dating fixes and measuring how far places are from them, near the equator unless
they say otherwise, where a degree is about 111 km both ways."""

from datetime import date, datetime
from unittest.mock import patch

import pytest

from app.models import BankTransaction, LocationHistory, Place
from app.reporting.nearby import local_date, transactions_to_report, within_reach
from app.utils import METERS_PER_DEGREE


DENVER = (39.74, -104.99)
NEW_YORK = (40.71, -74.01)
KIRITIMATI = (1.87, -157.43)  # UTC+14
PAGO_PAGO = (-14.28, -170.70)  # UTC-11


def fix(meters_east=0, accuracy=None):
    return LocationHistory(
        latitude=0, longitude=meters_east / METERS_PER_DEGREE, accuracy=accuracy
    )


def place(name, meters_east):
    return Place(name=name, latitude=0, longitude=meters_east / METERS_PER_DEGREE)


def found(places, fixes):
    return [(n.place.name, round(n.meters)) for n in within_reach(places, fixes)]


def test_online_transactions_are_not_reported():
    channels = ["in store", "online", "other", None]
    unreported = [BankTransaction(payment_channel=channel) for channel in channels]
    with patch("app.reporting.nearby.CreditCardReportRepository") as repository:
        repository.return_value.unreported_transactions.return_value = unreported
        found = transactions_to_report(None)
    assert [t.payment_channel for t in found] == ["in store", "other", None]


@pytest.mark.parametrize(
    "where, recorded_at, expected",
    [
        (DENVER, "2026-12-02T06:59:59Z", date(2026, 12, 1)),
        (DENVER, "2026-12-02T07:00:00Z", date(2026, 12, 2)),
        # The same moment is already the next day further east.
        (NEW_YORK, "2026-12-02T06:59:59Z", date(2026, 12, 2)),
        # An hour earlier in UTC while daylight saving time lasts.
        (DENVER, "2026-07-02T05:59:59Z", date(2026, 7, 1)),
        (DENVER, "2026-07-02T06:00:00Z", date(2026, 7, 2)),
        (KIRITIMATI, "2026-12-01T10:00:00Z", date(2026, 12, 2)),
        (PAGO_PAGO, "2026-12-02T10:59:59Z", date(2026, 12, 1)),
    ],
)
def test_local_date(where, recorded_at, expected):
    latitude, longitude = where
    moment = datetime.fromisoformat(recorded_at)
    assert local_date(
        LocationHistory(latitude=latitude, longitude=longitude, recorded_at=moment)
    ) == expected


@pytest.mark.parametrize(
    "accuracy, expected",
    [
        (None, [("a", 499)]),
        (10, [("a", 499)]),
        (600, [("a", 499), ("b", 501)]),
    ],
)
def test_reach_is_the_accuracy_but_at_least_500_m(accuracy, expected):
    places = [place("c", 601), place("b", 501), place("a", 499)]
    assert found(places, [fix(accuracy=accuracy)]) == expected


def test_distance_is_from_the_nearest_fix_within_reach():
    # 600 m from the first, which only reaches 500, and 900 m from the second.
    fixes = [fix(0), fix(1500, accuracy=1000), fix(700)]
    assert found([place("a", 600)], fixes[:2]) == [("a", 900)]
    assert found([place("a", 600)], fixes) == [("a", 100)]
    assert within_reach([place("a", 600)], fixes[:2])[0].fix is fixes[1]
    assert within_reach([place("a", 600)], fixes)[0].fix is fixes[2]


def test_nothing_is_near_without_fixes_or_places():
    assert within_reach([place("a", 0)], []) == []
    assert within_reach([], [fix()]) == []
