import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../api";
import { ErrorBanner } from "../components/bits";
import { cedis, fullDate } from "../format";
import { useCan, useOptions, useRegions } from "../hooks";
import type { MobilityOption, RateCard } from "../types";

const RULES: { key: string; label: string; unit?: string; kind?: "time" }[] = [
  { key: "min_lead_hours", label: "Minimum notice before pickup", unit: "hours" },
  { key: "max_days_ahead", label: "Furthest ahead, single ride", unit: "days" },
  { key: "max_days_ahead_recurring", label: "Furthest ahead, recurring rides", unit: "days" },
  { key: "operating_start", label: "Pickups from", kind: "time" },
  { key: "operating_end", label: "Pickups until", kind: "time" },
  { key: "free_cancel_hours", label: "Free cancellation up to", unit: "hours before pickup" },
  { key: "unclaimed_alert_hours", label: "Alert staff if unclaimed", unit: "hours before pickup" },
  { key: "unclaimed_short_notice_minutes", label: "Short-notice rides: alert after", unit: "minutes unclaimed" },
  { key: "busy_driver_claim_minutes", label: "Busy drivers can claim when drop-off is within", unit: "minutes" },
  { key: "pickup_code_max_attempts", label: "Wrong pickup codes allowed", unit: "tries" },
];

export default function Settings() {
  const can = useCan();
  const edit = can("settings");
  return (
    <div className="page">
      <div className="page-head"><div><h1>Settings</h1>
        <p className="muted" style={{ margin: "2px 0 0" }}>{edit ? "Changes apply to new bookings straight away." : "Only a super admin can change these."}</p></div></div>
      <RiderDemo edit={edit} />
      <Rules edit={edit} />
      <RateCards edit={can("price")} />
      <Options edit={edit} />
    </div>
  );
}

function Rules({ edit }: { edit: boolean }) {
  const qc = useQueryClient();
  const { data } = useQuery({ queryKey: ["settings"], queryFn: () => api.get<Record<string, number | string>>("/settings") });
  const [draft, setDraft] = useState<Record<string, string>>({});
  const save = useMutation({
    mutationFn: async () => {
      for (const [k, v] of Object.entries(draft)) {
        const kind = RULES.find((r) => r.key === k)?.kind;
        await api.put(`/settings/${k}`, { value: kind === "time" ? v : Number(v) });
      }
    },
    onSuccess: () => { setDraft({}); qc.invalidateQueries({ queryKey: ["settings"] }); },
  });
  if (!data) return null;
  return (
    <form className="card card-pad section" onSubmit={(e) => { e.preventDefault(); save.mutate(); }}>
      <h2>Booking and dispatch rules</h2>
      <div className="grid2">
        {RULES.map((r) => (
          <label key={r.key} className="field">
            <span>{r.label}{r.unit ? ` (${r.unit})` : ""}</span>
            <input id={`set-${r.key}`} className="input num" type={r.kind === "time" ? "time" : "number"} disabled={!edit}
              value={draft[r.key] ?? String(data[r.key])} onChange={(e) => setDraft({ ...draft, [r.key]: e.target.value })} />
          </label>
        ))}
      </div>
      <ErrorBanner error={save.error} />
      {edit && <div className="actions"><button className="btn primary" disabled={!Object.keys(draft).length || save.isPending}>Save rules</button></div>}
    </form>
  );
}

