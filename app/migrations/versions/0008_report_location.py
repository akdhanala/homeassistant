"""Store what the credit card reports need

Revision ID: 0008
Revises: 0007
Create Date: 2026-12-27
"""

import sqlalchemy as sa
from alembic import op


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


def downgrade() -> None:
    for name in TRANSACTION_COLUMNS:
        op.drop_column("transactions", name)
