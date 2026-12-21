from datetime import date, timedelta
from decimal import Decimal
from unittest.mock import MagicMock, patch

import pytest
from plaid import PlaidError, Transaction, TransactionsSyncResponse
from plaid.errors import BadRequestError, TooManyRequestsError

import plaid_sync


def txn(transaction_id, **overrides):
    return Transaction.model_validate({
        "transaction_id": transaction_id,
        "account_id": "acct",
        "amount": 12.34,
        "iso_currency_code": "USD",
        "date": "2026-12-01",
        "name": "COFFEE SHOP 123",
        "merchant_name": "Coffee Shop",
        "pending": False,
        "payment_channel": "in store",
        "payment_meta": {},
        "location": {},
        "counterparties": [],
        "personal_finance_category": {"primary": "FOOD_AND_DRINK", "detailed": "FOOD_AND_DRINK_COFFEE"},
        **overrides,
    })


def page(next_cursor, has_more, added=(), modified=(), removed=()):
    return TransactionsSyncResponse.model_validate({
        "transactions_update_status": "HISTORICAL_UPDATE_COMPLETE",
        "accounts": [],
        "added": [t.model_dump(mode="json") for t in added],
        "modified": [t.model_dump(mode="json") for t in modified],
        "removed": [{"transaction_id": i, "account_id": "acct"} for i in removed],
        "next_cursor": next_cursor,
        "has_more": has_more,
        "request_id": "req",
    })


def plaid_error(cls, code):
    return cls(body=PlaidError.model_validate({
        "error_type": "TRANSACTIONS_ERROR",
        "error_code": code,
        "error_message": "message",
        "display_message": None,
        "request_id": "req-123",
    }))


def client_returning(*responses):
    client = MagicMock()
    client.transactions.sync.side_effect = responses
    return client


def cursors_sent(client):
    return [c.kwargs.get("cursor") for c in client.transactions.sync.call_args_list]


def test_pages_are_followed_until_has_more_is_false():
    client = client_returning(
        page("c1", True, added=[txn("t1")]),
        page("c2", True, modified=[txn("t2")]),
        page("c3", False, removed=["t0"]),
    )
    changes = plaid_sync.fetch_changes(client, "access-x", None)
    assert [t.transaction_id for t in changes.upserts] == ["t1", "t2"]
    assert changes.removed_ids == ["t0"]
    assert changes.next_cursor == "c3"
    # No cursor at all on a first sync, then each page's next_cursor.
    assert cursors_sent(client) == [None, "c1", "c2"]
    assert "cursor" not in client.transactions.sync.call_args_list[0].kwargs
    assert all(c.kwargs["access_token"] == "access-x" for c in client.transactions.sync.call_args_list)


def test_mutation_during_pagination_restarts_from_original_cursor():
    mutation = plaid_error(BadRequestError, plaid_sync.MUTATION_DURING_PAGINATION)
    client = client_returning(
        page("c1", True, added=[txn("stale")]),
        mutation,
        page("c1b", True, added=[txn("t1")]),
        page("c2", False, added=[txn("t2")]),
    )
    changes = plaid_sync.fetch_changes(client, "access-x", "c0")
    assert [t.transaction_id for t in changes.upserts] == ["t1", "t2"]
    assert cursors_sent(client) == ["c0", "c1", "c0", "c1b"]


def test_repeated_mutations_give_up():
    mutation = plaid_error(BadRequestError, plaid_sync.MUTATION_DURING_PAGINATION)
    client = client_returning(*[mutation] * (plaid_sync.MAX_RESTARTS + 1))
    with pytest.raises(BadRequestError):
        plaid_sync.fetch_changes(client, "access-x", "c0")


def test_other_errors_are_not_retried():
    client = client_returning(plaid_error(TooManyRequestsError, "TRANSACTIONS_SYNC_LIMIT"))
    with pytest.raises(TooManyRequestsError):
        plaid_sync.fetch_changes(client, "access-x", "c0")
    assert client.transactions.sync.call_count == 1


def test_deadline_stops_before_the_next_page():
    client = client_returning(page("c1", True), page("c2", False))
    with patch("time.monotonic", side_effect=[0.0, 10.0]):
        with pytest.raises(plaid_sync.DeadlineExceeded):
            plaid_sync.fetch_changes(client, "access-x", None, deadline=5.0)
    assert client.transactions.sync.call_count == 1


def test_describe_omits_message_details():
    e = plaid_error(TooManyRequestsError, "TRANSACTIONS_SYNC_LIMIT")
    e.status_code = 429
    assert plaid_sync.describe(e) == "HTTP 429 TRANSACTIONS_ERROR/TRANSACTIONS_SYNC_LIMIT (request_id req-123)"


def test_to_row():
    row = plaid_sync.to_row(txn("t1", authorized_date="2026-11-30"))
    raw = row.pop("raw")
    assert row == {
        "transaction_id": "t1",
        "account_id": "acct",
        "date": date(2026, 12, 1),
        "authorized_date": date(2026, 11, 30),
        "amount": Decimal("12.34"),
        "currency": "USD",
        "name": "COFFEE SHOP 123",
        "merchant_name": "Coffee Shop",
        "category": "FOOD_AND_DRINK",
        "category_detail": "FOOD_AND_DRINK_COFFEE",
        "pending": False,
    }
    assert raw["transaction_id"] == "t1"


def test_to_row_without_category_or_iso_currency():
    row = plaid_sync.to_row(txn(
        "t1", personal_finance_category=None, iso_currency_code=None, unofficial_currency_code="BTC",
    ))
    assert (row["category"], row["category_detail"], row["currency"]) == (None, None, "BTC")


@pytest.fixture
def db_mock():
    with patch("plaid_sync.db") as mock:
        yield mock


def test_sync_alias_saves_changes_and_cursor(db_mock):
    db_mock.claim_sync.return_value = (True, "c0")
    client = client_returning(page("c1", False, added=[txn("t1")], removed=["t0"]))
    conn = object()
    assert plaid_sync.sync_alias(conn, client, "chase", "access-x", timedelta(hours=1))
    db_mock.claim_sync.assert_called_once_with(conn, "chase", timedelta(hours=1))
    _, alias, rows, removed, cursor = db_mock.apply_sync.call_args.args
    assert (alias, [r["transaction_id"] for r in rows], removed, cursor) == ("chase", ["t1"], ["t0"], "c1")
    assert cursors_sent(client) == ["c0"]


def test_sync_alias_skips_when_recently_attempted(db_mock):
    db_mock.claim_sync.return_value = (False, None)
    client = client_returning()
    assert not plaid_sync.sync_alias(object(), client, "chase", "access-x", timedelta(hours=1))
    client.transactions.sync.assert_not_called()
    db_mock.apply_sync.assert_not_called()


def test_sync_alias_saves_nothing_on_failure(db_mock):
    db_mock.claim_sync.return_value = (True, "c0")
    client = client_returning(page("c1", True), plaid_error(TooManyRequestsError, "TRANSACTIONS_SYNC_LIMIT"))
    with pytest.raises(TooManyRequestsError):
        plaid_sync.sync_alias(object(), client, "chase", "access-x", timedelta(hours=1))
    db_mock.apply_sync.assert_not_called()
