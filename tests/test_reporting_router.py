from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from app.main import app


SECRET = "a-long-random-cron-secret"

client = TestClient(app)


@pytest.fixture(autouse=True)
def report_all(monkeypatch):
    monkeypatch.setenv("CRON_SECRET", SECRET)
    with patch("app.routers.reporting.report_all") as report_all:
        yield report_all


def test_credit_card_report_runs_with_the_secret(report_all):
    response = client.post("/reporting/creditcard", headers={"Authorization": f"Bearer {SECRET}"})
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
    report_all.assert_called_once_with()


@pytest.mark.parametrize("headers", [{}, {"Authorization": "Bearer wrong"}], ids=["missing", "wrong"])
def test_bad_secret_is_rejected(headers, report_all):
    assert client.post("/reporting/creditcard", headers=headers).status_code == 401
    report_all.assert_not_called()
