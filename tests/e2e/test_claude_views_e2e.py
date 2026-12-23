"""The views Claude can query."""

import pytest
from psycopg.types.json import Jsonb


pytestmark = pytest.mark.e2e

COLUMNS = {
    "locations": {
        "id", "username", "recorded_at", "created_at", "accuracy", "velocity", "battery",
        "battery_status", "monitoring_mode", "trigger", "connection", "motion_activities",
        "region_count", "meters_from_previous",
    },
    "transactions": {
        "alias", "date", "authorized_date", "authorized_datetime", "datetime", "currency",
        "category", "category_detail", "pending", "payment_channel", "raw_fields", "updated_at",
    },
    "plaid_sync": {"alias", "last_attempt_at", "last_synced_at"},
}


def test_views_have_only_the_expected_columns(db):
    rows = db.execute(
        "SELECT table_name, column_name FROM information_schema.columns"
        " WHERE table_schema = 'claude'"
    ).fetchall()
    assert {(view, column) for view, columns in COLUMNS.items() for column in columns} == set(rows)


def test_distance_is_from_the_same_phones_previous_fix(db):
    db.cursor().executemany(
        "INSERT INTO location_history (username, latitude, longitude, recorded_at, regions)"
        " VALUES (%s, %s, %s, %s, %s)",
        [
            # Out of order, to check that time decides which fix is previous.
            ("alice", 1, 0, "2026-12-01 12:02Z", None),
            ("alice", 0, 0, "2026-12-01 12:00Z", ["Home", "Town"]),
            ("bob", 50, 50, "2026-12-01 12:01Z", []),
            ("alice", 1, 0, "2026-12-01 12:03Z", None),
        ],
    )
    rows = db.execute(
        "SELECT username, meters_from_previous, region_count FROM claude.locations"
        " ORDER BY username, recorded_at"
    ).fetchall()
    # One degree of latitude is about 111.2 km.
    assert rows == [("alice", None, 2), ("alice", 111195, None), ("alice", 0, None), ("bob", None, 0)]


def test_transactions_name_the_raw_fields_that_have_a_value(db):
    raw = {
        "authorized_datetime": "2026-12-01T00:00:00Z",
        "datetime": None,
        "payment_channel": "in store",
        "counterparties": [],
        "pending": False,
        "location": {"city": "Paris", "lat": None},
        "payment_meta": {"payee": None},
    }
    db.execute("TRUNCATE transactions")
    db.execute(
        "INSERT INTO transactions (transaction_id, alias, account_id, date, amount, name, pending, raw)"
        " VALUES ('t1', 'chase', 'acct', '2026-12-01', 1, 'SHOP', false, %s)",
        [Jsonb(raw)],
    )
    assert db.execute(
        "SELECT authorized_datetime, datetime, payment_channel, raw_fields FROM claude.transactions"
    ).fetchall() == [
        (
            "2026-12-01T00:00:00Z", None, "in store",
            ["authorized_datetime", "location.city", "payment_channel", "pending"],
        )
    ]
