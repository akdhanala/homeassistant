from datetime import timedelta

import psycopg


class PlaidSyncRepository:
    """The `plaid_sync` table: one row of sync state per linked bank."""

    def __init__(self, conn: psycopg.Connection):
        self.conn = conn

    def claim(self, alias: str, min_interval: timedelta) -> tuple[bool, str | None]:
        """Claim the right to sync `alias` if its last attempt is at least
        `min_interval` old, recording this attempt.

        Returns (claimed, cursor); cursor is None for a first sync. The claim is a
        single statement, so concurrent requests race safely without a lock: only
        one gets the row back. Use an autocommit connection so the claim is
        visible to other requests before the (slow) Plaid calls start.
        """
        row = self.conn.execute(
            "INSERT INTO plaid_sync (alias, last_attempt_at) VALUES (%s, now())"
            " ON CONFLICT (alias) DO UPDATE SET last_attempt_at = now()"
            " WHERE plaid_sync.last_attempt_at <= now() - %s"
            " RETURNING cursor",
            (alias, min_interval),
        ).fetchone()
        return (False, None) if row is None else (True, row[0])

    def save_cursor(self, alias: str, cursor: str) -> None:
        """Record where the next sync of `alias` resumes, and that it synced now."""
        self.conn.execute(
            "UPDATE plaid_sync SET cursor = %s, last_synced_at = now() WHERE alias = %s",
            (cursor, alias),
        )
