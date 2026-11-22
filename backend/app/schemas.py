from datetime import date, datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from .models import ContractType, DriverStatus, LegType, RiderStatus, RideStatus, StaffRole


class ORM(BaseModel):
    model_config = ConfigDict(from_attributes=True)


# ---------- Reference ----------

class RegionOut(ORM):
    id: UUID
    code: str
    name: str


class FacilityOut(ORM):
    id: UUID
    name: str
    address: str
    digital_address: str | None
    lat: float
    lng: float


class MobilityOptionOut(ORM):
    id: UUID
    code: str
    name: str
    requires_capability: str | None
    active: bool
    sort_order: int


class MobilityOptionIn(BaseModel):
    code: str = Field(pattern=r"^[a-z0-9_]{2,40}$")
    name: str = Field(min_length=2, max_length=80)
    requires_capability: str | None = None
    sort_order: int = 0
    active: bool = True


class RateCardOut(ORM):
    id: UUID
    region_id: UUID
    name: str
    effective_from: datetime
    base_fare: int
    per_km: int
    per_minute: int
    minimum_fare: int
    waiting_per_minute: int
    waiting_grace_minutes: int
    surcharges: dict


class RateCardIn(BaseModel):
    region_id: UUID
    name: str
    effective_from: datetime
    base_fare: int = Field(ge=0)
    per_km: int = Field(ge=0)
    per_minute: int = Field(ge=0)
    minimum_fare: int = Field(ge=0)
    waiting_per_minute: int = Field(ge=0, default=0)
    waiting_grace_minutes: int = Field(ge=0, default=10)
    surcharges: dict[str, int] = {}


class StaffOut(ORM):
    id: UUID
    name: str
    email: str
    role: StaffRole
    region_id: UUID | None


# ---------- Riders ----------

class CaregiverIn(BaseModel):
    name: str
    phone: str
    relationship_to_rider: str | None = None
    handles_booking: bool = False


class CaregiverOut(ORM):
    id: UUID
    name: str
    phone: str
    relationship_to_rider: str | None
    handles_booking: bool


class RiderIn(BaseModel):
    region_id: UUID
    nhis_number: str = Field(min_length=4, max_length=30)
    phone: str = Field(min_length=9, max_length=20)
    first_name: str
    last_name: str
    date_of_birth: date | None = None
    gender: str | None = None
    home_address: str
    home_digital_address: str | None = None
    home_lat: float
    home_lng: float
    standing_options: list[str] = []
    weight_kg: int | None = None
    notes: str | None = None
    caregivers: list[CaregiverIn] = []

    @field_validator("phone")
    @classmethod
    def digits(cls, v: str) -> str:
        return "".join(ch for ch in v if ch.isdigit() or ch == "+")


class RiderOut(ORM):
    id: UUID
    region_id: UUID
    nhis_number: str
    phone: str
    first_name: str
    last_name: str
    full_name: str
    date_of_birth: datetime | None
    gender: str | None
    home_address: str
    home_digital_address: str | None
    home_lat: float
    home_lng: float
    standing_options: list[str]
    weight_kg: int | None
    notes: str | None
    status: RiderStatus
    nhis_verified_at: datetime | None = None
    caregivers: list[CaregiverOut]


# ---------- Drivers & vehicles ----------

class VehicleOut(ORM):
    id: UUID
    plate: str
    make_model: str
    owner_type: str
    capabilities: list[str]
    seats: int
    tracker_device_id: str | None
    active: bool


class DriverOut(ORM):
    id: UUID
    region_id: UUID
    first_name: str
    last_name: str
    full_name: str
    phone: str
    contract_type: ContractType
    status: DriverStatus
    licence_number: str | None
    licence_expiry: datetime | None
    documents_checked_at: datetime | None
    on_shift: bool
    vehicle: VehicleOut | None


# ---------- Rides ----------

class Place(BaseModel):
    address: str
    lat: float
    lng: float


