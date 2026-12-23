from sqlalchemy import delete, func
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.models import BankTransaction


class TransactionRepository:
    """The `transactions` table: bank transactions from Plaid."""

    def __init__(self, session: Session):
        self.session = session

    def upsert_many(self, alias: str, rows: list[dict]) -> None:
        """Insert or update rows shaped like `app.plaid.sync.to_row`."""
        if not rows:
            return
        stmt = insert(BankTransaction)
        updates = {
            c.name: stmt.excluded[c.name]
            for c in BankTransaction.__table__.columns
            if c.name not in ("transaction_id", "updated_at")
        }
        # Pass the rows separately, not in values(), to run the statement once
        # per row: a single multi-row upsert fails if a transaction is in it
        # twice, as when Plaid adds and then modifies one in the same sync.
        self.session.execute(
            stmt.on_conflict_do_update(
                index_elements=[BankTransaction.transaction_id],
                set_={**updates, "updated_at": func.now()},
            ),
            [{**row, "alias": alias} for row in rows],
        )

    def delete_many(self, transaction_ids: list[str]) -> None:
        if transaction_ids:
            self.session.execute(
                delete(BankTransaction).where(BankTransaction.transaction_id.in_(transaction_ids))
            )
