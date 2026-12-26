from datetime import timedelta
from typing import Annotated

from fastapi import Depends
from sqlalchemy import func, select, or_
from sqlalchemy.orm import Session

from app.db import SessionDep
from app.models import LocationHistory


class LocationRepository:
    """The `location_history` table."""

    def __init__(self, session: Session):
        self.session = session

    def add(
        self, username: str, latitude: float, longitude: float, tst: int, details: dict
    ) -> None:
        """Store one fix from `username`; `tst` is the GPS fix time in epoch seconds.

        `details` holds values for the table's other columns, by column name.
        """
        self.session.add(
            LocationHistory(
                username=username,
                latitude=latitude,
                longitude=longitude,
                recorded_at=func.to_timestamp(tst),
                **details,
            )
        )

    def recent_coordinates(self, days: int) -> list[tuple[float, float]]:
        """The (latitude, longitude) of every phone's non-automotive fixes from the last `days` days."""
        rows = self.session.execute(
            select(LocationHistory.latitude, LocationHistory.longitude)
            .where(
                LocationHistory.recorded_at >= func.now() - timedelta(days=days),
                or_(
                    LocationHistory.motion_activities.is_(None),
                    ~LocationHistory.motion_activities.contains(["automotive"]),
                ),
            )
            .order_by(LocationHistory.recorded_at)
        )
        return [(latitude, longitude) for latitude, longitude in rows]


def get_location_repository(session: SessionDep) -> LocationRepository:
    return LocationRepository(session)


LocationRepositoryDep = Annotated[LocationRepository, Depends(get_location_repository)]
