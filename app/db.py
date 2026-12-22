import os
from collections.abc import Iterator
from pathlib import Path
from typing import Annotated

import psycopg
from fastapi import Depends


SCHEMA = (Path(__file__).parent / "schema.sql").read_text()


def connect(autocommit: bool = False) -> psycopg.Connection:
    return psycopg.connect(os.environ["HOMEASSISTANT_DATABASE_URL"], autocommit=autocommit)


def init_schema() -> None:
    with connect() as conn:
        conn.execute(SCHEMA)


def get_connection() -> Iterator[psycopg.Connection]:
    """FastAPI dependency: an autocommit connection for one request.

    Each statement commits on its own; wrap related writes in
    `conn.transaction()`. Closed before the response is sent (scope
    "function"), so the client never sees success for an unsaved write.
    """
    with connect(autocommit=True) as conn:
        yield conn


ConnDep = Annotated[psycopg.Connection, Depends(get_connection, scope="function")]

