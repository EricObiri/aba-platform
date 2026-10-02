import type { RideStatus } from "./types";

const TZ = "Africa/Accra";

export const cedis = (pesewas: number | null | undefined) =>
  pesewas == null ? "—" : `GH₵ ${(pesewas / 100).toLocaleString("en-GH", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;

export const time = (iso: string | null | undefined) =>
  iso ? new Date(iso).toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit", timeZone: TZ }) : "—";

export const dayTime = (iso: string | null | undefined) =>
  iso ? new Date(iso).toLocaleString("en-GB", { weekday: "short", day: "numeric", month: "short", hour: "2-digit", minute: "2-digit", timeZone: TZ }) : "—";

export const day = (iso: string | null | undefined) =>
  iso ? new Date(iso).toLocaleDateString("en-GB", { weekday: "short", day: "numeric", month: "short", timeZone: TZ }) : "—";

export function relative(iso: string): string {
  const mins = Math.round((new Date(iso).getTime() - Date.now()) / 60000);
  const abs = Math.abs(mins);
  const txt = abs < 60 ? `${abs} min` : abs < 48 * 60 ? `${Math.round(abs / 60)} h` : `${Math.round(abs / 1440)} days`;
  return mins >= 0 ? `in ${txt}` : `${txt} ago`;
}

export const STATUS_LABEL: Record<RideStatus, string> = {
  requested: "Pending review", needs_info: "Needs info", confirmed: "On the board", claimed: "Driver assigned",
  en_route: "Driver en route", arrived: "Driver arrived", onboard: "Rider onboard", completed: "Completed",
  cancelled: "Cancelled", late_cancel: "Late cancel", no_show: "No-show",
};

export const STATUS_TONE: Record<RideStatus, "neutral" | "accent" | "warn" | "good" | "bad" | "info"> = {
  requested: "warn", needs_info: "warn", confirmed: "accent", claimed: "info", en_route: "info", arrived: "info",
  onboard: "info", completed: "good", cancelled: "neutral", late_cancel: "bad", no_show: "bad",
};

/** <input type="datetime-local"> value (Accra time) ⇄ ISO with offset. Accra is UTC+0 all year. */
export const toLocalInput = (d: Date) => {
  const p = (n: number) => String(n).padStart(2, "0");
  return `${d.getUTCFullYear()}-${p(d.getUTCMonth() + 1)}-${p(d.getUTCDate())}T${p(d.getUTCHours())}:${p(d.getUTCMinutes())}`;
};
export const fromLocalInput = (v: string) => (v ? `${v}:00+00:00` : null);

export const ageFrom = (dob: string | null) => {
  if (!dob) return null;
  const b = new Date(dob), n = new Date();
  let a = n.getFullYear() - b.getFullYear();
  if (n < new Date(n.getFullYear(), b.getMonth(), b.getDate())) a--;
  return a;
};

export const ROLE_LABEL: Record<string, string> = {
  booking_agent: "Booking agent", dispatcher: "Dispatcher", billing_officer: "Billing officer", hr_officer: "HR officer",
  regional_admin: "Regional admin", principal: "Principal", super_admin: "Super admin",
};

export const fullDate = (iso: string | null | undefined) =>
  iso ? new Date(iso).toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric", timeZone: TZ }) : "—";
