import os
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app import auth, db
from app.routers import health, owntracks, places, plaid, reporting, wallet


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
    openapi_url=None,  # no public schema, and so no /docs or /redoc
)
app.include_router(health.router)
app.include_router(owntracks.router)
app.include_router(places.router)
app.include_router(plaid.router)
app.include_router(reporting.router)
app.include_router(wallet.router)
