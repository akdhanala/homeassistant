"""Add place_cities, places.city_id and views of both for Claude

Revision ID: 0006
Revises: 0005
Create Date: 2026-12-24
"""

import sqlalchemy as sa
from alembic import op


revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "place_cities",
        sa.Column("id", sa.Uuid, primary_key=True),
        sa.Column("name", sa.Text, nullable=False),
        sa.Column("release", sa.Text, nullable=False),
        sa.Column(
            "refreshed_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
    )
    # Not null without a default, because nothing has filled places yet.
    op.add_column(
        "places",
        sa.Column("city_id", sa.Uuid, sa.ForeignKey("place_cities.id"), nullable=False),
    )
    # These show which cities the phones were in, but not where in them.
    op.execute("CREATE VIEW claude.place_cities AS SELECT * FROM public.place_cities")
    op.execute("CREATE VIEW claude.places AS SELECT * FROM public.places")


def downgrade() -> None:
    op.execute("DROP VIEW claude.places, claude.place_cities")
    op.drop_column("places", "city_id")
    op.drop_table("place_cities")
