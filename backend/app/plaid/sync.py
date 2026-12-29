"""Pull transactions from Plaid's /transactions/sync into Postgres.

Run a full sync of every bank in PLAID_ACCESS_TOKENS (e.g. the first
backfill, which may be too slow to run inside a request):

    uv run --env-file ../.env python -m app.plaid.sync
"""

import logging
import os
import sys
import time
from dataclasses import dataclass
from datetime import timedelta
from decimal import Decimal
from enum import Enum

from plaid import Plaid, Transaction
from plaid.core.api_error import ApiError
from sqlalchemy.orm import Session

from app import db
from app.plaid import client as plaid_client
from app.plaid.errors import describe, error_code
from app.repositories.plaid_sync import PlaidSyncRepository
from app.repositories.transactions import TransactionRepository


log = logging.getLogger(__name__)

PAGE_SIZE = 500  # Plaid's maximum
MUTATION_DURING_PAGINATION = "TRANSACTIONS_SYNC_MUTATION_DURING_PAGINATION"
MAX_RESTARTS = 3


class DeadlineExceeded(Exception):
    """Ran out of time before Plaid had sent every page."""


@dataclass
class Changes:
    upserts: list[Transaction]
    removed_ids: list[str]
    next_cursor: str


def fetch_changes(
    client: Plaid, access_token: str, cursor: str | None, deadline: float | None = None
) -> Changes:
    """Every change since `cursor`, following pages until has_more is false.

    If the data changes mid-pagination Plaid makes us start over from the
    original cursor, which we do a few times before giving up.
    """
    for attempt in range(MAX_RESTARTS + 1):
        try:
            return _fetch_pages(client, access_token, cursor, deadline)
        except ApiError as e:
            if error_code(e) != MUTATION_DURING_PAGINATION or attempt == MAX_RESTARTS:
                raise
            log.info("Plaid data changed during pagination; restarting")
    raise AssertionError("unreachable")


def _fetch_pages(
    client: Plaid, access_token: str, cursor: str | None, deadline: float | None
) -> Changes:
    upserts: list[Transaction] = []
    removed_ids: list[str] = []
    while True:
        if deadline is not None and time.monotonic() >= deadline:
            raise DeadlineExceeded
        # Omit the cursor on a first sync; the SDK would send null for None.
        kwargs = {"cursor": cursor} if cursor else {}
        page = client.transactions.sync(access_token=access_token, count=PAGE_SIZE, **kwargs)
        upserts += page.added
        upserts += page.modified
        removed_ids += [r.transaction_id for r in page.removed]
        cursor = page.next_cursor
        if not page.has_more:
            return Changes(upserts, removed_ids, cursor)


def to_row(t: Transaction) -> dict:
    pfc = t.personal_finance_category
    return {
        "transaction_id": t.transaction_id,
        "account_id": t.account_id,
        "date": t.date,
        "authorized_date": t.authorized_date,
        # Via str so a float like 12.34 doesn't become 12.339999...
        "amount": Decimal(str(t.amount)),
        "currency": t.iso_currency_code or t.unofficial_currency_code,
        "name": t.name,
        "merchant_name": t.merchant_name,
        "category": pfc.primary if pfc else None,
        "category_detail": pfc.detailed if pfc else None,
        "pending": t.pending,
        "payment_channel": t.payment_channel,
        "street": t.location.address,
        "city": t.location.city,
        "postcode": t.location.postal_code,
        "website": t.website,
        "pending_transaction_id": t.pending_transaction_id,
        "raw": t.model_dump(mode="json"),
    }


