"""Add the views Claude can query

They leave out where phones were and what was bought. The README's
claude_reader login can read these views but not the tables behind them, so
think about what a new column reveals before adding it here.

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-23
"""

from alembic import op


revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


LOCATIONS = """
CREATE VIEW claude.locations AS
SELECT
    id, username, recorded_at, created_at, accuracy, velocity, battery,
    battery_status, monitoring_mode, trigger, connection, motion_activities,
    cardinality(regions) AS region_count,
    -- Great-circle distance (haversine). least() because rounding can put the
    -- value just over 1, which asin() rejects. It also ignores NULL, hence CASE.
    CASE WHEN previous_latitude IS NOT NULL THEN
        round(2 * 6371000 * asin(least(1, sqrt(
            sind((latitude - previous_latitude) / 2) ^ 2
            + cosd(previous_latitude) * cosd(latitude)
              * sind((longitude - previous_longitude) / 2) ^ 2
        ))))::integer
    END AS meters_from_previous
FROM (
    SELECT
        *,
        lag(latitude) OVER by_phone AS previous_latitude,
        lag(longitude) OVER by_phone AS previous_longitude
    FROM public.location_history
    WINDOW by_phone AS (PARTITION BY username ORDER BY recorded_at, id)
) AS fixes
"""

# The times stay text, exactly as Plaid sent them. raw_fields goes one level
# into objects ("location.city"), which Plaid sends even if all they hold is null.
TRANSACTIONS = """
CREATE VIEW claude.transactions AS
SELECT
    alias, date, authorized_date,
    raw->>'authorized_datetime' AS authorized_datetime,
    raw->>'datetime' AS datetime,
    currency, category, category_detail, pending,
    raw->>'payment_channel' AS payment_channel,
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
    ) AS raw_fields,
    updated_at
FROM public.transactions
"""

PLAID_SYNC = """
CREATE VIEW claude.plaid_sync AS
SELECT alias, last_attempt_at, last_synced_at
FROM public.plaid_sync
"""


def upgrade() -> None:
    op.execute("CREATE SCHEMA claude")
    op.execute(LOCATIONS)
    op.execute(TRANSACTIONS)
    op.execute(PLAID_SYNC)


def downgrade() -> None:
    op.execute("DROP VIEW claude.plaid_sync, claude.transactions, claude.locations")
    op.execute("DROP SCHEMA claude")
