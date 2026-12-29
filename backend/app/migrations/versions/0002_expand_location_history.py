"""Expand location_history

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-22
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql


revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("location_history", sa.Column("created_at", sa.DateTime(timezone=True)))
    op.add_column("location_history", sa.Column("accuracy", sa.Integer))
    op.add_column("location_history", sa.Column("altitude", sa.Integer))
    op.add_column("location_history", sa.Column("vertical_accuracy", sa.Integer))
    op.add_column("location_history", sa.Column("velocity", sa.Integer))
    op.add_column("location_history", sa.Column("course", sa.Integer))
    op.add_column("location_history", sa.Column("pressure", sa.Double))
    op.add_column("location_history", sa.Column("battery", sa.Integer))
    op.add_column("location_history", sa.Column("battery_status", sa.Integer))
    op.add_column("location_history", sa.Column("monitoring_mode", sa.Integer))
    op.add_column("location_history", sa.Column("trigger", sa.Text))
    op.add_column("location_history", sa.Column("connection", sa.Text))
    op.add_column("location_history", sa.Column("ssid", sa.Text))
    op.add_column("location_history", sa.Column("bssid", sa.Text))
    op.add_column("location_history", sa.Column("regions", postgresql.ARRAY(sa.Text)))
    op.add_column("location_history", sa.Column("region_ids", postgresql.ARRAY(sa.Text)))
    op.add_column("location_history", sa.Column("motion_activities", postgresql.ARRAY(sa.Text)))
    op.add_column("location_history", sa.Column("poi", sa.Text))
    op.add_column("location_history", sa.Column("tag", sa.Text))


def downgrade() -> None:
    op.drop_column("location_history", "tag")
    op.drop_column("location_history", "poi")
    op.drop_column("location_history", "motion_activities")
    op.drop_column("location_history", "region_ids")
    op.drop_column("location_history", "regions")
    op.drop_column("location_history", "bssid")
    op.drop_column("location_history", "ssid")
    op.drop_column("location_history", "connection")
    op.drop_column("location_history", "trigger")
    op.drop_column("location_history", "monitoring_mode")
    op.drop_column("location_history", "battery_status")
    op.drop_column("location_history", "battery")
    op.drop_column("location_history", "pressure")
    op.drop_column("location_history", "course")
    op.drop_column("location_history", "velocity")
    op.drop_column("location_history", "vertical_accuracy")
    op.drop_column("location_history", "altitude")
    op.drop_column("location_history", "accuracy")
    op.drop_column("location_history", "created_at")
