"""Add reviewed_at to the credit card reports

Reports made before this count as unreviewed. Downgrading loses the reviews.

Revision ID: 0010
Revises: 0009
Create Date: 2027-01-01
"""

import sqlalchemy as sa
from alembic import op


revision = "0010"
down_revision = "0009"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("credit_card_reports", sa.Column("reviewed_at", sa.DateTime(timezone=True)))


def downgrade() -> None:
    op.drop_column("credit_card_reports", "reviewed_at")
