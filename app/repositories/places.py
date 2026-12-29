import math
from collections.abc import Collection, Iterable
from datetime import datetime
from uuid import UUID, uuid4

from shapely import Polygon
from sqlalchemy import (
    ColumnElement, and_, cast, column, delete, exists, false, func, not_, or_, select, table, text, tuple_,
)
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.models import CreditCardReport, Place, PlaceCluster, PlacesRefresh, PolygonType
from app.utils import EARTH_RADIUS_M


COLUMNS = [c.name for c in Place.__table__.columns]
# The temporary table that save_cluster fills.
NEW_PLACES = table("new_places", *(column(name) for name in COLUMNS))
# Any number that no other advisory lock uses.
LINKS_LOCK = 32


def _inside(area) -> ColumnElement[bool]:
    """Whether a place is inside an area, given as a column or a shapely Polygon."""
    return cast(area, PolygonType).bool_op("@>")(func.point(Place.longitude, Place.latitude))


def _in_box_around(latitude: float, longitude: float, meters: float) -> ColumnElement[bool]:
    """Whether a place is in the smallest latitude/longitude box that holds a circle."""
    angle = meters / EARTH_RADIUS_M
    height = math.degrees(angle)
    # The circle is widest a little toward the pole from its center.
    width = math.degrees(math.asin(min(1, math.sin(angle) / math.cos(math.radians(latitude)))))
    return and_(
        Place.latitude.between(latitude - height, latitude + height),
        Place.longitude.between(longitude - width, longitude + width),
    )


class PlaceRepository:
    """The `places` table, `place_clusters`, the areas they're loaded for, and
    `places_refresh`, when they were last refreshed."""

    def __init__(self, session: Session):
        self.session = session

    def lock_links(self) -> None:
        """Until this transaction ends, make any other that calls this wait.

        Call it before reading places to link to, so that `clean_up` can't delete
        them before the links are saved.
        """
        self.session.execute(select(func.pg_advisory_xact_lock(LINKS_LOCK)))

    def last_refresh(self) -> datetime | None:
        """When the last refresh that fully succeeded started, if one has."""
        return self.session.scalar(select(PlacesRefresh.started_at))

    def save_refresh(self, started_at: datetime) -> None:
        stmt = insert(PlacesRefresh).values(started_at=started_at)
        self.session.execute(
            stmt.on_conflict_do_update(
                index_elements=[PlacesRefresh.only_row], set_={"started_at": started_at}
            )
        )

    def clusters(self) -> list[PlaceCluster]:
        """Every loaded cluster, detached from the session."""
        clusters = list(self.session.scalars(select(PlaceCluster).order_by(PlaceCluster.id)))
        self.session.expunge_all()
        return clusters

    def count_outside(self, area: Polygon) -> int:
        """How many of the loaded places are outside an area."""
        return self.session.scalar(select(func.count()).select_from(Place).where(not_(_inside(area))))

    def open_near(self, circles: Iterable[tuple[float, float, float]]) -> list[Place]:
        """Places that may be in any of these (latitude, longitude, meters) circles:
        those in the box around one, so check the distance too. Leaves out places
        known to be closed, for now or for good.
        """
        # Overture doesn't always give a status, and NULL would fail a plain NOT IN.
        is_open = or_(
            Place.operating_status.is_(None),
            Place.operating_status.not_in(["temporarily_closed", "permanently_closed"]),
        )
        boxes = or_(false(), *(_in_box_around(*circle) for circle in circles))
        return list(self.session.scalars(select(Place).where(is_open, boxes).order_by(Place.id)))

    def save_cluster(self, area: Polygon, release: str, places: Iterable[dict]) -> None:
        """Add a cluster, and add or update `places`, given as values by column.
        Places already stored but not given are kept."""
        self.session.execute(insert(PlaceCluster).values(id=uuid4(), area=area, release=release))
        self.session.execute(text("CREATE TEMP TABLE new_places (LIKE places) ON COMMIT DROP"))
        # COPY, because there can be hundreds of thousands. SQLAlchemy has no
        # API for it, so use psycopg's connection, in the same transaction.
        connection = self.session.connection().connection.driver_connection
        with (
            connection.cursor() as cursor,
            cursor.copy(f"COPY new_places ({', '.join(COLUMNS)}) FROM STDIN") as copy,
        ):
            for place in places:
                copy.write_row([place[name] for name in COLUMNS])
        # In ID order, so that two runs at once can't deadlock.
        stmt = insert(Place).from_select(COLUMNS, select(NEW_PLACES).order_by(NEW_PLACES.c.id))
        self.session.execute(
            stmt.on_conflict_do_update(
                index_elements=[Place.id],
                set_={name: stmt.excluded[name] for name in COLUMNS},
                # Skip unchanged rows: rewriting one leaves a dead copy taking up space.
                where=tuple_(*Place.__table__.columns).is_distinct_from(tuple_(*stmt.excluded)),
            )
        )

    def clean_up(self, retired: Collection[UUID], missing: Collection[Polygon]) -> None:
        """Delete the `retired` clusters, then the places in no cluster's area.

        `missing` are areas that should have been loaded but weren't. Places in
        those stay, as do those that a credit card report links to.
        """
        self.lock_links()
        self.session.execute(delete(PlaceCluster).where(PlaceCluster.id.in_(retired)))
        wanted = or_(
            exists().where(_inside(PlaceCluster.area)),
            exists().where(CreditCardReport.place_id == Place.id),
            *(_inside(area) for area in missing),
        )
        self.session.execute(
            delete(Place).where(not_(wanted)).execution_options(synchronize_session=False)
        )
