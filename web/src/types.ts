export type RideStatus =
  | "requested" | "needs_info" | "confirmed" | "claimed" | "en_route" | "arrived"
  | "onboard" | "completed" | "cancelled" | "late_cancel" | "no_show";

export type StaffRole =
  | "booking_agent" | "dispatcher" | "billing_officer" | "hr_officer" | "regional_admin" | "principal" | "super_admin";

export interface Staff { id: string; name: string; email: string; role: StaffRole; region_id: string | null }
export interface Region { id: string; code: string; name: string }
export interface Facility { id: string; name: string; address: string; digital_address: string | null; lat: number; lng: number }
export interface MobilityOption { id: string; code: string; name: string; requires_capability: string | null; active: boolean; sort_order: number }

export interface Caregiver { id?: string; name: string; phone: string; relationship_to_rider: string | null; handles_booking: boolean }
export interface Rider {
  id: string; region_id: string; nhis_number: string; phone: string; first_name: string; last_name: string;
  full_name: string; date_of_birth: string | null; gender: string | null; home_address: string;
  home_digital_address: string | null; home_lat: number; home_lng: number; standing_options: string[];
  weight_kg: number | null; notes: string | null; status: "active" | "inactive" | "awaiting_verification";
  nhis_verified_at: string | null; caregivers: Caregiver[];
}

export interface Vehicle {
  id: string; plate: string; make_model: string; owner_type: string; capabilities: string[]; seats: number;
  tracker_device_id: string | null; active: boolean;
}
export interface Driver {
  id: string; region_id: string; first_name: string; last_name: string; full_name: string; phone: string;
  contract_type: "employee" | "contractor"; status: "pending" | "approved" | "suspended";
  licence_number: string | null; licence_expiry: string | null; documents_checked_at: string | null;
  on_shift: boolean; vehicle: Vehicle | null;
}

export interface RideEvent { at: string; kind: string; from_status: string | null; to_status: string | null; actor_type: string; actor_name: string | null; note: string | null }
export interface Message { id: string; channel: string; direction: string; to_phone: string | null; from_phone: string | null; body: string; sender_name: string | null; delivery_status: string; created_at: string }

export interface Ride {
  id: string; ref: string; booking_ref: string; leg: "outbound" | "return"; region_id: string;
  rider: { id: string; full_name: string; phone: string; nhis_number: string; date_of_birth: string | null; caregivers: Caregiver[] };
  booked_via: string; pickup_address: string; pickup_lat: number; pickup_lng: number;
  dropoff_address: string; dropoff_lat: number; dropoff_lng: number; facility_id: string | null;
  pickup_at: string; appointment_at: string | null; mobility_options: string[];
  companion_name: string | null; companion_relationship: string | null; notes_for_driver: string | null;
  status: RideStatus; confirmed_at: string | null;
  driver: { id: string; full_name: string; phone: string } | null; vehicle: Vehicle | null;
  est_distance_km: number | null; est_duration_min: number | null; distance_source: string | null;
  fare: number | null; fare_breakdown: FareBreakdown | null; fare_override: number | null;
  fare_override_reason: string | null; final_fare: number | null; billable: boolean;
  arrived_at: string | null; code_verified_at: string | null; completed_at: string | null;
  cancel_reason: string | null; created_at: string; unclaimed_alert: boolean; alert_due_at: string | null;
}
export interface RideDetail extends Ride { events: RideEvent[]; messages: Message[]; other_legs: Ride[] }
export interface FareBreakdown {
  base: number; distance: number; time: number; surcharges: Record<string, number>;
  minimum_applied: boolean; distance_km: number; duration_min: number;
}

export interface EligibleDriver { driver: Driver; problems: string[]; distance_km: number | null }

export interface VehiclePosition {
  vehicle_id: string; plate: string; make_model: string; capabilities: string[]; driver_id: string | null;
  driver_name: string | null; state: "idle" | "to_pickup" | "with_rider" | "offline"; ride_ref: string | null;
  rider_name: string | null; lat: number; lng: number; recorded_at: string; source: string; stale: boolean;
}

export interface Summary {
  pending: number; needs_info: number; confirmed_unclaimed: number; unclaimed_alerts: number;
  today_total: number; today_completed: number; in_progress: number; drivers_on_shift: number; drivers_idle: number;
}

export interface RateCard {
  id: string; region_id: string; name: string; effective_from: string; base_fare: number; per_km: number;
  per_minute: number; minimum_fare: number; waiting_per_minute: number; waiting_grace_minutes: number;
  surcharges: Record<string, number>;
}
