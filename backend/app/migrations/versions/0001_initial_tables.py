"""Initial tables

Creates only what's missing, because databases from before Alembic already
have these tables. Later migrations shouldn't do this.

Revision ID: 0001
Revises:
Create Date: 2026-12-22
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql


revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "location_history",
        sa.Column("id", sa.BigInteger, primary_key=True),
        sa.Column("username", sa.Text, nullable=False),
        sa.Column("latitude", sa.Double, nullable=False),
        sa.Column("longitude", sa.Double, nullable=False),
        sa.Column("recorded_at", sa.DateTime(timezone=True), nullable=False),
        if_not_exists=True,
    )
    op.create_table(
        "plaid_sync",
        sa.Column("alias", sa.Text, primary_key=True),
        sa.Column("cursor", sa.Text),
        sa.Column("last_attempt_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("last_synced_at", sa.DateTime(timezone=True)),
        if_not_exists=True,
    )
    op.create_table(
        "transactions",
        sa.Column("transaction_id", sa.Text, primary_key=True),
        sa.Column("alias", sa.Text, nullable=False),
        sa.Column("account_id", sa.Text, nullable=False),
        sa.Column("date", sa.Date, nullable=False),
        sa.Column("authorized_date", sa.Date),
        sa.Column("amount", sa.Numeric(14, 2), nullable=False),
        sa.Column("currency", sa.Text),
        sa.Column("name", sa.Text, nullable=False),
        sa.Column("merchant_name", sa.Text),
        sa.Column("category", sa.Text),
        sa.Column("category_detail", sa.Text),
        sa.Column("pending", sa.Boolean, nullable=False),
        sa.Column("raw", postgresql.JSONB, nullable=False),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()
        ),
        if_not_exists=True,
    )
    op.create_index("transactions_date", "transactions", ["date"], if_not_exists=True)


def downgrade() -> None:
    op.drop_table("transactions")
    op.drop_table("plaid_sync")
    op.drop_table("location_history")