function RateCards({ edit }: { edit: boolean }) {
  const qc = useQueryClient();
  const { data: cards = [] } = useQuery({ queryKey: ["rate-cards"], queryFn: () => api.get<RateCard[]>("/rate-cards") });
  const { data: regions = [] } = useRegions();
  const { data: options = [] } = useOptions();
  const current = cards[0];
  const [open, setOpen] = useState(false);
  const [f, setF] = useState<Record<string, string>>({});
  const val = (k: string, fallback?: number) => f[k] ?? (fallback != null ? (fallback / 100).toFixed(2) : "");
  const pes = (k: string, fallback?: number) => Math.round(parseFloat(val(k, fallback)) * 100);
  const capOptions = options.filter((o) => o.requires_capability);
  const save = useMutation({
    mutationFn: () => api.post("/rate-cards", {
      region_id: current?.region_id ?? regions[0]?.id, name: f.name || "New rates",
      effective_from: f.effective_from ? `${f.effective_from}T00:00:00+00:00` : new Date().toISOString(),
      base_fare: pes("base_fare", current?.base_fare), per_km: pes("per_km", current?.per_km),
      per_minute: pes("per_minute", current?.per_minute), minimum_fare: pes("minimum_fare", current?.minimum_fare),
      waiting_per_minute: pes("waiting_per_minute", current?.waiting_per_minute),
      waiting_grace_minutes: current?.waiting_grace_minutes ?? 10,
      surcharges: Object.fromEntries(capOptions.map((o) => [o.code, pes(`s_${o.code}`, current?.surcharges[o.code] ?? 0)])),
    }),
    onSuccess: () => { setOpen(false); setF({}); qc.invalidateQueries({ queryKey: ["rate-cards"] }); },
  });
  return (
    <div className="card card-pad section">
      <div className="row" style={{ justifyContent: "space-between", alignItems: "center" }}>
        <h2>Fares</h2>
        {edit && !open && <button className="btn" onClick={() => setOpen(true)}>New rate card</button>}
      </div>
      <p className="muted" style={{ margin: 0 }}>Rate cards are never edited in place. A new card takes effect from its date, and rides already confirmed keep their price.</p>
      <div className="tablewrap">
        <table>
          <thead><tr><th>Card</th><th>From</th><th>Base</th><th>Per km</th><th>Per minute</th><th>Minimum</th><th>Surcharges</th></tr></thead>
          <tbody>{cards.map((c, i) => (
            <tr key={c.id}>
              <td><strong>{c.name}</strong>{i === 0 && <span className="pill t-good" style={{ marginLeft: 6 }}>Current</span>}</td>
              <td>{fullDate(c.effective_from)}</td><td className="num">{cedis(c.base_fare)}</td><td className="num">{cedis(c.per_km)}</td>
              <td className="num">{cedis(c.per_minute)}</td><td className="num">{cedis(c.minimum_fare)}</td>
              <td className="wrap">{Object.entries(c.surcharges).map(([k, v]) => `${options.find((o) => o.code === k)?.name ?? k} ${cedis(v)}`).join(" · ")}</td>
            </tr>))}</tbody>
        </table>
      </div>
      {open && (
        <form className="section" onSubmit={(e) => { e.preventDefault(); save.mutate(); }}>
          <div className="grid3">
            <label className="field"><span>Name</span><input id="rc-name" className="input" value={f.name ?? ""} onChange={(e) => setF({ ...f, name: e.target.value })} placeholder="e.g. Government programme 2027" required /></label>
            <label className="field"><span>Takes effect</span><input id="rc-from" className="input" type="date" value={f.effective_from ?? ""} onChange={(e) => setF({ ...f, effective_from: e.target.value })} required /></label>
            {([["base_fare", "Base fare"], ["per_km", "Per km"], ["per_minute", "Per minute"], ["minimum_fare", "Minimum fare"], ["waiting_per_minute", "Waiting, per minute"]] as const).map(([k, l]) => (
              <label key={k} className="field"><span>{l} (GH₵)</span><input id={`rc-${k}`} className="input num" inputMode="decimal" value={val(k, current?.[k])} onChange={(e) => setF({ ...f, [k]: e.target.value })} /></label>
            ))}
            {capOptions.map((o) => (
              <label key={o.code} className="field"><span>{o.name} surcharge (GH₵)</span><input id={`rc-s-${o.code}`} className="input num" inputMode="decimal" value={val(`s_${o.code}`, current?.surcharges[o.code] ?? 0)} onChange={(e) => setF({ ...f, [`s_${o.code}`]: e.target.value })} /></label>
            ))}
          </div>
          <ErrorBanner error={save.error} />
          <div className="actions"><button className="btn primary" disabled={save.isPending}>Save rate card</button><button type="button" className="btn" onClick={() => setOpen(false)}>Cancel</button></div>
        </form>
      )}
    </div>
  );
}

