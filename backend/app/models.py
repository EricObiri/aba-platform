"""Database tables. Money is stored in pesewas (1 GH₵ = 100 pesewas); times are UTC."""
import enum
import uuid
from datetime import datetime

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    DateTime,
    Enum,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .db import Base


def uid() -> uuid.UUID:
    return uuid.uuid4()


class Timestamped:
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


# ---------- Enums ----------

class StaffRole(str, enum.Enum):
    booking_agent = "booking_agent"
    dispatcher = "dispatcher"
    billing_officer = "billing_officer"
    hr_officer = "hr_officer"
    regional_admin = "regional_admin"
    principal = "principal"
    super_admin = "super_admin"


class RiderStatus(str, enum.Enum):
    active = "active"
    inactive = "inactive"
    awaiting_verification = "awaiting_verification"


class DriverStatus(str, enum.Enum):
    pending = "pending"  # signed up, documents not yet checked in person
    approved = "approved"
    suspended = "suspended"


class ContractType(str, enum.Enum):
    employee = "employee"
    contractor = "contractor"


class RideStatus(str, enum.Enum):
    requested = "requested"
    needs_info = "needs_info"
    confirmed = "confirmed"  # posted to the driver board
    claimed = "claimed"  # a driver holds it
    en_route = "en_route"
    arrived = "arrived"
    onboard = "onboard"  # pickup code verified
    completed = "completed"
    cancelled = "cancelled"  # free cancellation
    late_cancel = "late_cancel"  # billable
    no_show = "no_show"  # billable


class LegType(str, enum.Enum):
    outbound = "outbound"
    return_ = "return"


class MessageChannel(str, enum.Enum):
    sms = "sms"
    in_app = "in_app"
    whatsapp = "whatsapp"
    note = "note"  # internal staff note, never sent


class MessageDirection(str, enum.Enum):
    outbound = "outbound"
    inbound = "inbound"
    internal = "internal"


class LocationSource(str, enum.Enum):
    phone = "phone"
    tracker = "tracker"
    simulator = "simulator"


def _enum(e: type[enum.Enum], name: str) -> Enum:
    return Enum(e, name=name, values_callable=lambda x: [m.value for m in x])


# ---------- Reference data ----------

class Region(Base, Timestamped):
    __tablename__ = "regions"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uid)
    code: Mapped[str] = mapped_column(String(32), unique=True)
    name: Mapped[str] = mapped_column(String(120))
    active: Mapped[bool] = mapped_column(Boolean, default=True)


class StaffUser(Base, Timestamped):
    __tablename__ = "staff_users"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uid)
    cognito_sub: Mapped[str | None] = mapped_column(String(64), unique=True)
    email: Mapped[str] = mapped_column(String(200), unique=True)
    name: Mapped[str] = mapped_column(String(120))
    role: Mapped[StaffRole] = mapped_column(_enum(StaffRole, "staff_role"))
    # None = all regions (HQ roles)
    region_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("regions.id"))
    active: Mapped[bool] = mapped_column(Boolean, default=True)


class Facility(Base, Timestamped):
    __tablename__ = "facilities"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uid)
    region_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("regions.id"))
    name: Mapped[str] = mapped_column(String(200))
    address: Mapped[str] = mapped_column(String(300))
    digital_address: Mapped[str | None] = mapped_column(String(20))
    lat: Mapped[float] = mapped_column(Float)
    lng: Mapped[float] = mapped_column(Float)
    phone: Mapped[str | None] = mapped_column(String(30))
    active: Mapped[bool] = mapped_column(Boolean, default=True)


class MobilityOption(Base, Timestamped):
    __tablename__ = "mobility_options"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uid)
    code: Mapped[str] = mapped_column(String(40), unique=True)
    name: Mapped[str] = mapped_column(String(80))
    # Vehicle capability needed to carry this, e.g. "wheelchair"; None = any vehicle
    requires_capability: Mapped[str | None] = mapped_column(String(40))
    sort_order: Mapped[int] = mapped_column(Integer, default=0)
    active: Mapped[bool] = mapped_column(Boolean, default=True)


