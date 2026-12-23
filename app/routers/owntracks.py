from typing import Annotated, Any

from fastapi import APIRouter, Body
from fastapi.exceptions import RequestValidationError
from pydantic import (
    AwareDatetime,
    BaseModel,
    Field,
    ValidationError,
    ValidatorFunctionWrapHandler,
    WrapValidator,
)

from app.auth import PhoneDep
from app.db import SessionDep
from app.plaid import sync as plaid_sync
from app.repositories.locations import LocationRepositoryDep


router = APIRouter(prefix="/owntracks", tags=["owntracks"])


def _none_if_invalid(value: Any, handler: ValidatorFunctionWrapHandler) -> Any:
    try:
        return handler(value)
    except ValidationError:
        return None


# Optional fields become None if they're invalid or Postgres couldn't store
# them. Rejecting the message would lose the location: on a 4xx, the iOS app
# deletes it instead of retrying.
_Int = Annotated[int, Field(ge=-(2**31), lt=2**31)]
_Text = Annotated[str, Field(pattern=r"^[^\x00]*$")]
OptionalInt = Annotated[_Int | None, WrapValidator(_none_if_invalid)]
OptionalFloat = Annotated[float | None, WrapValidator(_none_if_invalid)]
OptionalText = Annotated[_Text | None, WrapValidator(_none_if_invalid)]
OptionalTexts = Annotated[list[_Text] | None, WrapValidator(_none_if_invalid)]
OptionalTime = Annotated[AwareDatetime | None, WrapValidator(_none_if_invalid)]


class Location(BaseModel):
    """The fields we keep from the iOS app's `_type: "location"` message.

    See https://owntracks.org/booklet/tech/json/. Optional fields are named
    after their `location_history` column.
    """

    lat: float
    lon: float
    tst: int

    created_at: OptionalTime = None
    accuracy: OptionalInt = Field(None, validation_alias="acc")
    altitude: OptionalInt = Field(None, validation_alias="alt")
    vertical_accuracy: OptionalInt = Field(None, validation_alias="vac")
    velocity: OptionalInt = Field(None, validation_alias="vel")
    course: OptionalInt = Field(None, validation_alias="cog")
    pressure: OptionalFloat = Field(None, validation_alias="p")
    battery: OptionalInt = Field(None, validation_alias="batt")
    battery_status: OptionalInt = Field(None, validation_alias="bs")
    monitoring_mode: OptionalInt = Field(None, validation_alias="m")
    trigger: OptionalText = Field(None, validation_alias="t")
    connection: OptionalText = Field(None, validation_alias="conn")
    # The docs say SSID and BSSID, but the app sends lowercase.
    ssid: OptionalText = None
    bssid: OptionalText = None
    regions: OptionalTexts = Field(None, validation_alias="inregions")
    region_ids: OptionalTexts = Field(None, validation_alias="inrids")
    motion_activities: OptionalTexts = Field(None, validation_alias="motionactivities")
    poi: OptionalText = None
    tag: OptionalText = None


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
    details = location.model_dump(exclude={"lat", "lon", "tst"})
    with session.begin():
        locations.add(username, location.lat, location.lon, location.tst, details)
    # Phones post regularly, so use them to keep bank transactions fresh
    # (Vercel has no background workers on Hobby). The location is already
    # committed and maybe_sync never raises, so this can't fail the update.
    plaid_sync.maybe_sync()
    return []
