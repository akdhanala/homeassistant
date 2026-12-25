from collections.abc import Collection, Iterable
from uuid import UUID

from sqlalchemy import delete, func, select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.models import Place, PlaceCity


COLUMNS = [c.name for c in Place.__table__.columns]


def _columns(prefix: str = "") -> str:
    return ", ".join(prefix + name for name in COLUMNS)


# Skips unchanged rows, because rewriting one leaves a dead copy taking up space.
# In ID order, so that two runs at once can't deadlock.
UPSERT = f"""
INSERT INTO places ({_columns()})
SELECT {_columns()} FROM new_places ORDER BY id
ON CONFLICT (id) DO UPDATE SET ({_columns()}) = ROW({_columns("excluded.")})
WHERE ({_columns("places.")}) IS DISTINCT FROM ({_columns("excluded.")})
"""


class PlaceRepository:
    """The `places` table, and `place_cities`, the cities they're loaded for."""

    def __init__(self, session: Session):
        self.session = session

    def releases(self) -> dict[UUID, str]:
        """The Overture release each loaded city's places are from, by city ID."""
        rows = self.session.execute(select(PlaceCity.id, PlaceCity.release))
        return {city_id: release for city_id, release in rows}

    def count_outside(self, city_id: UUID) -> int:
        """How many places are loaded for other cities."""
        return self.session.scalar(
            select(func.count()).select_from(Place).where(Place.city_id != city_id)
        )

    def save_city(self, city_id: UUID, name: str, release: str, places: Iterable[dict]) -> None:
        """Add or update a city and `places`, given as values for every column
        but city_id. Places already stored but not given are kept."""
        city = {"name": name, "release": release, "refreshed_at": func.now()}
        self.session.execute(
            insert(PlaceCity)
            .values(id=city_id, **city)
            .on_conflict_do_update(index_elements=[PlaceCity.id], set_=city)
        )
        self.session.execute(text("CREATE TEMP TABLE new_places (LIKE places) ON COMMIT DROP"))
        # COPY, because there can be hundreds of thousands. SQLAlchemy has no
        # API for it, so use psycopg's connection, in the same transaction.
        connection = self.session.connection().connection.driver_connection
        with (
            connection.cursor() as cursor,
            cursor.copy(f"COPY new_places ({_columns()}) FROM STDIN") as copy,
        ):
            for place in places:
                row = {**place, "city_id": city_id}
                copy.write_row([row[name] for name in COLUMNS])
        self.session.execute(text(UPSERT))

    def delete_cities_except(self, city_ids: Collection[UUID]) -> int:
        """Delete all other cities and their places. Returns how many cities."""
        self.session.execute(delete(Place).where(Place.city_id.not_in(city_ids)))
        return self.session.execute(
            delete(PlaceCity).where(PlaceCity.id.not_in(city_ids))
        ).rowcount
