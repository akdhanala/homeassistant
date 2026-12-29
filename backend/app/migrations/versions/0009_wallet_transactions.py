"""Add wallet_transactions and a view of it for Claude

Revision ID: 0009
Revises: 0008
Create Date: 2026-12-29
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql


revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None


# raw holds what was bought and where the phone was, so this shows only the names
# of its fields. As in claude.transactions, raw_fields goes one level into objects.
VIEW = """
CREATE VIEW claude.wallet_transactions AS
SELECT
    id, username, received_at,
    ARRAY(
        SELECT field.key
        FROM jsonb_each(raw) AS field
        WHERE jsonb_typeof(field.value) NOT IN ('null', 'object')
            AND field.value NOT IN ('[]', '""')
        UNION ALL
        SELECT field.key || '.' || nested.key
        FROM jsonb_each(raw) AS field
        CROSS JOIN jsonb_each(
            CASE jsonb_typeof(field.value) WHEN 'object' THEN field.value ELSE '{}' END
        ) AS nested
        WHERE nested.value NOT IN ('null', '[]', '{}', '""')
        ORDER BY 1
    ) AS raw_fields
FROM public.wallet_transactions
"""


def upgrade() -> None:
    op.create_table(
        "wallet_transactions",
        sa.Column("id", sa.BigInteger, primary_key=True),
        sa.Column("username", sa.Text, nullable=False),
        sa.Column(
            "received_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column("raw", postgresql.JSONB, nullable=False),
    )
    op.execute(VIEW)


def downgrade() -> None:
    op.execute("DROP VIEW claude.wallet_transactions")
    op.drop_table("wallet_transactions")
