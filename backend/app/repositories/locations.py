from datetime import datetime, timedelta
from typing import Annotated

from fastapi import Depends
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.db import SessionDep
from app.models import LocationHistory


NOT_AUTOMOTIVE = or_(
    LocationHistory.motion_activities.is_(None),
    ~LocationHistory.motion_activities.contains(["automotive"]),
)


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
                NOT_AUTOMOTIVE,
            )
            .order_by(LocationHistory.recorded_at)
        )
        return [(latitude, longitude) for latitude, longitude in rows]

    def between(self, start: datetime, end: datetime) -> list[LocationHistory]:
        """Every phone's non-automotive fixes from `start` until just before `end`,
        oldest first."""
        return list(
            self.session.scalars(
                select(LocationHistory)
                .where(
                    LocationHistory.recorded_at >= start,
                    LocationHistory.recorded_at < end,
                    NOT_AUTOMOTIVE,
                )
                .order_by(LocationHistory.recorded_at, LocationHistory.id)
            )
        )


def get_location_repository(session: SessionDep) -> LocationRepository:
    return LocationRepository(session)


LocationRepositoryDep = Annotated[LocationRepository, Depends(get_location_repository)]
