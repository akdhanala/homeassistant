from typing import Annotated

from fastapi import APIRouter, Body
from fastapi.exceptions import RequestValidationError
from pydantic import BaseModel, ValidationError

from app.auth import PhoneDep
from app.db import SessionDep
from app.plaid import sync as plaid_sync
from app.repositories.locations import LocationRepositoryDep


router = APIRouter(prefix="/owntracks", tags=["owntracks"])


class Location(BaseModel):
    """The fields we keep from an OwnTracks `_type: "location"` message."""

    lat: float
    lon: float
    tst: int


@router.post("/update")
def owntracks_update(
    username: PhoneDep,
    session: SessionDep,
    locations: LocationRepositoryDep,
    payload: Annotated[dict | None, Body()] = None,
) -> list:
    # OwnTracks posts empty bodies (friend deleted) and other message types;
    # ignore those. It expects a JSON array back; non-2xx makes it retry.
    if not payload or payload.get("_type") != "location":
        return []
    try:
        location = Location.model_validate(payload)
    except ValidationError as e:
        raise RequestValidationError(e.errors()) from e
    with session.begin():
        locations.add(username, location.lat, location.lon, location.tst)
    # Phones post regularly, so use them to keep bank transactions fresh
    # (Vercel has no background workers on Hobby). The location is already
    # committed and maybe_sync never raises, so this can't fail the update.
    plaid_sync.maybe_sync()
    return []
