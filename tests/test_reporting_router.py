import pytest
from fastapi.testclient import TestClient

from app.main import app


SECRET = "a-long-random-cron-secret"

client = TestClient(app)


@pytest.fixture(autouse=True)
def cron_secret(monkeypatch):
    monkeypatch.setenv("CRON_SECRET", SECRET)


def test_credit_card_report_runs_with_the_secret():
    response = client.post("/reporting/creditcard", headers={"Authorization": f"Bearer {SECRET}"})
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


@pytest.mark.parametrize("headers", [{}, {"Authorization": "Bearer wrong"}], ids=["missing", "wrong"])
def test_bad_secret_is_rejected(headers):
    assert client.post("/reporting/creditcard", headers=headers).status_code == 401
