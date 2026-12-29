"""The views Claude can query, and the login that can read only them."""

import psycopg
import pytest
from psycopg.errors import InsufficientPrivilege
from psycopg.types.json import Jsonb


pytestmark = pytest.mark.e2e

# How to create Claude's login. Run it as the user the app connects as, so that
# views added later are covered too.
CREATE_READER = """
CREATE ROLE claude_reader LOGIN PASSWORD '<password>';
ALTER ROLE claude_reader SET default_transaction_read_only = on;
ALTER ROLE claude_reader SET statement_timeout = '10s';
GRANT USAGE ON SCHEMA claude TO claude_reader;
GRANT SELECT ON ALL TABLES IN SCHEMA claude TO claude_reader;
ALTER DEFAULT PRIVILEGES IN SCHEMA claude GRANT SELECT ON TABLES TO claude_reader;
"""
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
    "place_clusters": {"id", "release", "refreshed_at"},
    # Not where or what a place is, which would show where the phones were.
    "places": {"cluster_id"},
    "wallet_transactions": {"id", "username", "received_at", "raw_fields"},
}


@pytest.fixture
def reader(db, database_url):
    """A connection as claude_reader."""
    db.execute(CREATE_READER)
    try:
        with psycopg.connect(
            database_url, user="claude_reader", password="<password>", autocommit=True
        ) as conn:
            yield conn
    finally:
        db.execute("DROP OWNED BY claude_reader")
        db.execute("DROP ROLE claude_reader")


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
        # The view reads the column instead.
        "payment_channel": "other",
        "counterparties": [],
        "pending": False,
        "location": {"city": "Paris", "lat": None},
        "payment_meta": {"payee": None},
    }
    db.execute("TRUNCATE transactions")
    db.execute(
        "INSERT INTO transactions (transaction_id, alias, account_id, date, amount, name, pending,"
        " payment_channel, raw)"
        " VALUES ('t1', 'chase', 'acct', '2026-12-01', 1, 'SHOP', false, 'in store', %s)",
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


def test_wallet_transactions_name_the_raw_fields_but_not_their_values(db):
    raw = {
        "amount": "$4.50",
        "merchant": "",
        "card": None,
        "latitude": 48.85,
        "location": {"latitude": 48.85, "street": "Rue Cler", "city": ""},
        "input": {},
    }
    db.execute("TRUNCATE wallet_transactions")
    db.execute("INSERT INTO wallet_transactions (username, raw) VALUES ('alice', %s)", [Jsonb(raw)])
    assert db.execute("SELECT username, raw_fields FROM claude.wallet_transactions").fetchall() == [
        ("alice", ["amount", "latitude", "location.latitude", "location.street"])
    ]


def test_each_place_has_one_cluster_worked_out_from_its_coordinates(db):
    db.execute("TRUNCATE places, place_clusters, credit_card_reports")
    db.execute(
        "INSERT INTO place_clusters (id, area, release) VALUES"
        " ('00000000-0000-0000-0000-000000000001', '((0,0),(4,0),(4,2),(0,2))', 'r1'),"
        # Overlaps the first from longitude 3 to 4.
        " ('00000000-0000-0000-0000-000000000002', '((3,0),(9,0),(9,2),(3,2))', 'r1')"
    )
    db.cursor().executemany(
        "INSERT INTO places (id, longitude, latitude) VALUES (gen_random_uuid(), %s, %s)",
        [(1, 1), (3.5, 1), (8, 1), (1, 8)],
    )
    rows = db.execute("SELECT cluster_id FROM claude.places").fetchall()
    assert sorted(i.int if i else 0 for (i,) in rows) == [0, 1, 1, 2]


def test_login_reads_only_the_views(db, reader):
    for view in COLUMNS:
        reader.execute(f"SELECT * FROM claude.{view}")
    for table in (
        "location_history", "transactions", "plaid_sync", "place_clusters", "places",
        "wallet_transactions", "alembic_version",
    ):
        with pytest.raises(InsufficientPrivilege):
            reader.execute(f"SELECT * FROM public.{table}")


def test_login_cannot_write_even_with_read_only_mode_off(db, reader):
    reader.execute("SET default_transaction_read_only = off")
    for statement in (
        "DELETE FROM claude.plaid_sync",
        "UPDATE claude.plaid_sync SET alias = 'x'",
        "CREATE TABLE claude.t (i int)",
        "CREATE TABLE public.t (i int)",
    ):
        with pytest.raises(InsufficientPrivilege):
            reader.execute(statement)


def test_login_can_read_a_view_added_later(db, reader):
    db.execute("CREATE VIEW claude.later AS SELECT 1 AS one")
    try:
        assert reader.execute("SELECT one FROM claude.later").fetchone() == (1,)
    finally:
        db.execute("DROP VIEW claude.later")