function Options({ edit }: { edit: boolean }) {
  const qc = useQueryClient();
  const { data: options = [] } = useOptions();
  const [name, setName] = useState("");
  const [cap, setCap] = useState("");
  const add = useMutation({
    mutationFn: () => api.post<MobilityOption>("/mobility-options", {
      code: name.trim().toLowerCase().replace(/[^a-z0-9]+/g, "_").replace(/^_|_$/g, ""), name: name.trim(),
      requires_capability: cap || null, sort_order: options.length,
    }),
    onSuccess: () => { setName(""); setCap(""); qc.invalidateQueries({ queryKey: ["options"] }); },
  });
  const toggle = useMutation({
    mutationFn: (o: MobilityOption) => api.put(`/mobility-options/${o.code}`, { ...o, active: !o.active }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["options"] }),
  });
  return (
    <div className="card card-pad section">
      <h2>Mobility options</h2>
      <p className="muted" style={{ margin: 0 }}>Options that need special equipment only go to drivers whose vehicle has it.</p>
      <div className="tablewrap">
        <table>
          <thead><tr><th>Option</th><th>Needs vehicle with</th><th>Status</th><th></th></tr></thead>
          <tbody>{options.map((o) => (
            <tr key={o.code}><td>{o.name}</td><td>{o.requires_capability ?? "Any vehicle"}</td>
              <td><span className={`pill ${o.active ? "t-good" : "t-neutral"}`}>{o.active ? "Offered" : "Hidden"}</span></td>
              <td>{edit && <button className="btn small" onClick={() => toggle.mutate(o)}>{o.active ? "Hide" : "Offer again"}</button>}</td></tr>
          ))}</tbody>
        </table>
      </div>
      {edit && (
        <form className="row" onSubmit={(e) => { e.preventDefault(); if (name.trim()) add.mutate(); }}>
          <label className="field"><span>New option</span><input id="opt-name" className="input" value={name} onChange={(e) => setName(e.target.value)} placeholder="e.g. Bariatric chair" /></label>
          <label className="field"><span>Needs vehicle with</span>
            <select id="opt-cap" className="input" value={cap} onChange={(e) => setCap(e.target.value)}>
              <option value="">Any vehicle</option><option value="wheelchair">Wheelchair ramp or lift</option><option value="stretcher">Stretcher</option><option value="oxygen">Oxygen</option>
            </select></label>
          <button className="btn" disabled={!name.trim() || add.isPending}>Add option</button>
        </form>
      )}
      <ErrorBanner error={add.error || toggle.error} />
    </div>
  );
}

/** Staging only: makes rider-app requests confirm and dispatch themselves, for walkthroughs. */
function RiderDemo({ edit }: { edit: boolean }) {
  const qc = useQueryClient();
  const { data } = useQuery({ queryKey: ["settings"], queryFn: () => api.get<Record<string, number | string | boolean>>("/settings") });
  const save = useMutation({
    mutationFn: (on: boolean) => api.put("/settings/demo_auto_dispatch", { value: on }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["settings"] }),
  });
  if (!data) return null;
  const on = !!data.demo_auto_dispatch;
  return (
    <div className="card card-pad section">
      <div className="row" style={{ justifyContent: "space-between", flexWrap: "wrap", gap: 12 }}>
        <div>
          <h2>Rider app demo</h2>
          <p className="muted" style={{ margin: "4px 0 0", maxWidth: 640 }}>
            {on
              ? "On: rider-app requests are confirmed and given to the nearest suitable driver straight away, and riders can ask for a ride now. Turn this off before real riders use the app."
              : "Off: rider-app requests wait in the Dispatch queue for staff to confirm, like phone bookings."}
          </p>
        </div>
        <label className="check" style={{ fontWeight: 600 }}>
          <input id="set-demo" type="checkbox" checked={on} disabled={!edit || save.isPending} onChange={(e) => save.mutate(e.target.checked)} />
          Auto-dispatch rider requests
        </label>
      </div>
      <ErrorBanner error={save.error} />
    </div>
  );
}
