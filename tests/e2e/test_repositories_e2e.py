"""The Plaid and report repositories against Postgres. Locations are covered
by the OwnTracks tests."""

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from unittest.mock import patch

import pytest
from psycopg.errors import CheckViolation, ForeignKeyViolation
from sqlalchemy.orm import Session

from app.db import make_engine
from app.plaid import sync as plaid_sync
from app.repositories.credit_card_reports import CreditCardReportRepository
from app.repositories.plaid_sync import PlaidSyncRepository
from app.repositories.transactions import TransactionRepository


pytestmark = pytest.mark.e2e

HOUR = timedelta(hours=1)


@pytest.fixture
def session(db, database_url):
    db.execute("TRUNCATE plaid_sync, transactions, credit_card_reports")
    with Session(make_engine(database_url)) as session:
        yield session


def row(transaction_id, **overrides):
    return {
        "transaction_id": transaction_id,
        "account_id": "acct",
        "date": date(2026, 12, 1),
        "authorized_date": None,
        "amount": Decimal("12.34"),
        "currency": "USD",
        "name": "COFFEE SHOP 123",
        "merchant_name": None,
        "category": None,
        "category_detail": None,
        "pending": True,
        "payment_channel": None,
        "street": None,
        "city": None,
        "postcode": None,
        "website": None,
        "pending_transaction_id": None,
        "raw": {"id": transaction_id, "tags": ["a"]},
        **overrides,
    }


def claim(session, min_interval=HOUR):
    with session.begin():
        return PlaidSyncRepository(session).claim("chase", min_interval)


def upsert(session, *rows):
    with session.begin():
        TransactionRepository(session).upsert_many("chase", list(rows))


def test_claim_succeeds_once_per_interval(session, db):
    assert claim(session) == (True, None)
    assert claim(session) == (False, None)
    with session.begin():
        PlaidSyncRepository(session).save_cursor("chase", "c1")
    assert db.execute("SELECT last_synced_at IS NOT NULL FROM plaid_sync").fetchone() == (True,)
    db.execute("UPDATE plaid_sync SET last_attempt_at = now() - interval '61 minutes'")
    assert claim(session) == (True, "c1")
    assert claim(session) == (False, None)
    assert claim(session, timedelta(0)) == (True, "c1")


def test_upsert_inserts_then_updates_every_column(session, db):
    upsert(session, row("t1"), row("t2"))
    db.execute("UPDATE transactions SET updated_at = 'epoch'")
    changed = row(
        "t1", account_id="acct2", date=date(2026, 12, 2), authorized_date=date(2026, 12, 1),
        amount=Decimal("-5.00"), currency="EUR", name="CAFE", merchant_name="Cafe",
        category="FOOD", category_detail="FOOD_COFFEE", pending=False,
        payment_channel="in store", street="1 Main St", city="Denver", postcode="80202",
        website="cafe.example", pending_transaction_id="t0", raw={"id": "new"},
    )
    upsert(session, changed)
    columns = ", ".join(changed)
    stored = db.execute(f"SELECT {columns} FROM transactions WHERE transaction_id = 't1'").fetchone()
    assert dict(zip(changed, stored)) == changed
    touched = db.execute(
        "SELECT transaction_id, alias, updated_at > 'epoch' FROM transactions ORDER BY 1"
    ).fetchall()
    assert touched == [("t1", "chase", True), ("t2", "chase", False)]


def test_last_row_wins_when_a_transaction_repeats(session, db):
    upsert(session, row("t1"), row("t1", amount=Decimal("99.00")))
    assert db.execute("SELECT amount FROM transactions").fetchall() == [(Decimal("99.00"),)]


def test_delete_many(session, db):
    upsert(session, row("t1"), row("t2"), row("t3"))
    with session.begin():
        TransactionRepository(session).delete_many(["t1", "t3", "unknown"])
    assert db.execute("SELECT transaction_id FROM transactions").fetchall() == [("t2",)]


