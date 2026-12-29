from unittest.mock import MagicMock, patch

from fastapi.testclient import TestClient

from app.main import app
from app.repositories.credit_card_reports import CreditCardReportRepository
from app.repositories.transactions import TransactionRepository


def test_route_uses_one_session_and_closes_it(monkeypatch):
    monkeypatch.delenv("PLAID_ACCESS_TOKENS", raising=False)
    app.state.users = {"alice-iphone": "pw1"}
    with patch("app.db.new_session") as new_session:
        response = TestClient(app).post(
            "/owntracks/update",
            json={"_type": "location", "lat": 48.85, "lon": 2.29, "tst": 1766246400},
            auth=("alice-iphone", "pw1"),
        )
    assert response.status_code == 200
    new_session.assert_called_once_with()
    new_session.return_value.__enter__.return_value.add.assert_called_once()
    new_session.return_value.__exit__.assert_called_once()


def test_empty_changes_run_no_sql():
    session = MagicMock()
    TransactionRepository(session).upsert_many("chase", [])
    TransactionRepository(session).delete_many([])
    CreditCardReportRepository(session).add_many([])
    session.execute.assert_not_called()
