from fastapi import APIRouter, Depends

from app.auth import require_cron_secret
from app.reporting.credit_card import report_all


router = APIRouter(prefix="/reporting", tags=["reporting"])


@router.post("/creditcard", dependencies=[Depends(require_cron_secret)])
def credit_card() -> dict[str, str]:
    """Report on credit card charges that have no report yet. Called on a
    schedule by Vercel (see vercel.json), which shows the run as failed if this
    raises an error."""
    report_all()
    return {"status": "ok"}
