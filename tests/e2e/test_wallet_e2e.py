from datetime import UTC, datetime, timedelta

import httpx
import pytest


pytestmark = pytest.mark.e2e

ALICE = ("alice-iphone", "pw1")


@pytest.fixture(autouse=True)
def empty(db):
    db.execute("TRUNCATE wallet_transactions")


def post(server, auth=ALICE, **kwargs):
    return httpx.post(f"{server}/wallet/transactions", auth=auth, **kwargs)


def rows(db):
    return db.execute("SELECT username, raw FROM wallet_transactions ORDER BY id").fetchall()


def test_each_tap_is_stored_as_sent(server, db):
    tap = {"amount": "$4.50", "merchant": "Café", "card": None, "latitude": 48.856826}
    # Two equal taps can both be real.
    for body in (tap, tap, {}):
        response = post(server, json=body)
        assert response.status_code == 200
        assert response.json() == {"status": "ok"}
    assert rows(db) == [("alice-iphone", tap), ("alice-iphone", tap), ("alice-iphone", {})]
    received_at = db.execute("SELECT max(received_at) FROM wallet_transactions").fetchone()[0]
    assert abs(datetime.now(UTC) - received_at) < timedelta(minutes=1)


def test_values_that_jsonb_rejects_do_not_lose_the_tap(server, db):
    body = rb'{"amount": NaN, "far": 1e999, "merchant": "a\u0000b", "name\u0000": "\ud800"}'
    assert post(server, content=body, headers={"Content-Type": "application/json"}).status_code == 200
    assert rows(db) == [
        (
            "alice-iphone",
            {"amount": "nan", "far": "inf", "merchant": "a\ufffdb", "name\ufffd": "\ufffd"},
        )
    ]


def test_bad_login_or_body_stores_nothing(server, db):
    assert post(server, auth=("alice-iphone", "wrong"), json={}).status_code == 401
    assert post(server, json=[]).status_code == 422
    assert rows(db) == []
