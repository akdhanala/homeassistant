"""Load places by location cluster instead of by city

Empties places, since the ones there belong to cities. The next refresh fills it.

Revision ID: 0007
Revises: 0006
Create Date: 2026-12-25
"""

import sqlalchemy as sa
from alembic import op

from app.models import PolygonType


revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None


def _create_owner(table: str, *columns: sa.Column) -> None:
    """Create the table that says what places are loaded for."""
    op.create_table(
        table,
        sa.Column("id", sa.Uuid, primary_key=True),
        *columns,
        sa.Column("release", sa.Text, nullable=False),
        sa.Column(
            "refreshed_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
    )


def upgrade() -> None:
    op.execute("DROP VIEW claude.places, claude.place_cities")
    op.execute("TRUNCATE places")
    op.drop_column("places", "city_id")
    op.drop_table("place_cities")
    _create_owner("place_clusters", sa.Column("area", PolygonType, nullable=False))
    # An area can be centered on a single fix, so these leave out the area and
    # anything about a place that shows where it is.
    op.execute(
        "CREATE VIEW claude.place_clusters AS"
        " SELECT id, release, refreshed_at FROM public.place_clusters"
    )
    op.execute(
        "CREATE VIEW claude.places AS SELECT ("
        "SELECT c.id FROM public.place_clusters c"
        # Areas can overlap for a while after a refresh that partly failed.
        " WHERE c.area @> point(p.longitude, p.latitude) ORDER BY c.id LIMIT 1"
        ") AS cluster_id FROM public.places p"
    )


def downgrade() -> None:
    op.execute("DROP VIEW claude.places, claude.place_clusters")
    op.execute("TRUNCATE places")
    op.drop_table("place_clusters")
    _create_owner("place_cities", sa.Column("name", sa.Text, nullable=False))
    op.add_column(
        "places",
        sa.Column("city_id", sa.Uuid, sa.ForeignKey("place_cities.id"), nullable=False),
    )
    op.execute("CREATE VIEW claude.place_cities AS SELECT * FROM public.place_cities")
    op.execute("CREATE VIEW claude.places AS SELECT * FROM public.places")