class BookingIn(BaseModel):
    rider_id: UUID
    pickup: Place
    dropoff: Place
    facility_id: UUID | None = None
    pickup_at: datetime
    appointment_at: datetime | None = None
    return_pickup_at: datetime | None = None
    mobility_options: list[str] = []
    companion_name: str | None = None
    companion_relationship: str | None = None
    notes_for_driver: str | None = None

    @field_validator("pickup_at", "appointment_at", "return_pickup_at")
    @classmethod
    def aware(cls, v: datetime | None) -> datetime | None:
        if v is not None and v.tzinfo is None:
            raise ValueError("Times must include a timezone offset")
        return v


class RideEventOut(ORM):
    at: datetime
    kind: str
    from_status: str | None
    to_status: str | None
    actor_type: str
    actor_name: str | None
    note: str | None


class MessageOut(ORM):
    id: UUID
    channel: str
    direction: str
    to_phone: str | None
    from_phone: str | None
    body: str
    sender_name: str | None
    delivery_status: str
    created_at: datetime


class RideRiderOut(ORM):
    id: UUID
    full_name: str
    phone: str
    nhis_number: str
    date_of_birth: datetime | None
    caregivers: list[CaregiverOut]


class RideDriverOut(ORM):
    id: UUID
    full_name: str
    phone: str


class RideOut(ORM):
    id: UUID
    ref: str
    booking_ref: str
    leg: LegType
    region_id: UUID
    rider: RideRiderOut
    booked_via: str
    pickup_address: str
    pickup_lat: float
    pickup_lng: float
    dropoff_address: str
    dropoff_lat: float
    dropoff_lng: float
    facility_id: UUID | None
    pickup_at: datetime
    appointment_at: datetime | None
    mobility_options: list[str]
    companion_name: str | None
    companion_relationship: str | None
    notes_for_driver: str | None
    status: RideStatus
    confirmed_at: datetime | None
    driver: RideDriverOut | None
    vehicle: VehicleOut | None
    est_distance_km: float | None
    est_duration_min: float | None
    distance_source: str | None
    fare: int | None
    fare_breakdown: dict | None
    fare_override: int | None
    fare_override_reason: str | None
    final_fare: int | None
    billable: bool
    arrived_at: datetime | None
    code_verified_at: datetime | None
    completed_at: datetime | None
    cancel_reason: str | None
    created_at: datetime
    unclaimed_alert: bool = False
    alert_due_at: datetime | None = None


class RideDetailOut(RideOut):
    events: list[RideEventOut]
    messages: list[MessageOut]
    other_legs: list[RideOut] = []


class BookingOut(BaseModel):
    rides: list[RideOut]


class ConfirmOut(BaseModel):
    rides: list[RideOut]
    # Shown to staff once, in case the rider asks on the phone. Never stored in plain text.
    codes: dict[str, str]


class MessageIn(BaseModel):
    body: str = Field(min_length=1, max_length=600)
    channel: str = Field(default="sms", pattern="^(sms|note)$")


class InfoRequestIn(BaseModel):
    question: str = Field(min_length=3, max_length=500)


class CancelIn(BaseModel):
    reason: str = Field(min_length=3, max_length=300)
    whole_booking: bool = True


class AssignIn(BaseModel):
    driver_id: UUID
    override: bool = False


class ReleaseIn(BaseModel):
    reason: str = Field(min_length=3, max_length=300)


class FareOverrideIn(BaseModel):
    amount: int = Field(ge=0)
    reason: str = Field(min_length=3, max_length=300)


class EligibleDriverOut(BaseModel):
    driver: DriverOut
    problems: list[str]
    distance_km: float | None


# ---------- Fleet ----------

class VehiclePosition(BaseModel):
    vehicle_id: UUID
    plate: str
    make_model: str
    capabilities: list[str]
    driver_id: UUID | None
    driver_name: str | None
    state: str  # idle | to_pickup | with_rider | offline
    ride_ref: str | None
    rider_name: str | None
    lat: float
    lng: float
    recorded_at: datetime
    source: str
    stale: bool


class SummaryOut(BaseModel):
    pending: int
    needs_info: int
    confirmed_unclaimed: int
    unclaimed_alerts: int
    today_total: int
    today_completed: int
    in_progress: int
    drivers_on_shift: int
    drivers_idle: int
