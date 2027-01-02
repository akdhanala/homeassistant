"""SQLAlchemy models. After changing one, add a migration (see the README)."""

# A module import, because BankTransaction's `date` column would shadow the type.
import datetime as dt
from decimal import Decimal
from enum import StrEnum
from uuid import UUID

from shapely import Polygon
from sqlalchemy import (
    BigInteger, CheckConstraint, DateTime, Double, Enum, ForeignKey, Index, Numeric, Text, func, true,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column
from sqlalchemy.types import UserDefinedType


class PolygonType(UserDefinedType):
    """Postgres's built-in `polygon`, as a shapely Polygon without holes."""

    cache_ok = True

    def get_col_spec(self, **_) -> str:
        return "polygon"

    def bind_processor(self, dialect):
        def process(polygon: Polygon | None) -> str | None:
            if polygon is None:
                return None
            # Postgres joins the last corner to the first itself.
            corners = list(polygon.exterior.coords)[:-1]
            return "(" + ",".join(f"({x!r},{y!r})" for x, y in corners) + ")"

        return process

    def result_processor(self, dialect, coltype):
        def process(value: str | None) -> Polygon | None:
            if value is None:
                return None
            numbers = [float(number) for number in value.strip("()").replace("),(", ",").split(",")]
            return Polygon(list(zip(numbers[::2], numbers[1::2])))

        return process


class Base(DeclarativeBase):
    type_annotation_map = {
        str: Text,
        float: Double,
        dt.datetime: DateTime(timezone=True),
        list[str]: ARRAY(Text),
        Polygon: PolygonType,
    }


class LocationHistory(Base):
    """Locations from the OwnTracks iOS app. NULL means the phone didn't send
    the field, or sent something unusable."""

    __tablename__ = "location_history"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    username: Mapped[str]
    latitude: Mapped[float]
    longitude: Mapped[float]
    # When the GPS fix was taken.
    recorded_at: Mapped[dt.datetime]
    # When the phone built the message; sent only if over a second from the fix.
    created_at: Mapped[dt.datetime | None]
    accuracy: Mapped[int | None]  # meters
    altitude: Mapped[int | None]  # meters above sea level
    vertical_accuracy: Mapped[int | None]  # meters
    velocity: Mapped[int | None]  # km/h
    course: Mapped[int | None]  # degrees
    pressure: Mapped[float | None]  # kPa
    battery: Mapped[int | None]  # percent
    # 1 unplugged, 2 charging, 3 full.
    battery_status: Mapped[int | None]
    # -1 quiet, 0 manual, 1 significant, 2 move.
    monitoring_mode: Mapped[int | None]
    # Why it was sent, such as "u" (by the user), "p" (ping) or "c" (region).
    trigger: Mapped[str | None]
    # "w" Wi-Fi, "m" mobile, "o" offline.
    connection: Mapped[str | None]
    ssid: Mapped[str | None]
    bssid: Mapped[str | None]
    # The regions the phone is in, by name and by ID.
    regions: Mapped[list[str] | None]
    region_ids: Mapped[list[str] | None]
    motion_activities: Mapped[list[str] | None]
    poi: Mapped[str | None]
    tag: Mapped[str | None]


class PlaidSync(Base):
    """One row per linked bank (alias from PLAID_ACCESS_TOKENS)."""

    __tablename__ = "plaid_sync"

    alias: Mapped[str] = mapped_column(primary_key=True)
    # Where the next /transactions/sync call resumes; NULL means from scratch.
    cursor: Mapped[str | None]
    last_attempt_at: Mapped[dt.datetime]
    last_synced_at: Mapped[dt.datetime | None]


class BankTransaction(Base):
    __tablename__ = "transactions"
    __table_args__ = (Index("transactions_date", "date"),)

    transaction_id: Mapped[str] = mapped_column(primary_key=True)
    alias: Mapped[str]
    account_id: Mapped[str]
    date: Mapped[dt.date]
    authorized_date: Mapped[dt.date | None]
    # Plaid's sign: positive is money out of the account.
    amount: Mapped[Decimal] = mapped_column(Numeric(14, 2))
    currency: Mapped[str | None]
    name: Mapped[str]
    merchant_name: Mapped[str | None]
    category: Mapped[str | None]
    category_detail: Mapped[str | None]
    pending: Mapped[bool]
    # "in store", "online" or "other".
    payment_channel: Mapped[str | None]
    # Where the purchase was made, if the bank says; mostly for large chains.
    street: Mapped[str | None]
    city: Mapped[str | None]
    postcode: Mapped[str | None]
    website: Mapped[str | None]  # the merchant's
    # For a posted charge, the ID it had while pending.
    pending_transaction_id: Mapped[str | None]
    # All that Plaid sent. Give a field its own column if the app needs it.
    raw: Mapped[dict] = mapped_column(JSONB)
    updated_at: Mapped[dt.datetime] = mapped_column(server_default=func.now())


class WalletTransaction(Base):
    """Apple Wallet taps sent by an iOS shortcut. A tap isn't always a charge: the
    shortcut may also run for a declined payment."""

    __tablename__ = "wallet_transactions"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    username: Mapped[str]
    received_at: Mapped[dt.datetime] = mapped_column(server_default=func.now())
    # What the shortcut sent, which can include where the phone was. app/routers/wallet.py
    # replaces the few values that jsonb can't hold.
    raw: Mapped[dict] = mapped_column(JSONB)


class Decision(StrEnum):
    SUSPECTED = "suspected"
    OK = "ok"
    UNDECIDED = "undecided"


class CreditCardReport(Base):
    """Whether a charge looks like ours, and why. At most one per charge."""

    __tablename__ = "credit_card_reports"
    # Postgres looks for reports of each place that's deleted.
    __table_args__ = (Index("credit_card_reports_place_id", "place_id"),)

    # Not a foreign key, because Plaid replaces a pending transaction when the
    # charge posts, and the report should outlive it. The posted one then has
    # this ID in pending_transaction_id.
    transaction_id: Mapped[str] = mapped_column(primary_key=True)
    # The place that a rule matched, and the phone location nearest it; NULL if none
    # did. The places refresh keeps places that are linked here.
    location_id: Mapped[int | None] = mapped_column(ForeignKey("location_history.id"))
    place_id: Mapped[UUID | None] = mapped_column(ForeignKey("places.id"))
    decision: Mapped[Decision] = mapped_column(
        Enum(
            Decision,
            name="credit_card_reports_decision",
            native_enum=False,
            create_constraint=True,
            length=None,
            values_callable=lambda decisions: [d.value for d in decisions],
        ),
        server_default=Decision.UNDECIDED.value,
    )
    reason: Mapped[str | None]
    created_at: Mapped[dt.datetime] = mapped_column(server_default=func.now())
    # When a person cleared the charge; NULL if nobody has. A separate dashboard sets
    # it, and this app never does.
    reviewed_at: Mapped[dt.datetime | None]


class PlaceCluster(Base):
    """The areas whose places are loaded: a box around each cluster of the phones'
    recent locations, or several that overlap (see app/places/clusters.py)."""

    __tablename__ = "place_clusters"

    id: Mapped[UUID] = mapped_column(primary_key=True)
    # Corners are (longitude, latitude).
    area: Mapped[Polygon]
    # The Overture release its places were last loaded from, such as "2026-12-16.0".
    release: Mapped[str]
    refreshed_at: Mapped[dt.datetime] = mapped_column(server_default=func.now())


class PlacesRefresh(Base):
    """The last places refresh that fully succeeded. At most one row."""

    __tablename__ = "places_refresh"
    __table_args__ = (CheckConstraint("only_row", name="places_refresh_only_row"),)

    only_row: Mapped[bool] = mapped_column(primary_key=True, server_default=true())
    # Just before it read the phones' locations.
    started_at: Mapped[dt.datetime]


class Place(Base):
    """Places, such as shops and restaurants, from Overture Maps, inside the
    areas in place_clusters.

    One that Overture drops stays, but an area's places are deleted once no phone
    has been there recently, except those that a credit card report links to. Before
    pointing another foreign key here, make PlaceRepository.clean_up keep its places too.

    See https://docs.overturemaps.org/schema/reference/places/place/. NULL means
    Overture doesn't say.
    """

    __tablename__ = "places"
    __table_args__ = (Index("places_latitude_longitude", "latitude", "longitude"),)

    # Overture's own ID (GERS), which usually stays the same between releases.
    id: Mapped[UUID] = mapped_column(primary_key=True)
    latitude: Mapped[float]
    longitude: Mapped[float]
    name: Mapped[str | None]
    # One of about 280 simple labels.
    basic_category: Mapped[str | None]
    # From Overture's detailed taxonomy: the category, and the path down to it.
    category: Mapped[str | None]
    category_path: Mapped[list[str] | None]
    # 0 to 1: how likely it is that the place exists.
    confidence: Mapped[float | None]
    # "open", "temporarily_closed" or "permanently_closed".
    operating_status: Mapped[str | None]
    brand: Mapped[str | None]
    brand_wikidata: Mapped[str | None]
    # The first address, if there are several.
    street: Mapped[str | None]
    locality: Mapped[str | None]
    region: Mapped[str | None]
    postcode: Mapped[str | None]
    country: Mapped[str | None]
    websites: Mapped[list[str] | None]
    phones: Mapped[list[str] | None]
