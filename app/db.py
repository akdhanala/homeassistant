import os
from collections.abc import Iterator
from datetime import timedelta
from pathlib import Path
from typing import Annotated

import psycopg
from fastapi import Depends
from psycopg.types.json import Jsonb


SCHEMA = (Path(__file__).parent / "schema.sql").read_text()


def connect(autocommit: bool = False) -> psycopg.Connection:
    return psycopg.connect(os.environ["HOMEASSISTANT_DATABASE_URL"], autocommit=autocommit)


def init_schema() -> None:
    with connect() as conn:
        conn.execute(SCHEMA)


def get_connection() -> Iterator[psycopg.Connection]:
    """FastAPI dependency: an autocommit connection for one request.

    Each statement commits on its own; wrap related writes in
    `conn.transaction()`. Closed before the response is sent (scope
    "function"), so the client never sees success for an unsaved write.
    """
    with connect(autocommit=True) as conn:
        yield conn


ConnDep = Annotated[psycopg.Connection, Depends(get_connection, scope="function")]


def claim_sync(
    conn: psycopg.Connection, alias: str, min_interval: timedelta
) -> tuple[bool, str | None]:
    """Claim the right to sync `alias` if its last attempt is at least
    `min_interval` old, recording this attempt.

    Returns (claimed, cursor); cursor is None for a first sync. The claim is a
    single statement, so concurrent requests race safely without a lock: only
    one gets the row back. Use an autocommit connection so the claim is
    visible to other requests before the (slow) Plaid calls start.
    """
    row = conn.execute(
        "INSERT INTO plaid_sync (alias, last_attempt_at) VALUES (%s, now())"
        " ON CONFLICT (alias) DO UPDATE SET last_attempt_at = now()"
        " WHERE plaid_sync.last_attempt_at <= now() - %s"
        " RETURNING cursor",
        (alias, min_interval),
    ).fetchone()
    return (False, None) if row is None else (True, row[0])


def apply_sync(
    conn: psycopg.Connection,
    alias: str,
    upserts: list[dict],
    removed_ids: list[str],
    next_cursor: str,
) -> None:
    """Store one completed /transactions/sync run and its new cursor together,
    so the cursor never moves past changes that weren't saved."""
    with conn.transaction():
        with conn.cursor() as cur:
            if upserts:
                cur.executemany(
                    "INSERT INTO transactions (transaction_id, alias, account_id, date,"
                    " authorized_date, amount, currency, name, merchant_name, category,"
                    " category_detail, pending, raw)"
                    " VALUES (%(transaction_id)s, %(alias)s, %(account_id)s, %(date)s,"
                    " %(authorized_date)s, %(amount)s, %(currency)s, %(name)s,"
                    " %(merchant_name)s, %(category)s, %(category_detail)s, %(pending)s, %(raw)s)"
                    " ON CONFLICT (transaction_id) DO UPDATE SET"
                    " alias = EXCLUDED.alias, account_id = EXCLUDED.account_id,"
                    " date = EXCLUDED.date, authorized_date = EXCLUDED.authorized_date,"
                    " amount = EXCLUDED.amount, currency = EXCLUDED.currency,"
                    " name = EXCLUDED.name, merchant_name = EXCLUDED.merchant_name,"
                    " category = EXCLUDED.category, category_detail = EXCLUDED.category_detail,"
                    " pending = EXCLUDED.pending, raw = EXCLUDED.raw, updated_at = now()",
                    [{**row, "alias": alias, "raw": Jsonb(row["raw"])} for row in upserts],
                )
            if removed_ids:
                cur.execute(
                    "DELETE FROM transactions WHERE transaction_id = ANY(%s)", (removed_ids,)
                )
            cur.execute(
                "UPDATE plaid_sync SET cursor = %s, last_synced_at = now() WHERE alias = %s",
                (next_cursor, alias),
            )
