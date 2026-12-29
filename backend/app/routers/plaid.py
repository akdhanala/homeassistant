import json
import logging
import os
from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException, Request, status
from plaid.core.api_error import ApiError

from app.auth import require_cron_secret
from app.plaid import client as plaid_client
from app.plaid import sync as plaid_sync
from app.plaid import webhooks
from app.plaid.errors import describe


log = logging.getLogger(__name__)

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


async def _raw_body(request: Request) -> bytes:
    return await request.body()


def verified_webhook(
    body: Annotated[bytes, Depends(_raw_body)],
    plaid_verification: Annotated[str, Header()] = "",
) -> dict:
    """FastAPI dependency: the webhook's payload, or 401 if Plaid didn't sign
    it. Plaid retries a 500 but not a 401."""
    if not plaid_verification:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Missing signature")
    try:
        webhooks.verify(plaid_client.shared_client(), plaid_verification, body)
    except webhooks.InvalidSignature as e:
        log.warning("Rejected a Plaid webhook: %s", e)
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid signature") from e
    except ApiError as e:
        log.error("Couldn't fetch Plaid's signing key: %s", describe(e))
        raise HTTPException(
            status.HTTP_500_INTERNAL_SERVER_ERROR, "Couldn't check the signature"
        ) from e
    return json.loads(body)


@router.post("/webhook/{alias}")
def webhook(alias: str, payload: Annotated[dict, Depends(verified_webhook)]) -> dict[str, str]:
    """Sync one bank when Plaid says its transactions changed.

    Plaid retries anything but a 2xx for up to 24 hours, except 4xx responses
    other than 408, 425 and 429.
    """
    tokens = plaid_client.load_access_tokens(os.environ.get("PLAID_ACCESS_TOKENS", ""))
    if alias not in tokens:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Unknown bank")
    kind = (payload.get("webhook_type"), payload.get("webhook_code"))
    if kind != ("TRANSACTIONS", "SYNC_UPDATES_AVAILABLE"):
        log.info("Ignored Plaid webhook %s/%s for %s", *kind, alias)
        return {"status": "ignored"}
    outcome = plaid_sync.sync_one(alias, tokens[alias])
    if outcome is plaid_sync.Outcome.SKIPPED:
        # The last attempt may have missed this change, so have Plaid try again.
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS,
            "Synced too recently",
            headers={"Retry-After": str(int(plaid_sync.MIN_INTERVAL.total_seconds()))},
        )
    if outcome is plaid_sync.Outcome.FAILED:
        raise HTTPException(
            status.HTTP_500_INTERNAL_SERVER_ERROR, "Plaid sync failed; see the logs"
        )
    return {"status": "ok"}
