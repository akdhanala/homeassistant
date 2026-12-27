from typing import Annotated

from fastapi import Depends
from sqlalchemy import exists, or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.db import SessionDep
from app.models import BankTransaction, CreditCardReport


class CreditCardReportRepository:
    """The `credit_card_reports` table: at most one report per charge."""

    def __init__(self, session: Session):
        self.session = session

    def unreported_transactions(self) -> list[BankTransaction]:
        """Transactions that have no report yet, oldest first, except online ones.

        Plaid gives a charge a new transaction ID when it posts, so a posted one
        also counts as reported if it was while pending.
        """
        reported = exists().where(
            or_(
                CreditCardReport.transaction_id == BankTransaction.transaction_id,
                CreditCardReport.transaction_id
                == BankTransaction.raw["pending_transaction_id"].astext,
            )
        )
        return list(
            self.session.scalars(
                select(BankTransaction)
                .where(BankTransaction.payment_channel.is_distinct_from("online"), ~reported)
                .order_by(BankTransaction.date, BankTransaction.transaction_id)
            )
        )

    def add_many(self, rows: list[dict]) -> None:
        """Insert reports, given as values by column name. Every row must have
        the same columns. Transactions that already have a report keep it."""
        if rows:
            self.session.execute(insert(CreditCardReport).on_conflict_do_nothing(), rows)


def get_credit_card_report_repository(session: SessionDep) -> CreditCardReportRepository:
    return CreditCardReportRepository(session)


CreditCardReportRepositoryDep = Annotated[
    CreditCardReportRepository, Depends(get_credit_card_report_repository)
]
