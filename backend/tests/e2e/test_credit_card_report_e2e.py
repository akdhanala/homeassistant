"""The credit card report, from the endpoint to the saved rows."""

import time
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch
from uuid import UUID

import httpx
import pytest
from sqlalchemy.orm import Session

from app.db import make_engine
from app.reporting.credit_card import report_all
from app.repositories.credit_card_reports import CreditCardReportRepository
from app.repositories.places import PlaceRepository


pytestmark = pytest.mark.e2e

SECRET = "a-long-random-cron-secret"


@pytest.fixture(scope="module")
def url(database_url, start_server, tmp_path_factory):
    log = tmp_path_factory.mktemp("reporting") / "uvicorn.log"
    with start_server(database_url, log, {"CRON_SECRET": SECRET}) as url:
        yield url


@pytest.fixture(autouse=True)
def data(db):
    """A phone near a Target on December 2, then nearer, and nowhere on December 3.
    Every charge was synced before the last places refresh."""
    db.execute("TRUNCATE transactions, credit_card_reports, places, place_clusters, places_refresh")
    refresh(db, "1 hour")
    db.execute(
        "INSERT INTO location_history (id, username, latitude, longitude, recorded_at)"
        " OVERRIDING SYSTEM VALUE VALUES"
        " (1001, 'alice', 0, 0, '2026-12-02T12:00:00Z'),"
        " (1002, 'alice', 0.0005, 0, '2026-12-02T13:00:00Z')"
    )
    db.execute(
        "INSERT INTO places (id, latitude, longitude, name, street, locality, postcode)"
        " VALUES (%s, 0.001, 0, 'Target', '1 Main St', 'Denver', '80202')",
        [UUID(int=1)],
    )


def refresh(db, after):
    """Make the last refresh start this long after now."""
    db.execute("DELETE FROM places_refresh")
    db.execute("INSERT INTO places_refresh (started_at) VALUES (now() + %s::interval)", [after])


def charge(db, transaction_id, merchant, channel="in store", day=2, **values):
    values |= {
        "transaction_id": transaction_id, "alias": "chase", "account_id": "acct",
        "date": f"2026-12-0{day}", "authorized_date": f"2026-12-0{day}", "amount": 1,
        "name": "POS", "merchant_name": merchant, "pending": True, "payment_channel": channel,
        "raw": "{}",
    }
    db.execute(
        f"INSERT INTO transactions ({', '.join(values)})"
        f" VALUES ({', '.join(['%s'] * len(values))})",
        list(values.values()),
    )


def run(url):
    response = httpx.post(
        f"{url}/reporting/creditcard", headers={"Authorization": f"Bearer {SECRET}"}
    )
    assert response.status_code == 200


def reports(db):
    return db.execute(
        "SELECT transaction_id, decision, location_id, place_id, reason"
        " FROM credit_card_reports ORDER BY 1"
    ).fetchall()


def test_every_transaction_gets_a_report(db, url):
    charge(db, "elsewhere", "Target", street="2 Main St", city="Denver", postcode="80202")
    charge(db, "located", None, street="1 MAIN STREET", city="Denver", postcode="80202")
    charge(db, "named", "TARGET 123")
    charge(db, "online", "Target", channel="online")
    charge(db, "other day", "Target", day=3)
    charge(db, "stranger", "Walmart")
    run(url)
    assert reports(db) == [
        ("elsewhere", "suspected", None, None, "Location matches no place near a phone that day"),
        ("located", "ok", 1002, UUID(int=1), "Location matches Target, near a phone that day"),
        ("named", "ok", 1002, UUID(int=1), "Merchant name matches Target, near a phone that day"),
        ("online", "suspected", None, None, "Online purchase"),
        ("other day", "suspected", None, None, "Not enough information to mark as OK"),
        ("stranger", "suspected", None, None, "Not enough information to mark as OK"),
    ]


def test_charges_without_an_authorized_date_get_a_report(db, url):
    charge(db, "online", "Target", channel="online")
    charge(db, "undated", "Target")
    db.execute("UPDATE transactions SET authorized_date = NULL")
    run(url)
    assert reports(db) == [
        ("online", "suspected", None, None, "Online purchase"),
        ("undated", "suspected", None, None, "Not enough information to mark as OK"),
    ]


def test_a_charge_is_reported_once_even_after_it_posts(db, url):
    run(url)
    assert reports(db) == []
    charge(db, "pending", "Walmart")
    run(url)
    first = reports(db)
    db.execute("DELETE FROM transactions")
    charge(db, "posted", "Target", pending_transaction_id="pending")
    run(url)
    assert reports(db) == first != []


def test_a_review_survives_later_runs(db, url):
    def rows():
        return db.execute("SELECT * FROM credit_card_reports").fetchall()

    charge(db, "pending", "Walmart")
    run(url)
    db.execute("UPDATE credit_card_reports SET reviewed_at = '2026-12-05T12:00:00Z'")
    reviewed = rows()
    assert len(reviewed) == 1
    run(url)
    assert rows() == reviewed
    db.execute("DELETE FROM transactions")
    charge(db, "posted", "Target", pending_transaction_id="pending")
    run(url)
    assert rows() == reviewed


def test_charges_wait_for_a_places_refresh(db, url):
    db.execute("DELETE FROM places_refresh")
    charge(db, "first", "Target")
    charge(db, "online", "Target", channel="online")
    run(url)
    assert reports(db) == []
    refresh(db, "0")
    charge(db, "second", "Target")
    run(url)
    assert [row[0] for row in reports(db)] == ["first", "online"]
    refresh(db, "0")
    run(url)
    assert [row[0] for row in reports(db)] == ["first", "online", "second"]


@pytest.mark.parametrize("purge_starts", ["before saving", "before committing"])
def test_a_purge_waits_for_reports_and_keeps_their_places(db, database_url, purge_starts):
    charge(db, "named", "Target")
    db.execute(
        "INSERT INTO places (id, latitude, longitude, name) VALUES (%s, 0, 0, 'Other')",
        [UUID(int=2)],
    )
    engine = make_engine(database_url)
    add_many = CreditCardReportRepository.add_many

    def purge():
        with Session(engine) as session, session.begin():
            PlaceRepository(session).clean_up([], [])

    def start_purge():
        """Start one, and return once it's waiting for a lock or is done."""
        purges.append(pool.submit(purge))
        deadline = time.monotonic() + 10
        waiting = "SELECT count(*) FROM pg_locks WHERE locktype = 'advisory' AND NOT granted"
        while not purges[0].done() and db.execute(waiting).fetchone() == (0,):
            assert time.monotonic() < deadline
            time.sleep(0.01)

    def add_many_during_purge(self, rows):
        if purge_starts == "before saving":
            start_purge()
        add_many(self, rows)
        if purge_starts == "before committing":
            start_purge()

    purges = []
    with (
        ThreadPoolExecutor() as pool,
        patch("app.db.get_engine", return_value=engine),
        patch.object(CreditCardReportRepository, "add_many", add_many_during_purge),
    ):
        report_all()
        purges[0].result(timeout=10)
    assert [row[:4] for row in reports(db)] == [("named", "ok", 1002, UUID(int=1))]
    assert db.execute("SELECT id FROM places").fetchall() == [(UUID(int=1),)]
