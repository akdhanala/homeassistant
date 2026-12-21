import os
from pathlib import Path

import psycopg


SCHEMA = (Path(__file__).parent / "schema.sql").read_text()


def connect() -> psycopg.Connection:
    return psycopg.connect(os.environ["HOMEASSISTANT_DATABASE_URL"])


def init_schema() -> None:
    with connect() as conn:
        conn.execute(SCHEMA)


def insert_location(username: str, latitude: float, longitude: float, tst: int) -> None:
    """Store one fix from `username`; `tst` is the GPS fix time in epoch seconds."""
    with connect() as conn:
        conn.execute(
            "INSERT INTO location_history (username, latitude, longitude, recorded_at)"
            " VALUES (%s, %s, %s, to_timestamp(%s))",
            (username, latitude, longitude, tst),
        )
