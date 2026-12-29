"""Store what the credit card reports need

Reports made before this lose their locations: they didn't say which one matched.

Revision ID: 0008
Revises: 0007
Create Date: 2026-12-27
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql


revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None


# Columns for the Plaid fields that the app reads, and where they are in raw.
TRANSACTION_COLUMNS = {
    "street": "raw->'location'->>'address'",
    "city": "raw->'location'->>'city'",
    "postcode": "raw->'location'->>'postal_code'",
    "website": "raw->>'website'",
    "pending_transaction_id": "raw->>'pending_transaction_id'",
}


def upgrade() -> None:
    for name in TRANSACTION_COLUMNS:
        op.add_column("transactions", sa.Column(name, sa.Text))
    # Not updated_at, which says when each transaction was last synced.
    values = ", ".join(f"{name} = {source}" for name, source in TRANSACTION_COLUMNS.items())
    op.execute(f"UPDATE transactions SET {values}")
    op.add_column(
        "credit_card_reports",
        sa.Column("location_id", sa.BigInteger, sa.ForeignKey("location_history.id")),
    )
    op.add_column(
        "credit_card_reports", sa.Column("place_id", sa.Uuid, sa.ForeignKey("places.id"))
    )
    op.create_index("credit_card_reports_place_id", "credit_card_reports", ["place_id"])
    op.drop_column("credit_card_reports", "location_ids")
    op.create_table(
        "places_refresh",
        sa.Column("only_row", sa.Boolean, primary_key=True, server_default=sa.true()),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("only_row", name="places_refresh_only_row"),
    )


def downgrade() -> None:
    op.drop_table("places_refresh")
    op.add_column(
        "credit_card_reports",
        sa.Column(
            "location_ids", postgresql.ARRAY(sa.BigInteger), server_default="{}", nullable=False
        ),
    )
    op.execute(
        "UPDATE credit_card_reports SET location_ids = ARRAY[location_id]"
        " WHERE location_id IS NOT NULL"
    )
    op.alter_column("credit_card_reports", "location_ids", server_default=None)
    # These take their foreign keys and index with them.
    op.drop_column("credit_card_reports", "place_id")
    op.drop_column("credit_card_reports", "location_id")
    for name in TRANSACTION_COLUMNS:
        op.drop_column("transactions", name)
