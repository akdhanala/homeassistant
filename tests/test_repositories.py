from datetime import timedelta
from unittest.mock import MagicMock, patch

from fastapi.testclient import TestClient

from app.main import app
from app.repositories.locations import LocationRepository
from app.repositories.plaid_sync import PlaidSyncRepository
from app.repositories.transactions import TransactionRepository


def test_location_add_inserts_one_row():
    conn = MagicMock()
    LocationRepository(conn).add("alice-iphone", 48.85, 2.29, 1766246400)
    sql, params = conn.execute.call_args.args
    assert sql.startswith("INSERT INTO location_history")
    assert params == ("alice-iphone", 48.85, 2.29, 1766246400)


def test_route_uses_an_autocommit_connection_and_closes_it(monkeypatch):
    monkeypatch.delenv("PLAID_ACCESS_TOKENS", raising=False)
    app.state.users = {"alice-iphone": "pw1"}
    with patch("app.db.connect") as connect:
        response = TestClient(app).post(
            "/owntracks/update",
            json={"_type": "location", "lat": 48.85, "lon": 2.29, "tst": 1766246400},
            auth=("alice-iphone", "pw1"),
        )
    assert response.status_code == 200
    connect.assert_called_once_with(autocommit=True)
    connect.return_value.__enter__.return_value.execute.assert_called_once()
    connect.return_value.__exit__.assert_called_once()


def test_claim_returns_the_cursor_when_claimed():
    conn = MagicMock()
    conn.execute.return_value.fetchone.return_value = ("c0",)
    assert PlaidSyncRepository(conn).claim("chase", timedelta(hours=1)) == (True, "c0")
    assert conn.execute.call_args.args[1] == ("chase", timedelta(hours=1))


def test_claim_fails_when_attempted_recently():
    conn = MagicMock()
    conn.execute.return_value.fetchone.return_value = None
    assert PlaidSyncRepository(conn).claim("chase", timedelta(hours=1)) == (False, None)


def test_upsert_many_adds_the_alias_and_wraps_raw_as_jsonb():
    conn = MagicMock()
    TransactionRepository(conn).upsert_many("chase", [{"transaction_id": "t1", "raw": {"a": 1}}])
    cur = conn.cursor.return_value.__enter__.return_value
    [row] = cur.executemany.call_args.args[1]
    assert (row["alias"], row["transaction_id"], row["raw"].obj) == ("chase", "t1", {"a": 1})


def test_empty_changes_run_no_sql():
    conn = MagicMock()
    TransactionRepository(conn).upsert_many("chase", [])
    TransactionRepository(conn).delete_many([])
    conn.cursor.assert_not_called()
    conn.execute.assert_not_called()
