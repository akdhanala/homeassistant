from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.places import refresh


SECRET = "a-long-random-cron-secret"
AUTH = {"Authorization": f"Bearer {SECRET}"}

client = TestClient(app)


@pytest.fixture(autouse=True)
def cron_secret(monkeypatch):
    monkeypatch.setenv("CRON_SECRET", SECRET)


@pytest.mark.parametrize("ok, code", [(True, 200), (False, 500)])
def test_response_says_whether_the_refresh_worked(ok, code):
    with patch("app.routers.places.refresh_all", return_value=ok):
        assert client.post("/places-refresh", headers=AUTH).status_code == code


@pytest.mark.parametrize("headers", [{}, {"Authorization": "Bearer wrong"}], ids=["missing", "wrong"])
def test_bad_secret_is_rejected(headers):
    with patch("app.routers.places.refresh_all") as refresh_all:
        assert client.post("/places-refresh", headers=headers).status_code == 401
    refresh_all.assert_not_called()


def test_failure_is_logged_without_its_message(caplog):
    with patch("app.places.refresh.latest_release", side_effect=OSError("secret place")):
        assert refresh.refresh_all() is False
    assert "OSError" in caplog.text
    assert "secret place" not in caplog.text


@pytest.mark.parametrize(
    "raw, days, warns",
    [
        (None, 30, False), ("", 30, False), ("15", 15, False), ("0", 30, True),
        ("-5", 30, True), ("1.5", 30, True), ("two weeks", 30, True),
    ],
)
def test_lookback_days(monkeypatch, caplog, raw, days, warns):
    if raw is None:
        monkeypatch.delenv("PLACES_LOOKBACK_DAYS", raising=False)
    else:
        monkeypatch.setenv("PLACES_LOOKBACK_DAYS", raw)
    assert refresh.lookback_days() == days
    assert bool(caplog.records) == warns
