from unittest.mock import MagicMock, patch

from fastapi.testclient import TestClient

from app.main import app
from app.repositories.locations import LocationRepository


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
