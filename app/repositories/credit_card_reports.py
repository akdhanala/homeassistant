from typing import Annotated

from fastapi import Depends
from sqlalchemy import exists, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.db import SessionDep
from app.models import BankTransaction, CreditCardReport


class CreditCardReportRepository:
    """The `credit_card_reports` table: at most one report per pending charge."""

    def __init__(self, session: Session):
        self.session = session

    def unreported_transactions(self) -> list[BankTransaction]:
        """Pending transactions that have no report yet, oldest first.

        Posted ones are left out: Plaid gives a charge a new transaction ID
        when it posts, so it would be reported twice.
        """
        reported = exists().where(CreditCardReport.transaction_id == BankTransaction.transaction_id)
        return list(
            self.session.scalars(
                select(BankTransaction)
                .where(BankTransaction.pending, ~reported)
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
