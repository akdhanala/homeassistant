"""Alembic's entry point, for app startup and the `alembic` command alike.

Leaves logging alone, since it also runs inside the app.
"""

from alembic import context
from sqlalchemy import text
from sqlalchemy.dialects.postgresql.base import ischema_names

from app import db
from app.models import Base, PolygonType


# Any constant works, as long as nothing else in the database locks on it.
LOCK_ID = 7_202_612_220
# Lets Alembic recognize our polygon columns when it compares them with the models.
ischema_names["polygon"] = PolygonType


def run_migrations() -> None:
    engine = context.config.attributes.get("engine") or db.get_engine()
    with engine.connect() as conn:
        context.configure(connection=conn, target_metadata=Base.metadata)
        with context.begin_transaction():
            # Servers starting at once take turns. Held until the transaction
            # ends; later ones then find nothing left to do.
            conn.execute(text("SELECT pg_advisory_xact_lock(:id)"), {"id": LOCK_ID})
            context.run_migrations()


if context.is_offline_mode():
    raise SystemExit("Offline mode (--sql) isn't supported")
run_migrations()
