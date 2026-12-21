from contextlib import asynccontextmanager
from typing import Annotated

from fastapi import Body, FastAPI
from fastapi.exceptions import RequestValidationError
from pydantic import BaseModel, ValidationError

import db


@asynccontextmanager
async def lifespan(app: FastAPI):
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
def owntracks_update(payload: Annotated[dict | None, Body()] = None) -> list:
    # OwnTracks posts empty bodies (friend deleted) and other message types;
    # ignore those. It expects a JSON array back; non-2xx makes it retry.
    if not payload or payload.get("_type") != "location":
        return []
    try:
        location = Location.model_validate(payload)
    except ValidationError as e:
        raise RequestValidationError(e.errors()) from e
    db.insert_location(location.lat, location.lon, location.tst)
    return []
