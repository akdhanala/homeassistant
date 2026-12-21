import os
from pathlib import Path

import psycopg


SCHEMA = (Path(__file__).parent / "schema.sql").read_text()


def connect() -> psycopg.Connection:
    return psycopg.connect(os.environ["DATABASE_URL"])


def init_schema() -> None:
    with connect() as conn:
        conn.execute(SCHEMA)


def insert_location(latitude: float, longitude: float, tst: int) -> None:
    """Store one fix; `tst` is the OwnTracks GPS fix time in epoch seconds."""
    with connect() as conn:
        conn.execute(
            "INSERT INTO location_history (latitude, longitude, recorded_at)"
            " VALUES (%s, %s, to_timestamp(%s))",
            (latitude, longitude, tst),
        )
