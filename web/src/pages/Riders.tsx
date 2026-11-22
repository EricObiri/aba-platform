import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { MapContainer, Marker, TileLayer, useMapEvents } from "react-leaflet";
import L from "leaflet";
import { Link, useSearchParams } from "react-router-dom";
import { api } from "../api";
import { ErrorBanner, Modal } from "../components/bits";
import { ageFrom } from "../format";
import { useCan, useOptionNames, useOptions, useRegions } from "../hooks";
import type { Rider } from "../types";

const TILE_URL = import.meta.env.VITE_TILE_URL || "https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png";
const pin = L.divIcon({ className: "", html: '<div style="width:16px;height:16px;border-radius:50%;background:#0d6a50;border:3px solid #fff;box-shadow:0 1px 4px rgb(0 0 0/.4)"></div>', iconSize: [16, 16], iconAnchor: [8, 8] });

export default function Riders() {
  const [params, setParams] = useSearchParams();
  const [filter, setFilter] = useState("");
  const name = useOptionNames();
  const can = useCan();
  const { data: riders = [], isLoading } = useQuery({ queryKey: ["riders"], queryFn: () => api.get<Rider[]>("/riders") });
  const f = filter.trim().toLowerCase();
  const shown = f ? riders.filter((r) => `${r.full_name} ${r.phone} ${r.nhis_number} ${r.caregivers.map((c) => c.phone).join(" ")}`.toLowerCase().includes(f)) : riders;

  return (
    <div className="page">
      <div className="page-head">
        <div><h1>Riders</h1><p className="muted" style={{ margin: "2px 0 0" }}>{riders.length} registered</p></div>
        <div className="row">
          <input id="rider-filter" className="input" style={{ width: 260 }} placeholder="Filter by name, phone or NHIS" value={filter} onChange={(e) => setFilter(e.target.value)} />
          {can("book") && <button className="btn primary" onClick={() => setParams({ new: "1" })}>Register rider</button>}
        </div>
      </div>
      <div className="tablewrap">
        <table>
          <thead><tr><th>Name</th><th>Age</th><th>NHIS</th><th>Phone</th><th>Caregiver</th><th>Standing needs</th><th>Status</th><th></th></tr></thead>
          <tbody>
            {isLoading && <tr><td colSpan={8} className="muted">Loading…</td></tr>}
            {shown.map((r) => {
              const cg = r.caregivers[0];
              return (
                <tr key={r.id}>
                  <td><strong>{r.full_name}</strong><div className="muted" style={{ fontSize: 12 }}>{r.home_digital_address ?? r.home_address}</div></td>
                  <td className="num">{ageFrom(r.date_of_birth) ?? "—"}</td>
                  <td><span className="mono">{r.nhis_number}</span><NhisCheck rider={r} edit={can("book")} /></td>
                  <td>{r.phone}</td>
                  <td>{cg ? <>{cg.name}{cg.handles_booking ? <span className="pill t-accent" style={{ marginLeft: 6 }}>Books</span> : null}</> : "—"}</td>
                  <td className="wrap">{r.standing_options.map(name).join(", ") || "—"}</td>
                  <td><span className={`pill ${r.status === "active" ? "t-good" : "t-warn"}`}>{r.status.replace("_", " ")}</span></td>
                  <td><Link className="btn small" to={`/book?rider=${r.id}`}>Book</Link></td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
      {params.get("new") && <NewRider onClose={() => setParams({})} />}
    </div>
  );
}

/** NHIS card status. Staff tick it once they've seen the card (or confirmed the number with NHIA). */
function NhisCheck({ rider, edit }: { rider: Rider; edit: boolean }) {
  const qc = useQueryClient();
  const verify = useMutation({
    mutationFn: (verified: boolean) => api.post<Rider>(`/riders/${rider.id}/verify-nhis?verified=${verified}`),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["riders"] }),
  });
  if (rider.nhis_verified_at) {
    return (
      <div className="nhis ok" title={`Checked ${new Date(rider.nhis_verified_at).toLocaleDateString("en-GB")}`}>
        Verified{edit && <button className="linkish" disabled={verify.isPending} onClick={() => verify.mutate(false)}>Undo</button>}
      </div>
    );
  }
  return (
    <div className="nhis">
      Not verified{edit && <button className="btn small" disabled={verify.isPending} onClick={() => verify.mutate(true)}>Mark verified</button>}
    </div>
  );
}

function PinPicker({ value, onChange }: { value: [number, number] | null; onChange: (v: [number, number]) => void }) {
  function Clicks() { useMapEvents({ click: (e) => onChange([e.latlng.lat, e.latlng.lng]) }); return null; }
  return (
    <div style={{ height: 220, borderRadius: 6, overflow: "hidden", border: "1px solid var(--line)" }}>
      <MapContainer center={value ?? [5.59, -0.2]} zoom={12} style={{ height: "100%" }}>
        <TileLayer url={TILE_URL} attribution="&copy; OpenStreetMap contributors" />
        <Clicks />
        {value && <Marker position={value} icon={pin} />}
      </MapContainer>
    </div>
  );
}

function NewRider({ onClose }: { onClose: () => void }) {
  const qc = useQueryClient();
  const { data: regions = [] } = useRegions();
  const { data: options = [] } = useOptions();
  const [f, setF] = useState({ first_name: "", last_name: "", nhis_number: "", phone: "", date_of_birth: "", gender: "",
    home_address: "", home_digital_address: "", weight_kg: "", notes: "" });
  const [where, setWhere] = useState<[number, number] | null>(null);
  const [opts, setOpts] = useState<string[]>([]);
  const [cg, setCg] = useState({ name: "", phone: "", relationship_to_rider: "", handles_booking: true });
  const set = (k: keyof typeof f) => (e: React.ChangeEvent<HTMLInputElement | HTMLTextAreaElement>) => setF({ ...f, [k]: e.target.value });
  const save = useMutation({
    mutationFn: () => api.post<Rider>("/riders", {
      ...f, region_id: regions[0]?.id, home_lat: where?.[0], home_lng: where?.[1], standing_options: opts,
      date_of_birth: f.date_of_birth || null, gender: f.gender || null, home_digital_address: f.home_digital_address || null,
      weight_kg: f.weight_kg ? Number(f.weight_kg) : null, notes: f.notes || null,
      caregivers: cg.name && cg.phone ? [cg] : [],
    }),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ["riders"] }); onClose(); },
  });
  return (
    <Modal title="Register a rider" onClose={onClose} width={720}>
      <form className="section" onSubmit={(e) => { e.preventDefault(); save.mutate(); }}>
        <div className="grid2">
          <label className="field"><span>First name</span><input id="r-first" className="input" value={f.first_name} onChange={set("first_name")} required /></label>
          <label className="field"><span>Last name</span><input id="r-last" className="input" value={f.last_name} onChange={set("last_name")} required /></label>
          <label className="field"><span>NHIS number</span><input id="r-nhis" className="input mono" value={f.nhis_number} onChange={set("nhis_number")} required /></label>
          <label className="field"><span>Phone</span><input id="r-phone" className="input" value={f.phone} onChange={set("phone")} required /></label>
          <label className="field"><span>Date of birth</span><input id="r-dob" className="input" type="date" value={f.date_of_birth} onChange={set("date_of_birth")} /></label>
          <label className="field"><span>Weight (kg, for stretchers)</span><input id="r-weight" className="input" inputMode="numeric" value={f.weight_kg} onChange={set("weight_kg")} /></label>
          <label className="field"><span>Home address</span><input id="r-addr" className="input" value={f.home_address} onChange={set("home_address")} required /></label>
          <label className="field"><span>GhanaPostGPS address</span><input id="r-gps" className="input mono" placeholder="GA-183-8164" value={f.home_digital_address} onChange={set("home_digital_address")} /></label>
        </div>
        <div className="field"><span className="muted" style={{ fontSize: 12 }}>Tap the map to pin the home pickup point{where ? ` (${where[0].toFixed(5)}, ${where[1].toFixed(5)})` : ""}</span><PinPicker value={where} onChange={setWhere} /></div>
        <div className="section" style={{ gap: 6 }}>
          <span className="label">Standing needs</span>
          <div className="chips">{options.filter((o) => o.active).map((o) => (
            <button type="button" key={o.code} className={`chip${opts.includes(o.code) ? " on" : ""}`} onClick={() => setOpts(opts.includes(o.code) ? opts.filter((x) => x !== o.code) : [...opts, o.code])}>{o.name}</button>
          ))}</div>
        </div>
        <div className="divider" />
        <span className="label">Caregiver (required if the rider can't book for themselves)</span>
        <div className="grid3">
          <label className="field"><span>Name</span><input id="cg-name" className="input" value={cg.name} onChange={(e) => setCg({ ...cg, name: e.target.value })} /></label>
          <label className="field"><span>Phone</span><input id="cg-phone" className="input" value={cg.phone} onChange={(e) => setCg({ ...cg, phone: e.target.value })} /></label>
          <label className="field"><span>Relationship</span><input id="cg-rel" className="input" value={cg.relationship_to_rider} onChange={(e) => setCg({ ...cg, relationship_to_rider: e.target.value })} /></label>
        </div>
        <label className="check"><input id="cg-books" type="checkbox" checked={cg.handles_booking} onChange={(e) => setCg({ ...cg, handles_booking: e.target.checked })} /> Caregiver handles booking and receives codes and messages</label>
        <ErrorBanner error={save.error} />
        <div className="actions"><button className="btn primary" disabled={save.isPending || !where}>{where ? "Save rider" : "Pin the home on the map"}</button></div>
      </form>
    </Modal>
  );
}