class RateCard(Base, Timestamped):
    """Versioned fare rules per region. A ride keeps the id of the card it was priced with."""

    __tablename__ = "rate_cards"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uid)
    region_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("regions.id"))
    name: Mapped[str] = mapped_column(String(120))
    effective_from: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    base_fare: Mapped[int] = mapped_column(Integer)  # pesewas
    per_km: Mapped[int] = mapped_column(Integer)
    per_minute: Mapped[int] = mapped_column(Integer)
    minimum_fare: Mapped[int] = mapped_column(Integer)
    waiting_per_minute: Mapped[int] = mapped_column(Integer, default=0)
    waiting_grace_minutes: Mapped[int] = mapped_column(Integer, default=10)
    # {"wheelchair": 2500, "stretcher": 8000, ...} keyed by mobility option code, pesewas
    surcharges: Mapped[dict] = mapped_column(JSON, default=dict)


class Setting(Base, Timestamped):
    """Admin-editable operating rules (booking window, hours, alert thresholds)."""

    __tablename__ = "settings"
    key: Mapped[str] = mapped_column(String(80), primary_key=True)
    value: Mapped[dict | list | int | str | float | bool] = mapped_column(JSON)


# ---------- People ----------

class Rider(Base, Timestamped):
    __tablename__ = "riders"
    __table_args__ = (UniqueConstraint("nhis_number", name="uq_rider_nhis"),)
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uid)
    region_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("regions.id"))
    nhis_number: Mapped[str] = mapped_column(String(30))
    phone: Mapped[str] = mapped_column(String(20), index=True)
    first_name: Mapped[str] = mapped_column(String(80))
    last_name: Mapped[str] = mapped_column(String(80))
    date_of_birth: Mapped[datetime | None] = mapped_column(DateTime(timezone=False))
    gender: Mapped[str | None] = mapped_column(String(20))
    home_address: Mapped[str] = mapped_column(String(300))
    home_digital_address: Mapped[str | None] = mapped_column(String(20))
    home_lat: Mapped[float] = mapped_column(Float)
    home_lng: Mapped[float] = mapped_column(Float)
    standing_options: Mapped[list] = mapped_column(JSON, default=list)  # mobility option codes
    weight_kg: Mapped[int | None] = mapped_column(Integer)
    notes: Mapped[str | None] = mapped_column(Text)
    status: Mapped[RiderStatus] = mapped_column(
        _enum(RiderStatus, "rider_status"), default=RiderStatus.active
    )
    # NHIS card checked by staff (card seen, or confirmed with NHIA). Unverified riders can still be booked.
    nhis_verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    nhis_verified_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("staff_users.id"))
    caregivers: Mapped[list["Caregiver"]] = relationship(back_populates="rider", cascade="all, delete-orphan")

    @property
    def full_name(self) -> str:
        return f"{self.first_name} {self.last_name}"


class Caregiver(Base, Timestamped):
    __tablename__ = "caregivers"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uid)
    rider_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("riders.id", ondelete="CASCADE"))
    name: Mapped[str] = mapped_column(String(120))
    phone: Mapped[str] = mapped_column(String(20), index=True)
    relationship_to_rider: Mapped[str | None] = mapped_column(String(60))
    handles_booking: Mapped[bool] = mapped_column(Boolean, default=False)
    rider: Mapped[Rider] = relationship(back_populates="caregivers")


class Driver(Base, Timestamped):
    __tablename__ = "drivers"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uid)
    region_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("regions.id"))
    cognito_sub: Mapped[str | None] = mapped_column(String(64), unique=True)
    first_name: Mapped[str] = mapped_column(String(80))
    last_name: Mapped[str] = mapped_column(String(80))
    phone: Mapped[str] = mapped_column(String(20), unique=True)
    contract_type: Mapped[ContractType] = mapped_column(_enum(ContractType, "contract_type"))
    status: Mapped[DriverStatus] = mapped_column(
        _enum(DriverStatus, "driver_status"), default=DriverStatus.pending
    )
    licence_number: Mapped[str | None] = mapped_column(String(40))
    licence_expiry: Mapped[datetime | None] = mapped_column(DateTime(timezone=False))
    documents_checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    documents_checked_by: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("staff_users.id"))
    vehicle_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("vehicles.id"))
    on_shift: Mapped[bool] = mapped_column(Boolean, default=False)
    vehicle: Mapped["Vehicle | None"] = relationship(foreign_keys=[vehicle_id])

    @property
    def full_name(self) -> str:
        return f"{self.first_name} {self.last_name}"


