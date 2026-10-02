import { useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { useSearchParams } from "react-router-dom";
import { api } from "../api";
import { RideCard } from "../components/bits";
import FleetMap, { STATE_COLOR, STATE_LABEL } from "../components/FleetMap";
import RideDrawer from "../components/RideDrawer";
import { useSummary } from "../hooks";
import type { Ride, VehiclePosition } from "../types";

const TABS = [
  { key: "pending", label: "Pending", count: "pending" },
  { key: "needs_info", label: "Needs info", count: "needs_info" },
  { key: "confirmed", label: "On the board", count: "confirmed_unclaimed" },
  { key: "today", label: "Today", count: "today_total" },
  { key: "in_progress", label: "In progress", count: "in_progress" },
  { key: "exceptions", label: "Exceptions", count: "unclaimed_alerts" },
] as const;

export default function Dispatch() {
  const [params, setParams] = useSearchParams();
  const view = params.get("view") ?? "pending";
  const rideId = params.get("ride");
  const { data: s } = useSummary();
  const { data: rides = [], isLoading } = useQuery({
    queryKey: ["rides", view], queryFn: () => api.get<Ride[]>(`/rides?view=${view}`), refetchInterval: 15_000,
  });
  const { data: today = [] } = useQuery({ queryKey: ["rides", "today"], queryFn: () => api.get<Ride[]>("/rides?view=today"), refetchInterval: 30_000 });
  const { data: vehicles = [] } = useQuery({
    queryKey: ["positions"], queryFn: () => api.get<VehiclePosition[]>("/fleet/positions"), refetchInterval: 5_000,
  });
  const [hover, setHover] = useState<Ride | null>(null);
  const selected = useMemo(() => rides.find((r) => r.id === rideId) ?? hover, [rides, rideId, hover]);
  const pins = useMemo(() => today.filter((r) => ["confirmed", "claimed", "en_route", "arrived"].includes(r.status)), [today]);

  const set = (k: string, v: string | null) => {
    const p = new URLSearchParams(params);
    v == null ? p.delete(k) : p.set(k, v);
    setParams(p, { replace: k === "view" });
  };

  return (
    <div className="page">
      <div className="page-head">
        <div>
          <h1>Dispatch · Greater Accra</h1>
          <p className="muted" style={{ margin: "2px 0 0" }}>{s ? `${s.drivers_on_shift} drivers on shift, ${s.drivers_idle} idle` : " "}</p>
        </div>
      </div>

      <div className="stats">
        <Stat label="Pending review" n={s?.pending} onClick={() => set("view", "pending")} />
        <Stat label="Needs info" n={s?.needs_info} onClick={() => set("view", "needs_info")} />
        <Stat label="On the board" n={s?.confirmed_unclaimed} onClick={() => set("view", "confirmed")} />
        <Stat label="Unclaimed alerts" n={s?.unclaimed_alerts} alert={!!s?.unclaimed_alerts} onClick={() => set("view", "exceptions")} />
        <Stat label="In progress" n={s?.in_progress} onClick={() => set("view", "in_progress")} />
        <Stat label="Completed today" n={s ? `${s.today_completed} / ${s.today_total}` : undefined} onClick={() => set("view", "today")} />
      </div>

      <div className="dispatch">
        <div className="mapwrap">
          <FleetMap vehicles={vehicles} pickups={pins} selected={selected ?? null} onSelectRide={(r) => set("ride", r.id)} />
          <div className="legend" aria-label="Map key">
            {(["idle", "to_pickup", "with_rider", "offline"] as const).map((k) => (
              <span key={k}><i style={{ background: STATE_COLOR[k] }} />{STATE_LABEL[k]}</span>
            ))}
            <span><i style={{ borderRadius: 0, transform: "rotate(45deg) scale(.8)", border: "2px solid #5a6862", background: "transparent" }} />Today's pickup</span>
          </div>
        </div>

        <div className="queue card" style={{ padding: "0 12px" }}>
          <div className="tabs" role="tablist">
            {TABS.map((t) => (
              <button key={t.key} role="tab" aria-selected={view === t.key} className={`tab${view === t.key ? " on" : ""}`} onClick={() => set("view", t.key)}>
                {t.label}{s && <span className="n">{s[t.count]}</span>}
              </button>
            ))}
          </div>
          <div className="list" onMouseLeave={() => setHover(null)}>
            {isLoading && <p className="muted">Loading rides…</p>}
            {!isLoading && rides.length === 0 && <div className="empty">{EMPTY[view] ?? "No rides here."}</div>}
            {rides.map((r) => (
              <div key={r.id} onMouseEnter={() => setHover(r)}>
                <RideCard ride={r} selected={r.id === rideId} onClick={() => set("ride", r.id)} />
              </div>
            ))}
          </div>
        </div>
      </div>

      {rideId && <RideDrawer rideId={rideId} onClose={() => set("ride", null)} onOpen={(id) => set("ride", id)} />}
    </div>
  );
}

const EMPTY: Record<string, string> = {
  pending: "No bookings waiting for review.",
  needs_info: "No rides waiting on answers from riders.",
  confirmed: "Nothing on the board. Confirmed rides appear here until a driver claims them.",
  exceptions: "No unclaimed rides need attention.",
  in_progress: "No rides are under way right now.",
  today: "No rides today.",
};

function Stat({ label, n, alert, onClick }: { label: string; n?: number | string; alert?: boolean; onClick: () => void }) {
  return (
    <button className={`stat${alert ? " alert" : ""}`} onClick={onClick}>
      <span className="label">{label}</span>
      <b>{n ?? "–"}</b>
    </button>
  );
}
