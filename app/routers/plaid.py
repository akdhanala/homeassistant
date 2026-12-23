from fastapi import APIRouter, Depends, HTTPException, status

from app.auth import require_cron_secret
from app.plaid import sync as plaid_sync


router = APIRouter(prefix="/plaid", tags=["plaid"])


@router.post("/sync", dependencies=[Depends(require_cron_secret)])
def sync() -> dict[str, str]:
    """Sync every bank. Called on a schedule by Vercel (see vercel.json),
    which shows the run as failed if this returns an error."""
    if not plaid_sync.sync_all():
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Plaid sync failed; see the logs",
        )
    return {"status": "ok"}