class Vehicle(Base, Timestamped):
    __tablename__ = "vehicles"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uid)
    region_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("regions.id"))
    plate: Mapped[str] = mapped_column(String(20), unique=True)
    make_model: Mapped[str] = mapped_column(String(80))
    owner_type: Mapped[str] = mapped_column(String(20))  # government | contractor
    capabilities: Mapped[list] = mapped_column(JSON, default=list)  # ["wheelchair", "stretcher", "oxygen"]
    seats: Mapped[int] = mapped_column(Integer, default=3)  # passenger seats besides the driver
    tracker_device_id: Mapped[str | None] = mapped_column(String(80), unique=True)
    active: Mapped[bool] = mapped_column(Boolean, default=True)


class Shift(Base, Timestamped):
    """A driver's on-shift period (go online → go offline). Feeds timesheets and payroll later."""

    __tablename__ = "shifts"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uid)
    driver_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("drivers.id"), index=True)
    vehicle_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("vehicles.id"))
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


# ---------- Rides ----------

class Ride(Base, Timestamped):
    __tablename__ = "rides"
    __table_args__ = (
        Index("ix_rides_status_pickup", "status", "pickup_at"),
        Index("ix_rides_booking_ref", "booking_ref"),
    )
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uid)
    ref: Mapped[str] = mapped_column(String(20), unique=True)  # ABA-10482-1
    booking_ref: Mapped[str] = mapped_column(String(20))  # ABA-10482, shared by outbound and return legs
    leg: Mapped[LegType] = mapped_column(_enum(LegType, "leg_type"), default=LegType.outbound)
    region_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("regions.id"))
    rider_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("riders.id"), index=True)
    booked_by_staff_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("staff_users.id"))
    booked_via: Mapped[str] = mapped_column(String(20), default="phone")  # phone | rider_app

    pickup_address: Mapped[str] = mapped_column(String(300))
    pickup_lat: Mapped[float] = mapped_column(Float)
    pickup_lng: Mapped[float] = mapped_column(Float)
    dropoff_address: Mapped[str] = mapped_column(String(300))
    dropoff_lat: Mapped[float] = mapped_column(Float)
    dropoff_lng: Mapped[float] = mapped_column(Float)
    facility_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("facilities.id"))

    pickup_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    appointment_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    mobility_options: Mapped[list] = mapped_column(JSON, default=list)
    companion_name: Mapped[str | None] = mapped_column(String(120))
    companion_relationship: Mapped[str | None] = mapped_column(String(60))
    notes_for_driver: Mapped[str | None] = mapped_column(Text)

    status: Mapped[RideStatus] = mapped_column(
        _enum(RideStatus, "ride_status"), default=RideStatus.requested, index=True
    )
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    driver_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("drivers.id"), index=True)
    vehicle_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("vehicles.id"))
    claimed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    # Pricing, fixed at confirmation
    est_distance_km: Mapped[float | None] = mapped_column(Float)
    est_duration_min: Mapped[float | None] = mapped_column(Float)
    distance_source: Mapped[str | None] = mapped_column(String(20))  # google | estimate
    rate_card_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("rate_cards.id"))
    fare: Mapped[int | None] = mapped_column(Integer)  # pesewas
    fare_breakdown: Mapped[dict | None] = mapped_column(JSON)
    fare_override: Mapped[int | None] = mapped_column(Integer)
    fare_override_reason: Mapped[str | None] = mapped_column(Text)
    billable: Mapped[bool] = mapped_column(Boolean, default=False)

    pickup_code_hash: Mapped[str | None] = mapped_column(String(128))
    pickup_code_attempts: Mapped[int] = mapped_column(Integer, default=0)
    code_verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    arrived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    cancel_reason: Mapped[str | None] = mapped_column(Text)
    invoice_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))  # set by billing (Phase 2)

    rider: Mapped[Rider] = relationship()
    driver: Mapped[Driver | None] = relationship()
    vehicle: Mapped[Vehicle | None] = relationship()
    facility: Mapped[Facility | None] = relationship()
    events: Mapped[list["RideEvent"]] = relationship(
        back_populates="ride", order_by="RideEvent.at", cascade="all, delete-orphan"
    )
    messages: Mapped[list["Message"]] = relationship(
        back_populates="ride", order_by="Message.created_at", cascade="all, delete-orphan"
    )

    @property
    def final_fare(self) -> int | None:
        return self.fare_override if self.fare_override is not None else self.fare


