import os
from contextlib import asynccontextmanager
from typing import Annotated

from fastapi import Body, Depends, FastAPI
from fastapi.exceptions import RequestValidationError
from pydantic import BaseModel, ValidationError

from app import auth
from app import db
from app.plaid import sync as plaid_sync


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Parse credentials first so a bad config fails before touching the DB.
    app.state.users = auth.load_users(os.environ.get("OWNTRACKS_USERS", ""))
    db.init_schema()
    yield


app = FastAPI(
    title="homeassistant",
    description="homeassistant",
    version="1.0.0",
    lifespan=lifespan,
)


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/hello_world")
def hello_world():
    return "hello world"


class Location(BaseModel):
    """The fields we keep from an OwnTracks `_type: "location"` message."""

    lat: float
    lon: float
    tst: int


@app.post("/owntracks/update")
def owntracks_update(
    username: Annotated[str, Depends(auth.require_phone)],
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
    db.insert_location(username, location.lat, location.lon, location.tst)
    # Phones post regularly, so use them to keep bank transactions fresh
    # (Vercel has no background workers on Hobby). The location is already
    # stored and maybe_sync never raises, so this can't fail the update.
    plaid_sync.maybe_sync()
    return []
