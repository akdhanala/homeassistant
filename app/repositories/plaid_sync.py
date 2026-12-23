from datetime import timedelta

from sqlalchemy import func, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.models import PlaidSync


class PlaidSyncRepository:
    """The `plaid_sync` table: one row of sync state per linked bank."""

    def __init__(self, session: Session):
        self.session = session

    def claim(self, alias: str, min_interval: timedelta) -> tuple[bool, str | None]:
        """Claim the right to sync `alias` if its last attempt is at least
        `min_interval` old, recording this attempt.

        Returns (claimed, cursor); cursor is None for a first sync. The claim is a
        single statement, so concurrent requests race safely: only one gets the
        row back. Commit it before the (slow) Plaid calls start, so that other
        requests see it instead of waiting on the row.
        """
        row = self.session.execute(
            insert(PlaidSync)
            .values(alias=alias, last_attempt_at=func.now())
            .on_conflict_do_update(
                index_elements=[PlaidSync.alias],
                set_={"last_attempt_at": func.now()},
                where=PlaidSync.last_attempt_at <= func.now() - min_interval,
            )
            .returning(PlaidSync.cursor)
        ).one_or_none()
        return (False, None) if row is None else (True, row[0])

    def save_cursor(self, alias: str, cursor: str) -> None:
        """Record where the next sync of `alias` resumes, and that it synced now."""
        self.session.execute(
            update(PlaidSync)
            .where(PlaidSync.alias == alias)
            .values(cursor=cursor, last_synced_at=func.now())
        )
