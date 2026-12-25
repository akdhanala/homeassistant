from fastapi import APIRouter, Depends, HTTPException, status

from app.auth import require_cron_secret
from app.places.refresh import refresh_all


router = APIRouter(tags=["places"])


@router.post("/places-refresh", dependencies=[Depends(require_cron_secret)])
def places_refresh() -> dict[str, str]:
    """Load places for the cities the phones were in recently. Called on a
    schedule by Vercel (see vercel.json), which shows the run as failed if this
    returns an error."""
    if not refresh_all():
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Places refresh failed; see the logs",
        )
    return {"status": "ok"}
