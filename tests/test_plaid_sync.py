from datetime import date, timedelta
from decimal import Decimal
from unittest.mock import MagicMock, patch

import pytest
from plaid import PlaidError, Transaction, TransactionsSyncResponse
from plaid.errors import BadRequestError, TooManyRequestsError

from app.plaid import sync as plaid_sync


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


def test_to_row():
    row = plaid_sync.to_row(txn(
        "t1", authorized_date="2026-11-30", website="coffee.example", pending_transaction_id="t0",
        location={"address": "1 Main St", "city": "Denver", "region": "CO", "postal_code": "80202"},
    ))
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
        "payment_channel": "in store",
        "street": "1 Main St",
        "city": "Denver",
        "postcode": "80202",
        "website": "coffee.example",
        "pending_transaction_id": "t0",
    }
    assert raw["transaction_id"] == "t1"


def test_to_row_without_category_or_iso_currency():
    row = plaid_sync.to_row(txn(
        "t1", personal_finance_category=None, iso_currency_code=None, unofficial_currency_code="BTC",
    ))
    assert (row["category"], row["category_detail"], row["currency"]) == (None, None, "BTC")


def test_to_row_without_a_location_website_or_pending_charge():
    row = plaid_sync.to_row(txn("t1"))
    columns = ("street", "city", "postcode", "website", "pending_transaction_id")
    assert [row[column] for column in columns] == [None] * 5


@pytest.fixture
def db_mock():
    with patch("app.plaid.sync.db") as mock:
        yield mock


@pytest.fixture
def repos():
    """The sync state and transaction repositories sync_alias builds."""
    with (
        patch("app.plaid.sync.PlaidSyncRepository") as sync_state,
        patch("app.plaid.sync.TransactionRepository") as transactions,
    ):
        yield sync_state.return_value, transactions.return_value


def test_sync_alias_commits_the_claim_then_saves_everything_together(repos):
    sync_state, transactions = repos
    client = client_returning(page("c1", False, added=[txn("t1")], removed=["t0"]))
    session = MagicMock()
    in_transaction = []
    session.begin.return_value.__enter__.side_effect = lambda: in_transaction.append(True)
    session.begin.return_value.__exit__.side_effect = lambda *a: in_transaction.clear()
    saved = []
    sync_state.claim.side_effect = lambda *a: saved.append(("claim", *a, bool(in_transaction))) or (True, "c0")
    transactions.upsert_many.side_effect = lambda alias, rows: saved.append(
        ("upsert", alias, [r["transaction_id"] for r in rows], bool(in_transaction)))
    transactions.delete_many.side_effect = lambda ids: saved.append(("delete", ids, bool(in_transaction)))
    sync_state.save_cursor.side_effect = lambda alias, cursor: saved.append(
        ("cursor", alias, cursor, bool(in_transaction)))
    assert plaid_sync.sync_alias(session, client, "chase", "access-x", timedelta(hours=1))
    assert saved == [
        ("claim", "chase", timedelta(hours=1), True),
        ("upsert", "chase", ["t1"], True),
        ("delete", ["t0"], True),
        ("cursor", "chase", "c1", True),
    ]
    # Two transactions: the claim's ended before the save's began.
    assert session.begin.call_count == 2
    assert cursors_sent(client) == ["c0"]


def test_sync_alias_skips_when_recently_attempted(repos):
    sync_state, transactions = repos
    sync_state.claim.return_value = (False, None)
    client = client_returning()
    assert not plaid_sync.sync_alias(MagicMock(), client, "chase", "access-x", timedelta(hours=1))
    client.transactions.sync.assert_not_called()
    sync_state.save_cursor.assert_not_called()
    transactions.upsert_many.assert_not_called()


