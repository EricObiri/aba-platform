import type { ReactNode } from "react";
import { ApiError } from "../api";
import { STATUS_LABEL, STATUS_TONE, dayTime, relative, time } from "../format";
import { useOptionNames } from "../hooks";
import type { Ride, RideStatus } from "../types";

export function StatusPill({ status }: { status: RideStatus }) {
  return <span className={`pill t-${STATUS_TONE[status]}`}>{STATUS_LABEL[status]}</span>;
}

export function ErrorBanner({ error }: { error: unknown }) {
  if (!error) return null;
  const e = error instanceof ApiError ? error : null;
  const msg = e?.message ?? (error instanceof Error ? error.message : "Something went wrong.");
  const problems = e?.problems.filter((p) => p !== msg) ?? [];
  return (
    <div className="banner t-bad" role="alert">
      <strong>{msg}</strong>
      {problems.length > 0 && <ul>{problems.map((p) => <li key={p}>{p}</li>)}</ul>}
    </div>
  );
}

export function OptionChips({ codes }: { codes: string[] }) {
  const name = useOptionNames();
  if (!codes.length) return null;
  return <div className="chips">{codes.map((c) => <span key={c} className="chip static">{name(c)}</span>)}</div>;
}

export function RideCard({ ride, selected, onClick }: { ride: Ride; selected?: boolean; onClick: () => void }) {
  const name = useOptionNames();
  return (
    <button className={`ride${selected ? " sel" : ""}${ride.unclaimed_alert ? " alert" : ""}`} onClick={onClick}>
      <div className="top">
        <span className="when">{dayTime(ride.pickup_at)}</span>
        <StatusPill status={ride.status} />
      </div>
      <div><strong>{ride.rider.full_name}</strong>{ride.leg === "return" && <span className="muted"> · return</span>}</div>
      <div className="route">{ride.pickup_address} → {ride.dropoff_address}</div>
      <div className="row" style={{ justifyContent: "space-between", gap: 6 }}>
        <span className="muted" style={{ fontSize: 12 }}>
          {ride.mobility_options.map(name).join(", ") || "No mobility needs"}{ride.companion_name ? " · +1 companion" : ""}
        </span>
        <span className="mono muted">{ride.ref}</span>
      </div>
      {ride.unclaimed_alert && <span className="pill t-bad">Unclaimed · pickup {relative(ride.pickup_at)}</span>}
      {ride.driver && <span className="muted" style={{ fontSize: 12 }}>Driver: {ride.driver.full_name} · {ride.vehicle?.plate}</span>}
    </button>
  );
}

export function Modal({ title, children, onClose, width = 480 }: { title: string; children: ReactNode; onClose: () => void; width?: number }) {
  return (
    <>
      <div className="scrim" style={{ zIndex: 1150 }} onClick={onClose} />
      <div role="dialog" aria-modal="true" aria-label={title} className="card card-pad"
        style={{ position: "fixed", zIndex: 1151, top: "6vh", left: "50%", transform: "translateX(-50%)", width: `min(${width}px, calc(100vw - 32px))`, display: "grid", gap: 12, maxHeight: "88vh", overflowY: "auto" }}>
        <div className="row" style={{ justifyContent: "space-between" }}>
          <h2>{title}</h2>
          <button className="btn small" onClick={onClose}>Close</button>
        </div>
        {children}
      </div>
    </>
  );
}

export const When = ({ iso }: { iso: string | null }) => <span className="num">{time(iso)}</span>;