class RideEvent(Base):
    """Audit trail: every status change and significant action on a ride."""

    __tablename__ = "ride_events"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    ride_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("rides.id", ondelete="CASCADE"), index=True)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    kind: Mapped[str] = mapped_column(String(40))  # status | fare_override | code_reissued | alert ...
    from_status: Mapped[str | None] = mapped_column(String(20))
    to_status: Mapped[str | None] = mapped_column(String(20))
    actor_type: Mapped[str] = mapped_column(String(20))  # staff | driver | rider | system
    actor_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    actor_name: Mapped[str | None] = mapped_column(String(120))
    note: Mapped[str | None] = mapped_column(Text)
    lat: Mapped[float | None] = mapped_column(Float)
    lng: Mapped[float | None] = mapped_column(Float)
    ride: Mapped[Ride] = relationship(back_populates="events")


class Message(Base):
    __tablename__ = "messages"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uid)
    ride_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("rides.id", ondelete="CASCADE"), index=True)
    rider_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("riders.id"))
    channel: Mapped[MessageChannel] = mapped_column(_enum(MessageChannel, "message_channel"))
    direction: Mapped[MessageDirection] = mapped_column(_enum(MessageDirection, "message_direction"))
    to_phone: Mapped[str | None] = mapped_column(String(20))
    from_phone: Mapped[str | None] = mapped_column(String(20))
    body: Mapped[str] = mapped_column(Text)
    sender_staff_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("staff_users.id"))
    sender_name: Mapped[str | None] = mapped_column(String(120))
    # queued | sent | delivered | failed | received | logged
    delivery_status: Mapped[str] = mapped_column(String(20), default="queued")
    provider_ref: Mapped[str | None] = mapped_column(String(120))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    ride: Mapped[Ride | None] = relationship(back_populates="messages")


class LocationPoint(Base):
    """GPS fixes from driver phones, vehicle trackers (via adapters) or the dev simulator."""

    __tablename__ = "location_points"
    __table_args__ = (Index("ix_location_vehicle_time", "vehicle_id", "recorded_at"),)
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    source: Mapped[LocationSource] = mapped_column(_enum(LocationSource, "location_source"))
    vehicle_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("vehicles.id"))
    driver_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("drivers.id"))
    ride_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("rides.id"))
    device_id: Mapped[str | None] = mapped_column(String(80))
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    lat: Mapped[float] = mapped_column(Float)
    lng: Mapped[float] = mapped_column(Float)
    speed_kmh: Mapped[float | None] = mapped_column(Float)
    heading: Mapped[float | None] = mapped_column(Float)
    ignition: Mapped[bool | None] = mapped_column(Boolean)


class RiderLoginCode(Base):
    """One-time sign-in codes for the rider app, texted to the rider's or caregiver's phone. Stored hashed."""

    __tablename__ = "rider_login_codes"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uid)
    phone: Mapped[str] = mapped_column(String(20), index=True)  # digits as typed by the rider
    code_hash: Mapped[str] = mapped_column(String(128))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class RefCounter(Base):
    """Sequential booking numbers (ABA-10001, ABA-10002, ...)."""

    __tablename__ = "ref_counters"
    name: Mapped[str] = mapped_column(String(40), primary_key=True)
    value: Mapped[int] = mapped_column(BigInteger)
