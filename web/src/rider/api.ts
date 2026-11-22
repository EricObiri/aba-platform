/** Rider app API client. The session token from phone sign-in is kept in this browser. */
const BASE = import.meta.env.VITE_API_BASE ?? "";
const TOKEN_KEY = "aba.rider.token";
const PHONE_KEY = "aba.rider.phone";
const CODES_KEY = "aba.rider.codes";
const ACTIVE_KEY = "aba.rider.activeRide";

function store(key: string, value: string | null) {
  try { value === null ? localStorage.removeItem(key) : localStorage.setItem(key, value); } catch { /* private mode */ }
}
function load(key: string): string | null {
  try { return localStorage.getItem(key); } catch { return null; }
}

export const session = {
  token: () => load(TOKEN_KEY),
  phone: () => load(PHONE_KEY) ?? "",
  set: (token: string, phone: string) => { store(TOKEN_KEY, token); store(PHONE_KEY, phone); },
  clear: () => { store(TOKEN_KEY, null); store(ACTIVE_KEY, null); },
  activeRide: () => load(ACTIVE_KEY),
  setActiveRide: (id: string | null) => store(ACTIVE_KEY, id),
  /** Pickup codes are shown once by the server; keep them so a refresh doesn't lose them. */
  codes: (): Record<string, string> => { try { return JSON.parse(load(CODES_KEY) ?? "{}"); } catch { return {}; } },
  addCodes: (c: Record<string, string>) => store(CODES_KEY, JSON.stringify({ ...session.codes(), ...c })),
};

export class RiderApiError extends Error {
  status: number;
  problems: string[];
  constructor(status: number, message: string, problems: string[] = []) {
    super(message);
    this.status = status;
    this.problems = problems.length ? problems : [message];
  }
}

async function request<T>(method: string, path: string, body?: unknown): Promise<T> {
  const token = session.token();
  let res: Response;
  try {
    res = await fetch(`${BASE}/api/rider${path}`, {
      method,
      headers: { "Content-Type": "application/json", ...(token ? { Authorization: `Bearer ${token}` } : {}) },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch {
    throw new RiderApiError(0, "Can't reach Aba Transport. Check your internet connection and try again.");
  }
  if (!res.ok) {
    let message = "Something went wrong. Try again.";
    let problems: string[] = [];
    try {
      const d = (await res.json()).detail;
      if (typeof d === "string") message = d;
      else if (d?.message) { message = d.message; problems = d.problems ?? []; }
    } catch { /* not JSON */ }
    if (res.status === 401) session.clear();
    throw new RiderApiError(res.status, message, problems);
  }
  return res.json() as Promise<T>;
}

export const riderApi = {
  get: <T>(path: string) => request<T>("GET", path),
  post: <T>(path: string, body: unknown = {}) => request<T>("POST", path, body),
};

export interface RiderBrief {
  id: string; first_name: string; full_name: string; is_self: boolean; home_address: string;
  home_lat: number; home_lng: number; standing_options: string[]; nhis_verified: boolean; can_book: boolean;
}
export interface Place { id?: string; name: string; address: string; lat: number; lng: number }
export interface Me {
  phone_last4: string; riders: RiderBrief[]; facilities: (Place & { id: string })[];
  options: { code: string; name: string }[]; demo_auto_dispatch: boolean; min_lead_hours: number;
  max_days_ahead: number; operating_start: string; operating_end: string; booking_line: string;
}
export interface RideView {
  id: string; ref: string; booking_ref: string; leg: "outbound" | "return"; rider_first_name: string;
  status: "requested" | "needs_info" | "confirmed" | "claimed" | "en_route" | "arrived" | "onboard" | "completed"
    | "cancelled" | "late_cancel" | "no_show";
  pickup_address: string; pickup_lat: number; pickup_lng: number; dropoff_address: string; dropoff_lat: number;
  dropoff_lng: number; pickup_at: string; mobility_options: string[]; companion_name: string | null;
  est_distance_km: number | null; est_duration_min: number | null;
  driver: { first_name: string; phone: string; vehicle: string; plate: string; capabilities: string[] } | null;
  vehicle_lat: number | null; vehicle_lng: number | null; vehicle_heading: number | null; eta_min: number | null;
  can_cancel: boolean; cancel_is_free: boolean;
}
