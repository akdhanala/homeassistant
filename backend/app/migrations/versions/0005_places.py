"""Add places

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-24
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql


revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "places",
        sa.Column("id", sa.Uuid, primary_key=True),
        sa.Column("latitude", sa.Double, nullable=False),
        sa.Column("longitude", sa.Double, nullable=False),
        sa.Column("name", sa.Text),
        sa.Column("basic_category", sa.Text),
        sa.Column("category", sa.Text),
        sa.Column("category_path", postgresql.ARRAY(sa.Text)),
        sa.Column("confidence", sa.Double),
        sa.Column("operating_status", sa.Text),
        sa.Column("brand", sa.Text),
        sa.Column("brand_wikidata", sa.Text),
        sa.Column("street", sa.Text),
        sa.Column("locality", sa.Text),
        sa.Column("region", sa.Text),
        sa.Column("postcode", sa.Text),
        sa.Column("country", sa.Text),
        sa.Column("websites", postgresql.ARRAY(sa.Text)),
        sa.Column("phones", postgresql.ARRAY(sa.Text)),
    )
    op.create_index("places_latitude_longitude", "places", ["latitude", "longitude"])


def downgrade() -> None:
    op.drop_table("places")
