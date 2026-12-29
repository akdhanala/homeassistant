from typing import Annotated

from fastapi import Depends
from sqlalchemy.orm import Session

from app.db import SessionDep
from app.models import WalletTransaction


class WalletTransactionRepository:
    """The `wallet_transactions` table."""

    def __init__(self, session: Session):
        self.session = session

    def add(self, username: str, raw: dict) -> None:
        """Store one tap from `username`; `raw` must be something jsonb can hold."""
        self.session.add(WalletTransaction(username=username, raw=raw))


def get_wallet_transaction_repository(session: SessionDep) -> WalletTransactionRepository:
    return WalletTransactionRepository(session)


WalletTransactionRepositoryDep = Annotated[
    WalletTransactionRepository, Depends(get_wallet_transaction_repository)
]
