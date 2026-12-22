import functools
import os
from collections.abc import Iterator
from pathlib import Path
from typing import Annotated

import psycopg
from alembic import command
from alembic.config import Config
from fastapi import Depends
from sqlalchemy import Engine, NullPool, create_engine, make_url
from sqlalchemy.orm import Session


MIGRATIONS = Path(__file__).parent / "migrations"


def make_engine(url: str) -> Engine:
    """An engine for a Postgres URL, whichever driver (if any) the URL names."""
    return create_engine(
        make_url(url).set(drivername="postgresql+psycopg"),
        # Connect per use: a suspended serverless instance would otherwise
        # keep pooled connections that the server has since dropped.
        poolclass=NullPool,
        # Keep locations and bank transactions out of logged errors.
        hide_parameters=True,
    )


@functools.cache
def get_engine() -> Engine:
    return make_engine(os.environ["HOMEASSISTANT_DATABASE_URL"])


def new_session() -> Session:
    """A session that connects on first use. Wrap work in `session.begin()`,
    which commits at the end of the block; repositories never commit."""
    return Session(get_engine())


def get_session() -> Iterator[Session]:
    """FastAPI dependency: a session for one request, closed before the
    response is sent (scope "function")."""
    with new_session() as session:
        yield session


SessionDep = Annotated[Session, Depends(get_session, scope="function")]


def connect(autocommit: bool = False) -> psycopg.Connection:
    return psycopg.connect(os.environ["HOMEASSISTANT_DATABASE_URL"], autocommit=autocommit)


def alembic_config(engine: Engine | None = None) -> Config:
    """Alembic settings for `engine`, by default the app's."""
    # Not read from pyproject.toml, which may not be deployed with the app.
    config = Config(attributes={"engine": engine or get_engine()})
    config.set_main_option("script_location", str(MIGRATIONS).replace("%", "%%"))
    return config


def init_schema() -> None:
    """Run any migrations the database hasn't had yet."""
    command.upgrade(alembic_config(), "head")


def get_connection() -> Iterator[psycopg.Connection]:
    """FastAPI dependency: an autocommit connection for one request.

    Each statement commits on its own; wrap related writes in
    `conn.transaction()`. Closed before the response is sent (scope
    "function"), so the client never sees success for an unsaved write.
    """
    with connect(autocommit=True) as conn:
        yield conn


ConnDep = Annotated[psycopg.Connection, Depends(get_connection, scope="function")]