def test_failed_save_keeps_the_claim_but_no_changes(session, db):
    changes = plaid_sync.Changes(upserts=["t1"], removed_ids=[], next_cursor="c1")
    with (
        patch("app.plaid.sync.fetch_changes", return_value=changes),
        patch("app.plaid.sync.to_row", side_effect=row),
        patch.object(PlaidSyncRepository, "save_cursor", side_effect=RuntimeError),
        pytest.raises(RuntimeError),
    ):
        plaid_sync.sync_alias(session, None, "chase", "access-x", HOUR)
    assert db.execute("SELECT count(*) FROM transactions").fetchone() == (0,)
    assert db.execute("SELECT alias, cursor FROM plaid_sync").fetchall() == [("chase", None)]


@pytest.fixture
def locations(db):
    """Phone locations for reports to link to."""
    db.cursor().executemany(
        "INSERT INTO location_history (id, username, latitude, longitude, recorded_at)"
        " OVERRIDING SYSTEM VALUE VALUES (%s, 'alice', 0, 0, now())",
        [(1,), (2,), (3,), (2**40,)],
    )


def report(session, *rows):
    with session.begin():
        CreditCardReportRepository(session).add_many(list(rows))


def unreported(session, synced_before=datetime.max.replace(tzinfo=timezone.utc)):
    with session.begin():
        found = CreditCardReportRepository(session).unreported_transactions(synced_before)
        return [t.transaction_id for t in found]


def test_report_is_stored_and_undecided_by_default(session, db, locations):
    report(session, {"transaction_id": "t1", "location_id": 2**40})
    report(session, {"transaction_id": "t2", "location_id": None, "decision": "ok", "reason": "Home"})
    assert db.execute(
        "SELECT transaction_id, location_id, decision, reason, created_at IS NOT NULL"
        " FROM credit_card_reports ORDER BY 1"
    ).fetchall() == [("t1", 2**40, "undecided", None, True), ("t2", None, "ok", "Home", True)]


def test_database_rejects_an_unknown_decision(session, db):
    with pytest.raises(CheckViolation):
        db.execute(
            "INSERT INTO credit_card_reports (transaction_id, decision)"
            " VALUES ('t1', 'maybe')"
        )


@pytest.mark.parametrize(
    "column, value", [("location_id", "1"), ("place_id", "gen_random_uuid()")]
)
def test_database_rejects_a_link_to_nothing(session, db, column, value):
    with pytest.raises(ForeignKeyViolation):
        db.execute(
            f"INSERT INTO credit_card_reports (transaction_id, {column}) VALUES ('t1', {value})"
        )


def test_second_report_for_a_transaction_keeps_the_first(session, db, locations):
    report(session, {"transaction_id": "t1", "location_id": 1})
    report(
        session,
        {"transaction_id": "t1", "location_id": 2},
        {"transaction_id": "t2", "location_id": 3},
    )
    assert db.execute(
        "SELECT transaction_id, location_id FROM credit_card_reports ORDER BY 1"
    ).fetchall() == [("t1", 1), ("t2", 3)]


def test_unreported_transactions_are_oldest_first(session):
    upsert(
        session,
        row("t1", date=date(2026, 12, 3)),
        row("t2", date=date(2026, 12, 2)),
        row("reported"),
        row("posted", pending=False),
    )
    report(session, {"transaction_id": "reported", "location_id": None})
    assert unreported(session) == ["posted", "t2", "t1"]


def test_unreported_transactions_were_synced_before_the_given_time(session, db):
    upsert(session, row("before"), row("at"), row("after"))
    time = datetime(2026, 12, 2, tzinfo=timezone.utc)
    for transaction_id, seconds in (("before", -1), ("at", 0), ("after", 1)):
        db.execute(
            "UPDATE transactions SET updated_at = %s WHERE transaction_id = %s",
            [time + timedelta(seconds=seconds), transaction_id],
        )
    assert unreported(session, time) == ["before"]


def test_report_outlives_its_charge_posting(session, db, locations):
    upsert(session, row("pending"))
    report(session, {"transaction_id": "pending", "location_id": 1})
    # What a sync does when Plaid says the charge posted.
    with session.begin():
        transactions = TransactionRepository(session)
        posted = row("posted", pending=False, pending_transaction_id="pending")
        transactions.upsert_many("chase", [posted])
        transactions.delete_many(["pending"])
    assert unreported(session) == []
    assert db.execute(
        "SELECT t.transaction_id, r.location_id FROM transactions t"
        " JOIN credit_card_reports r ON r.transaction_id = t.pending_transaction_id"
    ).fetchall() == [("posted", 1)]
