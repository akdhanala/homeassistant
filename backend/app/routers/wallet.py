import math
import re
from typing import Annotated, Any

from fastapi import APIRouter, Body

from app.auth import PhoneDep
from app.db import SessionDep
from app.repositories.wallet_transactions import WalletTransactionRepositoryDep


router = APIRouter(prefix="/wallet", tags=["wallet"])

# Null characters, and halves of surrogate pairs.
_UNSTORABLE = re.compile("[\0\ud800-\udfff]")


def _storable(value: Any) -> Any:
    """`value` with what Postgres's jsonb rejects, but Python's JSON parser
    accepts, replaced: unstorable characters by U+FFFD, and NaN and infinities by
    the text "nan", "inf" or "-inf"."""
    match value:
        case str():
            return _UNSTORABLE.sub("\ufffd", value)
        case float() if not math.isfinite(value):
            return str(value)
        case dict():
            return {_storable(k): _storable(v) for k, v in value.items()}
        case list():
            return [_storable(v) for v in value]
    return value


@router.post("/transactions")
def add_transaction(
    username: PhoneDep,
    session: SessionDep,
    transactions: WalletTransactionRepositoryDep,
    payload: Annotated[dict, Body()],
) -> dict[str, str]:
    """Store one Apple Wallet tap, sent by an iOS shortcut (see the README).

    Its fields aren't checked: we don't know yet what iOS sends, and the shortcut
    isn't known to retry, so a rejected tap could be lost.
    """
    with session.begin():
        transactions.add(username, _storable(payload))
    return {"status": "ok"}
