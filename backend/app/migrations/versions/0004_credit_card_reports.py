"""Add credit_card_reports and transactions.payment_channel

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-24
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql


revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


# As in 0003, except where payment_channel comes from.
TRANSACTIONS_VIEW = """
CREATE OR REPLACE VIEW claude.transactions AS
SELECT
    alias, date, authorized_date,
    raw->>'authorized_datetime' AS authorized_datetime,
    raw->>'datetime' AS datetime,
    currency, category, category_detail, pending,
    {payment_channel} AS payment_channel,
    ARRAY(
        SELECT field.key
        FROM jsonb_each(raw) AS field
        WHERE jsonb_typeof(field.value) NOT IN ('null', 'object')
            AND field.value NOT IN ('[]', '""')
        UNION ALL
        SELECT field.key || '.' || nested.key
        FROM jsonb_each(raw) AS field
        CROSS JOIN jsonb_each(
            CASE jsonb_typeof(field.value) WHEN 'object' THEN field.value ELSE '{{}}' END
        ) AS nested
        WHERE nested.value NOT IN ('null', '[]', '{{}}', '""')
        ORDER BY 1
    ) AS raw_fields,
    updated_at
FROM public.transactions
"""


def upgrade() -> None:
    op.create_table(
        "credit_card_reports",
        sa.Column("transaction_id", sa.Text, primary_key=True),
        sa.Column("location_ids", postgresql.ARRAY(sa.BigInteger), nullable=False),
        sa.Column("decision", sa.String, server_default="undecided", nullable=False),
        sa.Column("reason", sa.Text),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint(
            "decision IN ('suspected', 'ok', 'undecided')", name="credit_card_reports_decision"
        ),
    )
    op.add_column("transactions", sa.Column("payment_channel", sa.Text))
    op.execute("UPDATE transactions SET payment_channel = raw->>'payment_channel'")
    op.execute(TRANSACTIONS_VIEW.format(payment_channel="payment_channel"))


def downgrade() -> None:
    # The view first: Postgres won't drop a column that a view uses.
    op.execute(TRANSACTIONS_VIEW.format(payment_channel="raw->>'payment_channel'"))
    op.drop_column("transactions", "payment_channel")
    op.drop_table("credit_card_reports")