def sync_alias(
    session: Session,
    client: Plaid,
    alias: str,
    access_token: str,
    min_interval: timedelta,
    deadline: float | None = None,
) -> bool:
    """Sync one bank unless it was attempted within `min_interval`.

    Returns whether it synced. `session` must not be in a transaction.
    On any failure nothing is saved but the attempt, so the next try starts
    from the same cursor.
    """
    sync_state = PlaidSyncRepository(session)
    with session.begin():
        claimed, cursor = sync_state.claim(alias, min_interval)
    if not claimed:
        return False
    changes = fetch_changes(client, access_token, cursor, deadline)
    # Save the changes and the new cursor together, so the cursor never
    # moves past changes that weren't saved.
    transactions = TransactionRepository(session)
    with session.begin():
        transactions.upsert_many(alias, [to_row(t) for t in changes.upserts])
        transactions.delete_many(changes.removed_ids)
        sync_state.save_cursor(alias, changes.next_cursor)
    log.info(
        "Synced %s: %d added/modified, %d removed",
        alias, len(changes.upserts), len(changes.removed_ids),
    )
    return True


# How long after one attempt at a bank other runs skip it. Longer than a run can
# last (Vercel stops it at 300 seconds), so overlapping or duplicate runs don't
# sync a bank twice at once, but short enough to retry a failure by hand.
MIN_INTERVAL = timedelta(minutes=10)
# Total time a run may spend syncing, across all banks. Leaves room for a last
# slow page and the save before Vercel's 300-second limit.
BUDGET_SECONDS = 240.0


def sync_all() -> bool:
    """Sync every bank not attempted in the last MIN_INTERVAL.

    Returns False if any bank failed or time ran out. One bank failing
    doesn't stop the others. Broken configuration raises. Does nothing if
    PLAID_ACCESS_TOKENS is unset.
    """
    tokens = plaid_client.load_access_tokens(os.environ.get("PLAID_ACCESS_TOKENS", ""))
    if not tokens:
        return True
    client = plaid_client.shared_client()
    deadline = time.monotonic() + BUDGET_SECONDS
    ok = True
    with db.new_session() as session:
        for alias, token in tokens.items():
            try:
                if time.monotonic() >= deadline:
                    raise DeadlineExceeded
                sync_alias(session, client, alias, token, MIN_INTERVAL, deadline)
            except DeadlineExceeded:
                log.error("Plaid sync ran out of time at %s", alias)
                return False
            except ApiError as e:
                log.error("Plaid sync of %s failed: %s", alias, describe(e))
                ok = False
            except Exception:
                log.exception("Plaid sync of %s failed", alias)
                ok = False
    return ok


class Outcome(Enum):
    SYNCED = "synced"
    SKIPPED = "skipped"  # attempted in the last MIN_INTERVAL
    FAILED = "failed"


def sync_one(alias: str, access_token: str) -> Outcome:
    """Sync one bank unless it was attempted in the last MIN_INTERVAL.
    Failures are logged. Broken configuration raises."""
    client = plaid_client.shared_client()
    deadline = time.monotonic() + BUDGET_SECONDS
    try:
        with db.new_session() as session:
            synced = sync_alias(session, client, alias, access_token, MIN_INTERVAL, deadline)
    except DeadlineExceeded:
        log.error("Plaid sync of %s ran out of time", alias)
    except ApiError as e:
        log.error("Plaid sync of %s failed: %s", alias, describe(e))
    except Exception:
        log.exception("Plaid sync of %s failed", alias)
    else:
        return Outcome.SYNCED if synced else Outcome.SKIPPED
    return Outcome.FAILED


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    tokens = plaid_client.load_access_tokens(os.environ.get("PLAID_ACCESS_TOKENS", ""))
    if not tokens:
        log.error("PLAID_ACCESS_TOKENS is empty")
        return 1
    db.init_schema()
    # No deadline here, so allow slow pages.
    client = plaid_client.make_client(timeout=60.0)
    failed = False
    with db.new_session() as session:
        for alias, token in tokens.items():
            try:
                sync_alias(session, client, alias, token, min_interval=timedelta(0))
            except ApiError as e:
                log.error("Syncing %s failed: %s", alias, describe(e))
                failed = True
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
