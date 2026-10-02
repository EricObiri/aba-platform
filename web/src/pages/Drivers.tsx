import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, download } from "../api";
import { ErrorBanner } from "../components/bits";
import { fullDate } from "../format";
import { useCan } from "../hooks";
import type { Driver, Vehicle } from "../types";

const STATUS_TONE = { approved: "t-good", pending: "t-warn", suspended: "t-bad" } as const;

export default function Drivers() {
  const qc = useQueryClient();
  const can = useCan();
  const { data: drivers = [] } = useQuery({ queryKey: ["drivers"], queryFn: () => api.get<Driver[]>("/drivers") });
  const { data: vehicles = [] } = useQuery({ queryKey: ["vehicles"], queryFn: () => api.get<Vehicle[]>("/vehicles") });
  const act = useMutation({
    mutationFn: ({ id, what }: { id: string; what: "approve" | "suspend" }) => api.post<Driver>(`/drivers/${id}/${what}`),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["drivers"] }),
  });
  const pending = drivers.filter((d) => d.status === "pending");

  const today = new Date();
  const weekAgo = new Date(today.getTime() - 6 * 864e5);
  const iso = (d: Date) => d.toISOString().slice(0, 10);
  const [from, setFrom] = useState(iso(weekAgo));
  const [to, setTo] = useState(iso(today));
  const [dlErr, setDlErr] = useState<unknown>(null);

  return (
    <div className="page">
      <div className="page-head">
        <div><h1>Drivers & vehicles</h1>
          <p className="muted" style={{ margin: "2px 0 0" }}>{drivers.filter((d) => d.on_shift).length} on shift · {pending.length} waiting for document checks</p></div>
      </div>

      {pending.length > 0 && can("manageDrivers") && (
        <div className="banner t-warn">
          <strong>{pending.length} driver{pending.length > 1 ? "s" : ""} signed up and need an in-person document check</strong>
          <span>Approve only after you've seen their original licence and vehicle papers at the office.</span>
        </div>
      )}
      <ErrorBanner error={act.error} />

      <div className="tablewrap">
        <table>
          <thead><tr><th>Driver</th><th>Type</th><th>Status</th><th>Shift</th><th>Vehicle</th><th>Carries</th><th>Licence expiry</th><th>Documents checked</th><th></th></tr></thead>
          <tbody>
            {drivers.map((d) => (
              <tr key={d.id}>
                <td><strong>{d.full_name}</strong><div className="muted" style={{ fontSize: 12 }}>{d.phone}</div></td>
                <td>{d.contract_type === "employee" ? "Employee" : "Contractor"}</td>
                <td><span className={`pill ${STATUS_TONE[d.status]}`}>{d.status}</span></td>
                <td>{d.on_shift ? <span className="pill t-info">On shift</span> : <span className="muted">Off</span>}</td>
                <td>{d.vehicle ? <>{d.vehicle.plate}<div className="muted" style={{ fontSize: 12 }}>{d.vehicle.make_model}</div></> : "—"}</td>
                <td className="wrap">{d.vehicle?.capabilities.join(", ") || "Seated riders"}</td>
                <td className="num">{fullDate(d.licence_expiry)}</td>
                <td className="num">{d.documents_checked_at ? fullDate(d.documents_checked_at) : "—"}</td>
                <td>
                  {can("manageDrivers") && d.status !== "approved" && <button className="btn small primary" onClick={() => act.mutate({ id: d.id, what: "approve" })}>Approve</button>}
                  {can("manageDrivers") && d.status === "approved" && <button className="btn small danger" onClick={() => act.mutate({ id: d.id, what: "suspend" })}>Suspend</button>}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <h2>Vehicles</h2>
      <div className="tablewrap">
        <table>
          <thead><tr><th>Plate</th><th>Vehicle</th><th>Owner</th><th>Carries</th><th>Seats</th><th>Tracker</th></tr></thead>
          <tbody>
            {vehicles.map((v) => (
              <tr key={v.id}>
                <td className="mono">{v.plate}</td><td>{v.make_model}</td><td>{v.owner_type}</td>
                <td>{v.capabilities.join(", ") || "Seated riders"}</td><td className="num">{v.seats}</td>
                <td className="muted">{v.tracker_device_id ?? "Not fitted yet"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      <div className="card card-pad section">
        <h2>Shift hours export</h2>
        <p className="muted" style={{ margin: 0 }}>Driver hours from going online to going offline, for payroll until the HR and payroll module arrives.</p>
        <div className="row">
          <label className="field"><span>From</span><input id="shift-from" className="input" type="date" value={from} onChange={(e) => setFrom(e.target.value)} /></label>
          <label className="field"><span>To</span><input id="shift-to" className="input" type="date" value={to} onChange={(e) => setTo(e.target.value)} /></label>
          <button className="btn" onClick={() => { setDlErr(null); download(`/shifts/export.csv?start=${from}&end=${to}`, `aba-shifts-${from}-to-${to}.csv`).catch(setDlErr); }}>Download CSV</button>
        </div>
        <ErrorBanner error={dlErr} />
      </div>
    </div>
  );
}