def test_sync_alias_saves_nothing_on_failure(repos):
    sync_state, transactions = repos
    sync_state.claim.return_value = (True, "c0")
    client = client_returning(page("c1", True), plaid_error(TooManyRequestsError, "TRANSACTIONS_SYNC_LIMIT"))
    with pytest.raises(TooManyRequestsError):
        plaid_sync.sync_alias(MagicMock(), client, "chase", "access-x", timedelta(hours=1))
    sync_state.save_cursor.assert_not_called()
    transactions.upsert_many.assert_not_called()
    transactions.delete_many.assert_not_called()


@pytest.fixture
def two_banks(monkeypatch):
    monkeypatch.setenv("PLAID_ACCESS_TOKENS", "chase:access-c,amex:access-a")
    with patch("app.plaid.client.shared_client", return_value="client"):
        yield


def test_sync_all_does_nothing_without_tokens(db_mock, monkeypatch):
    monkeypatch.delenv("PLAID_ACCESS_TOKENS", raising=False)
    assert plaid_sync.sync_all()
    db_mock.new_session.assert_not_called()


def test_sync_all_syncs_each_bank_with_one_deadline(db_mock, two_banks):
    with patch("app.plaid.sync.sync_alias") as sync_alias:
        assert plaid_sync.sync_all()
    session = db_mock.new_session.return_value.__enter__.return_value
    db_mock.new_session.assert_called_once_with()
    calls = [c.args for c in sync_alias.call_args_list]
    assert [c[:5] for c in calls] == [
        (session, "client", "chase", "access-c", timedelta(minutes=10)),
        (session, "client", "amex", "access-a", timedelta(minutes=10)),
    ]
    assert calls[0][5] == calls[1][5]


@pytest.mark.parametrize(
    "error",
    [plaid_error(TooManyRequestsError, "TRANSACTIONS_SYNC_LIMIT"), RuntimeError("db down")],
    ids=["plaid", "database"],
)
def test_sync_all_carries_on_after_a_bank_fails(db_mock, two_banks, caplog, error):
    with patch("app.plaid.sync.sync_alias", side_effect=[error, True]) as sync_alias:
        assert not plaid_sync.sync_all()
    assert sync_alias.call_count == 2
    assert "chase failed" in caplog.text
    assert "access-c" not in caplog.text


def test_sync_all_stops_when_a_bank_runs_out_of_time(db_mock, two_banks):
    with patch("app.plaid.sync.sync_alias", side_effect=plaid_sync.DeadlineExceeded) as sync_alias:
        assert not plaid_sync.sync_all()
    assert sync_alias.call_count == 1


def test_sync_all_fails_if_no_time_is_left_for_a_bank(db_mock, two_banks):
    with (
        patch("app.plaid.sync.sync_alias") as sync_alias,
        patch("time.monotonic", side_effect=[0.0, 1.0, plaid_sync.BUDGET_SECONDS]),
    ):
        assert not plaid_sync.sync_all()
    assert sync_alias.call_count == 1


@pytest.mark.parametrize(
    ("result", "outcome"),
    [
        ([True], plaid_sync.Outcome.SYNCED),
        ([False], plaid_sync.Outcome.SKIPPED),
        (plaid_sync.DeadlineExceeded, plaid_sync.Outcome.FAILED),
        (plaid_error(TooManyRequestsError, "TRANSACTIONS_SYNC_LIMIT"), plaid_sync.Outcome.FAILED),
        (RuntimeError("db down"), plaid_sync.Outcome.FAILED),
    ],
    ids=["synced", "skipped", "out-of-time", "plaid", "database"],
)
def test_sync_one_reports_the_outcome(db_mock, two_banks, caplog, result, outcome):
    with patch("app.plaid.sync.sync_alias", side_effect=result) as sync_alias:
        assert plaid_sync.sync_one("chase", "access-c") is outcome
    session = db_mock.new_session.return_value.__enter__.return_value
    assert sync_alias.call_args.args[:5] == (
        session, "client", "chase", "access-c", timedelta(minutes=10))
    assert ("chase" in caplog.text) == (outcome is plaid_sync.Outcome.FAILED)
    assert "access-c" not in caplog.text
