"""POST /plaid/sync and /plaid/webhook, against Plaid's sandbox.

Credentials come only from .env.test (see the README), never from
.env or the shell, and must be sandbox keys.
"""

import time
from decimal import Decimal
from pathlib import Path

import httpx
import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from dotenv import dotenv_values
from plaid import Plaid, PlaidEnvironment

from app.plaid import sync as plaid_sync
from app.plaid import webhooks


pytestmark = pytest.mark.e2e

ENV_FILE = Path(__file__).resolve().parents[2] / ".env.test"
LOCATION = {"_type": "location", "lat": 48.856826, "lon": 2.292713, "tst": 1766246400}
# A sandbox token that Plaid rejects, so its sync fails.
INVALID_TOKEN = "access-sandbox-00000000-0000-0000-0000-000000000000"
READY_TIMEOUT_SECONDS = 60.0
SETTLE_SECONDS = 6.0
CRON_SECRET = "e2e-cron-secret-0123456789"


@pytest.fixture(scope="session")
def plaid_env():
    if not ENV_FILE.exists():
        pytest.skip(f"{ENV_FILE.name} is missing; see End-to-end tests in the README")
    values = dotenv_values(ENV_FILE)
    if not values.get("PLAID_CLIENT_ID") or not values.get("PLAID_SECRET"):
        pytest.skip(f"{ENV_FILE.name} needs PLAID_CLIENT_ID and PLAID_SECRET")
    if (values.get("PLAID_ENV") or "").strip().lower() != "sandbox":
        pytest.fail(f"{ENV_FILE.name} must set PLAID_ENV=sandbox")
    return {
        "PLAID_CLIENT_ID": values["PLAID_CLIENT_ID"],
        "PLAID_SECRET": values["PLAID_SECRET"],
        "PLAID_ENV": "sandbox",
    }


@pytest.fixture(scope="session")
def plaid(plaid_env):
    # Always the sandbox, whatever the file says.
    return Plaid(
        environment=PlaidEnvironment.SANDBOX,
        client_id=plaid_env["PLAID_CLIENT_ID"],
        secret=plaid_env["PLAID_SECRET"],
        timeout=30.0,
    )


@pytest.fixture(scope="session")
def access_token(plaid):
    """A new sandbox Item with its transaction history ready. Creating one
    only works with sandbox keys, so production keys fail here."""
    public = plaid.sandbox.create_public_token(
        institution_id="ins_109508", initial_products=["transactions"]
    )
    token = plaid.item.exchange_public_token(public_token=public.public_token).access_token
    deadline = time.monotonic() + READY_TIMEOUT_SECONDS
    # Plaid reports the history complete a few seconds before it returns all of
    # it, so also wait for the number of transactions to stop changing.
    count, changed_at = 0, time.monotonic()
    while True:
        page = plaid.transactions.sync(access_token=token, count=plaid_sync.PAGE_SIZE)
        now = time.monotonic()
        if len(page.added) != count:
            count, changed_at = len(page.added), now
        complete = page.transactions_update_status == "HISTORICAL_UPDATE_COMPLETE"
        if complete and count and now - changed_at >= SETTLE_SECONDS:
            break
        if now >= deadline:
            pytest.fail("Sandbox Item's transaction history wasn't ready in time")
        time.sleep(1)
    yield token
    plaid.item.remove(access_token=token)


@pytest.fixture(scope="module")
def plaid_server(start_server, database_url, tmp_path_factory, plaid_env, access_token):
    # The broken bank goes first, so the tests show that the next one still syncs.
    env = {
        **plaid_env,
        "PLAID_ACCESS_TOKENS": f"broken:{INVALID_TOKEN},sandbox:{access_token}",
        "CRON_SECRET": CRON_SECRET,
    }
    log_path = tmp_path_factory.mktemp("plaid_server") / "uvicorn.log"
    with start_server(database_url, log_path, env) as url:
        yield url


@pytest.fixture(autouse=True)
def empty_plaid_tables(db, plaid_server):
    db.execute("TRUNCATE plaid_sync, transactions")


def post_sync(server, secret=CRON_SECRET):
    return httpx.post(
        f"{server}/plaid/sync", headers={"Authorization": f"Bearer {secret}"}, timeout=60.0
    )


def sync_state(db, alias):
    return db.execute(
        "SELECT cursor, last_attempt_at, last_synced_at FROM plaid_sync WHERE alias = %s", (alias,)
    ).fetchone()


def test_sync_stores_transactions_and_reports_the_broken_bank(plaid_server, db):
    assert post_sync(plaid_server).status_code == 500
    cursor, _, last_synced_at = sync_state(db, "sandbox")
    assert cursor and last_synced_at
    stored = db.execute("SELECT count(*) FROM transactions WHERE alias = 'sandbox'").fetchone()[0]
    assert stored > 0
    cursor, last_attempt_at, last_synced_at = sync_state(db, "broken")
    assert last_attempt_at is not None
    assert cursor is None and last_synced_at is None
    assert db.execute("SELECT count(*) FROM transactions WHERE alias = 'broken'").fetchone()[0] == 0


def test_second_sync_within_ten_minutes_does_not_resync(plaid_server, db):
    post_sync(plaid_server)
    first = sync_state(db, "sandbox")
    # Both banks are skipped, so nothing fails.
    assert post_sync(plaid_server).status_code == 200
    assert sync_state(db, "sandbox") == first


def test_wrong_secret_does_not_sync(plaid_server, db):
    assert post_sync(plaid_server, secret="wrong").status_code == 401
    assert db.execute("SELECT count(*) FROM plaid_sync").fetchone()[0] == 0


def test_location_post_does_not_sync(plaid_server, db):
    response = httpx.post(
        f"{plaid_server}/owntracks/update", json=LOCATION, auth=("alice-iphone", "pw1")
    )
    assert response.status_code == 200
    assert db.execute("SELECT count(*) FROM location_history").fetchone()[0] == 1
    assert db.execute("SELECT count(*) FROM plaid_sync").fetchone()[0] == 0


def test_stored_transactions_match_plaid(plaid_server, db, plaid, access_token):
    post_sync(plaid_server)
    expected = {
        t.transaction_id: Decimal(str(t.amount))
        for t in plaid_sync.fetch_changes(plaid, access_token, None).upserts
    }
    stored = dict(
        db.execute("SELECT transaction_id, amount FROM transactions WHERE alias = 'sandbox'")
    )
    assert stored == expected


def test_webhook_not_signed_by_plaid_does_not_sync(plaid_server, db):
    # Plaid is really asked for this key, and doesn't know it.
    forged = jwt.encode(
        {"iat": int(time.time()), "request_body_sha256": ""},
        ec.generate_private_key(ec.SECP256R1()), algorithm="ES256", headers={"kid": "forged"},
    )
    payload = {"webhook_type": "TRANSACTIONS", "webhook_code": "SYNC_UPDATES_AVAILABLE"}
    for headers in ({}, {"Plaid-Verification": forged}):
        response = httpx.post(
            f"{plaid_server}/plaid/webhook/sandbox", json=payload, headers=headers, timeout=60.0
        )
        assert response.status_code == 401
    assert db.execute("SELECT count(*) FROM plaid_sync").fetchone()[0] == 0


def test_registering_sets_the_webhook_url(plaid, access_token):
    # A reserved domain, so Plaid's test webhook goes nowhere.
    assert webhooks.register(plaid, {"sandbox": access_token}, "https://homeassistant.invalid")
    url = plaid.item.get(access_token=access_token).item.webhook
    assert url == "https://homeassistant.invalid/plaid/webhook/sandbox"
