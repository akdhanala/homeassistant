from typing import Annotated

import psycopg
from fastapi import Depends

from app.db import ConnDep


class LocationRepository:
    """The `location_history` table."""

    def __init__(self, conn: psycopg.Connection):
        self.conn = conn

    def add(self, username: str, latitude: float, longitude: float, tst: int) -> None:
        """Store one fix from `username`; `tst` is the GPS fix time in epoch seconds."""
        self.conn.execute(
            "INSERT INTO location_history (username, latitude, longitude, recorded_at)"
            " VALUES (%s, %s, %s, to_timestamp(%s))",
            (username, latitude, longitude, tst),
        )


def get_location_repository(conn: ConnDep) -> LocationRepository:
    return LocationRepository(conn)


LocationRepositoryDep = Annotated[LocationRepository, Depends(get_location_repository)]
