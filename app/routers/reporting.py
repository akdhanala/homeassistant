from fastapi import APIRouter, Depends

from app.auth import require_cron_secret


router = APIRouter(prefix="/reporting", tags=["reporting"])


@router.post("/creditcard", dependencies=[Depends(require_cron_secret)])
def credit_card() -> dict[str, str]:
    """Report on pending credit card charges. Called on a schedule by Vercel
    (see vercel.json). Does nothing yet."""
    return {"status": "ok"}
