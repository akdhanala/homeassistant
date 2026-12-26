from collections.abc import Collection, Iterable
from uuid import UUID

from shapely import Polygon
from sqlalchemy import (
    ColumnElement, cast, column, delete, func, not_, or_, select, table, text, tuple_, update,
)
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session, aliased

from app.models import Place, PlaceCluster, PolygonType


COLUMNS = [c.name for c in Place.__table__.columns]
# The temporary table that save_cluster fills.
NEW_PLACES = table("new_places", *(column(name) for name in COLUMNS))


def _inside(area) -> ColumnElement[bool]:
    """Whether a place is inside an area, given as a column or a shapely Polygon."""
    return cast(area, PolygonType).bool_op("@>")(func.point(Place.longitude, Place.latitude))


class PlaceRepository:
    """The `places` table, and `place_clusters`, the areas they're loaded for."""

    def __init__(self, session: Session):
        self.session = session

    def clusters(self) -> list[PlaceCluster]:
        """Every loaded cluster, detached from the session."""
        clusters = list(self.session.scalars(select(PlaceCluster).order_by(PlaceCluster.id)))
        self.session.expunge_all()
        return clusters

    def count_outside(self, area: Polygon) -> int:
        """How many of the loaded places are outside an area."""
        return self.session.scalar(select(func.count()).select_from(Place).where(not_(_inside(area))))

    def save_cluster(
        self, cluster_id: UUID, area: Polygon, release: str, places: Iterable[dict]
    ) -> None:
        """Add or update a cluster and `places`, given as values for every column
        but cluster_id. Places already stored but not given are kept, even outside
        the area, until `clean_up`."""
        cluster = {"area": area, "release": release, "refreshed_at": func.now()}
        self.session.execute(
            insert(PlaceCluster)
            .values(id=cluster_id, **cluster)
            .on_conflict_do_update(index_elements=[PlaceCluster.id], set_=cluster)
        )
        self.session.execute(text("CREATE TEMP TABLE new_places (LIKE places) ON COMMIT DROP"))
        # COPY, because there can be hundreds of thousands. SQLAlchemy has no
        # API for it, so use psycopg's connection, in the same transaction.
        connection = self.session.connection().connection.driver_connection
        with (
            connection.cursor() as cursor,
            cursor.copy(f"COPY new_places ({', '.join(COLUMNS)}) FROM STDIN") as copy,
        ):
            for place in places:
                row = {**place, "cluster_id": cluster_id}
                copy.write_row([row[name] for name in COLUMNS])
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
        """Delete the `retired` clusters, and the places that are no longer in their
        own cluster's area, unless they can move to another cluster.

        `missing` are areas that should have been loaded but weren't. Places in
        those stay, except the retired clusters'.
        """
        own = aliased(PlaceCluster)
        own_area = select(own.area).where(own.id == Place.cluster_id).correlate(Place).scalar_subquery()
        is_retired = Place.cluster_id.in_(retired)
        misplaced = or_(is_retired, not_(_inside(own_area)))
        self.session.execute(
            update(Place)
            .where(misplaced, PlaceCluster.id.not_in(retired), _inside(PlaceCluster.area))
            .values(cluster_id=PlaceCluster.id)
            .execution_options(synchronize_session=False)
        )
        in_missing = or_(False, *(_inside(area) for area in missing))
        self.session.execute(
            delete(Place)
            .where(misplaced, or_(is_retired, not_(in_missing)))
            .execution_options(synchronize_session=False)
        )
        self.session.execute(delete(PlaceCluster).where(PlaceCluster.id.in_(retired)))
