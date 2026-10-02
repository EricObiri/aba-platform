import { Fragment, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api } from "../api";
import { ageFrom, cedis, dayTime, relative, time } from "../format";
import { useCan, useOptionNames } from "../hooks";
import type { EligibleDriver, RideDetail } from "../types";
import { ErrorBanner, Modal, OptionChips, StatusPill } from "./bits";

type Panel = null | "info" | "message" | "cancel" | "assign" | "release" | "fare";

export default function RideDrawer({ rideId, onClose, onOpen }: {
  rideId: string; onClose: () => void; onOpen: (id: string) => void;
}) {
  const qc = useQueryClient();
  const can = useCan();
  const optName = useOptionNames();
  const [panel, setPanel] = useState<Panel>(null);
  const [codes, setCodes] = useState<Record<string, string> | null>(null);
  const { data: ride, error, isLoading } = useQuery({
    queryKey: ["ride", rideId], queryFn: () => api.get<RideDetail>(`/rides/${rideId}`), refetchInterval: 15_000,
  });

  const refresh = (d?: RideDetail) => {
    if (d) qc.setQueryData(["ride", rideId], d);
    qc.invalidateQueries({ queryKey: ["rides"] });
    qc.invalidateQueries({ queryKey: ["summary"] });
    qc.invalidateQueries({ queryKey: ["ride", rideId] });
  };
  const act = useMutation({
    mutationFn: ({ path, body }: { path: string; body?: unknown }) => api.post<RideDetail>(`/rides/${rideId}/${path}`, body),
    onSuccess: (d) => { setPanel(null); refresh(d); },
  });
  const confirm = useMutation({
    mutationFn: () => api.post<{ codes: Record<string, string> }>(`/rides/${rideId}/confirm`),
    onSuccess: (d) => { setCodes(d.codes); refresh(); },
  });
  const reissue = useMutation({
    mutationFn: () => api.post<{ ref: string; code: string }>(`/rides/${rideId}/reissue-code`),
    onSuccess: (d) => { setCodes({ [d.ref]: d.code }); refresh(); },
  });

  const s = ride?.status;
  const open = s && !["completed", "cancelled", "late_cancel", "no_show"].includes(s);
  const age = ride ? ageFrom(ride.rider.date_of_birth) : null;
  const caregiver = ride?.rider.caregivers.find((c) => c.handles_booking);

  return (
    <>
      <div className="scrim" onClick={onClose} />
      <aside className="drawer" aria-label="Ride details">
        <div className="drawer-head">
          <div className="row" style={{ justifyContent: "space-between", alignItems: "center" }}>
            <span className="mono muted">{ride?.ref ?? "…"}{ride?.leg === "return" ? " · return leg" : ""}</span>
            <button className="btn small" onClick={onClose}>Close</button>
          </div>
          {ride && (
            <>
              <div className="row" style={{ justifyContent: "space-between", alignItems: "center" }}>
                <h2>{ride.rider.full_name}</h2>
                <StatusPill status={ride.status} />
              </div>
              <div className="muted">Pickup {dayTime(ride.pickup_at)} ({relative(ride.pickup_at)})</div>
              {ride.unclaimed_alert && <div className="banner t-bad">No driver has claimed this ride. Assign one by hand or check the board.</div>}
            </>
          )}
        </div>

        <div className="drawer-body">
          {isLoading && <p className="muted">Loading…</p>}
          <ErrorBanner error={error || act.error || confirm.error || reissue.error} />
          {codes && (
            <div className="banner t-accent">
              <strong>Pickup codes sent by SMS.</strong>
              <span>Read them out only if the rider or caregiver asks on the phone. They won't be shown again.</span>
              <div className="codes">{Object.entries(codes).map(([ref, c]) => <div key={ref}><div className="mono muted">{ref}</div><b>{c}</b></div>)}</div>
            </div>
          )}

          {ride && open && (
            <div className="actions">
              {(s === "requested" || s === "needs_info") && can("dispatch") && (
                <button className="btn primary" disabled={confirm.isPending} onClick={() => confirm.mutate()}>
                  {ride.other_legs.length ? "Confirm both legs" : "Confirm ride"}
                </button>
              )}
              {s === "requested" && can("book") && <button className="btn" onClick={() => setPanel("info")}>Ask for info</button>}
              {s === "needs_info" && can("book") && <button className="btn" onClick={() => act.mutate({ path: "info-received" })}>Info received</button>}
              {s === "confirmed" && can("dispatch") && <button className="btn primary" onClick={() => setPanel("assign")}>Assign driver</button>}
              {(s === "claimed" || s === "en_route") && can("dispatch") && <button className="btn" onClick={() => setPanel("release")}>Release driver</button>}
              {["confirmed", "claimed", "en_route", "arrived"].includes(s!) && can("dispatch") && (
                <button className="btn" disabled={reissue.isPending} onClick={() => reissue.mutate()}>Send new code</button>
              )}
              {can("book") && <button className="btn" onClick={() => setPanel("message")}>Message</button>}
              {s !== "onboard" && can("book") && <button className="btn danger" onClick={() => setPanel("cancel")}>Cancel</button>}
            </div>
          )}

          {ride && panel === "info" && (
            <TextForm label="What do you need to know? This is sent by SMS." placeholder="e.g. How much does Ama weigh, for the stretcher?"
              submit="Send question" busy={act.isPending} onCancel={() => setPanel(null)}
              onSubmit={(question) => act.mutate({ path: "request-info", body: { question } })} />
          )}
          {ride && panel === "message" && <MessageForm busy={act.isPending} onCancel={() => setPanel(null)}
            onSubmit={(body, channel) => act.mutate({ path: "messages", body: { body, channel } })} />}
          {ride && panel === "cancel" && <CancelForm hasReturn={ride.other_legs.length > 0} pickupAt={ride.pickup_at} busy={act.isPending}
            onCancel={() => setPanel(null)} onSubmit={(reason, whole) => act.mutate({ path: "cancel", body: { reason, whole_booking: whole } })} />}
          {ride && panel === "release" && (
            <TextForm label="Why is the driver being released? The ride goes back on the board." placeholder="e.g. Vehicle broke down"
              submit="Release driver" busy={act.isPending} onCancel={() => setPanel(null)}
              onSubmit={(reason) => act.mutate({ path: "release", body: { reason } })} />
          )}
          {ride && panel === "fare" && <FareForm current={ride.final_fare} busy={act.isPending} onCancel={() => setPanel(null)}
            onSubmit={(amount, reason) => act.mutate({ path: "fare-override", body: { amount, reason } })} />}
          {ride && panel === "assign" && <AssignModal rideId={rideId} onClose={() => setPanel(null)} onDone={(d) => { setPanel(null); refresh(d); }} />}

          {ride && (
            <>
              <section className="card card-pad section">
                <h3>Trip</h3>
                <dl className="kv">
                  <dt>Pickup</dt><dd>{ride.pickup_address}</dd>
                  <dt>Destination</dt><dd>{ride.dropoff_address}</dd>
                  <dt>Pickup time</dt><dd>{dayTime(ride.pickup_at)}</dd>
                  {ride.appointment_at && <><dt>Appointment</dt><dd>{time(ride.appointment_at)}</dd></>}
                  <dt>Mobility</dt><dd>{ride.mobility_options.length ? <OptionChips codes={ride.mobility_options} /> : "None"}</dd>
                  <dt>Companion</dt><dd>{ride.companion_name ? `${ride.companion_name}${ride.companion_relationship ? ` (${ride.companion_relationship})` : ""}` : "None"}</dd>
                  {ride.notes_for_driver && <><dt>Driver notes</dt><dd>{ride.notes_for_driver}</dd></>}
                  <dt>Booked via</dt><dd>{ride.booked_via === "phone" ? "Phone call" : "Rider app"}</dd>
                </dl>
                {ride.other_legs.map((o) => (
                  <button key={o.id} className="result" onClick={() => onOpen(o.id)}>
                    <span className="row" style={{ justifyContent: "space-between" }}>
                      <strong>{o.leg === "return" ? "Return leg" : "Outbound leg"} · {dayTime(o.pickup_at)}</strong>
                      <StatusPill status={o.status} />
                    </span>
                    <span className="muted">{o.ref}{o.driver ? ` · ${o.driver.full_name}` : ""}</span>
                  </button>
                ))}
              </section>

              <section className="card card-pad section">
                <h3>Rider</h3>
                <dl className="kv">
                  <dt>NHIS number</dt><dd className="mono">{ride.rider.nhis_number}</dd>
                  <dt>Phone</dt><dd>{ride.rider.phone}</dd>
                  {caregiver && <><dt>Caregiver</dt><dd>{caregiver.name} ({caregiver.relationship_to_rider}) · {caregiver.phone}<br /><span className="muted">Receives messages and codes</span></dd></>}
                  {age != null && <><dt>Age</dt><dd>{age}</dd></>}
                </dl>
              </section>

              <section className="card card-pad section">
                <div className="row" style={{ justifyContent: "space-between", alignItems: "center" }}>
                  <h3>Fare</h3>
                  {open && can("dispatch") && <button className="btn small" onClick={() => setPanel("fare")}>Change fare</button>}
                </div>
                <div className="quote"><span>{ride.fare_override != null ? "Overridden fare" : ride.confirmed_at ? "Fixed at confirmation" : "Estimate"}</span><b className="num">{cedis(ride.final_fare)}</b></div>
                {ride.fare_breakdown && (
                  <dl className="kv num">
                    <dt>Base</dt><dd>{cedis(ride.fare_breakdown.base)}</dd>
                    <dt>Distance</dt><dd>{cedis(ride.fare_breakdown.distance)} · {ride.fare_breakdown.distance_km} km{ride.distance_source === "estimate" ? " (estimated)" : ""}</dd>
                    <dt>Time</dt><dd>{cedis(ride.fare_breakdown.time)} · {Math.round(ride.fare_breakdown.duration_min)} min</dd>
                    {Object.entries(ride.fare_breakdown.surcharges).map(([k, v]) => <Fragment key={k}><dt>{optName(k)}</dt><dd>{cedis(v)}</dd></Fragment>)}
                    {ride.fare_breakdown.minimum_applied && <><dt>Minimum</dt><dd>Minimum fare applied</dd></>}
                  </dl>
                )}
                {ride.fare_override_reason && <p className="muted" style={{ margin: 0 }}>Reason: {ride.fare_override_reason}</p>}
                {ride.billable && <span className="pill t-warn">Billable to the programme</span>}
              </section>

              {ride.driver && (
                <section className="card card-pad section">
                  <h3>Driver</h3>
                  <dl className="kv">
                    <dt>Name</dt><dd>{ride.driver.full_name} · {ride.driver.phone}</dd>
                    <dt>Vehicle</dt><dd>{ride.vehicle?.make_model} · {ride.vehicle?.plate}</dd>
                    {ride.arrived_at && <><dt>Arrived</dt><dd>{time(ride.arrived_at)}</dd></>}
                    {ride.code_verified_at && <><dt>Code verified</dt><dd>{time(ride.code_verified_at)}</dd></>}
                    {ride.completed_at && <><dt>Completed</dt><dd>{time(ride.completed_at)}</dd></>}
                  </dl>
                </section>
              )}

              <section className="section">
                <h3>Messages</h3>
                <div className="thread">
                  {ride.messages.length === 0 && <p className="muted" style={{ margin: 0 }}>No messages yet.</p>}
                  {ride.messages.map((m) => (
                    <div key={m.id} className={`msg ${m.channel === "note" ? "note" : m.direction === "outbound" ? "out" : ""}`}>
                      <span className="muted" style={{ fontSize: 12 }}>
                        {m.channel === "note" ? "Internal note" : m.direction === "inbound" ? `From ${m.from_phone}` : `SMS to ${m.to_phone}`}
                        {" · "}{m.sender_name} · {dayTime(m.created_at)}{m.delivery_status === "failed" ? " · FAILED" : ""}
                      </span>
                      <span>{m.body}</span>
                    </div>
                  ))}
                </div>
              </section>

              <section className="section">
                <h3>History</h3>
                <div className="timeline">
                  {ride.events.map((e, i) => (
                    <div key={i}>
                      <span><strong>{e.to_status ? e.to_status.replace("_", " ") : e.kind.replace("_", " ")}</strong>{e.note ? ` · ${e.note}` : ""}</span>
                      <span className="muted" style={{ fontSize: 12 }}>{dayTime(e.at)} · {e.actor_name ?? e.actor_type}</span>
                    </div>
                  ))}
                </div>
              </section>
            </>
          )}
        </div>
      </aside>
    </>
  );
}

function TextForm({ label, placeholder, submit, busy, onSubmit, onCancel }: {
  label: string; placeholder: string; submit: string; busy: boolean; onSubmit: (v: string) => void; onCancel: () => void;
}) {
  const [v, setV] = useState("");
  return (
    <form className="card card-pad section" onSubmit={(e) => { e.preventDefault(); if (v.trim()) onSubmit(v.trim()); }}>
      <label className="field"><span>{label}</span><textarea id="panel-text" className="input" placeholder={placeholder} value={v} onChange={(e) => setV(e.target.value)} autoFocus /></label>
      <div className="actions"><button className="btn primary" disabled={busy || !v.trim()}>{submit}</button><button type="button" className="btn" onClick={onCancel}>Back</button></div>
    </form>
  );
}

function MessageForm({ busy, onSubmit, onCancel }: { busy: boolean; onSubmit: (b: string, ch: string) => void; onCancel: () => void }) {
  const [v, setV] = useState("");
  const [ch, setCh] = useState("sms");
  return (
    <form className="card card-pad section" onSubmit={(e) => { e.preventDefault(); if (v.trim()) onSubmit(v.trim(), ch); }}>
      <div className="chips">
        <button type="button" className={`chip${ch === "sms" ? " on" : ""}`} onClick={() => setCh("sms")}>SMS to rider</button>
        <button type="button" className={`chip${ch === "note" ? " on" : ""}`} onClick={() => setCh("note")}>Internal note</button>
      </div>
      <textarea id="msg-body" className="input" value={v} maxLength={600} onChange={(e) => setV(e.target.value)} autoFocus
        placeholder={ch === "sms" ? "Message to the rider or caregiver" : "Only staff see this"} />
      <div className="actions"><button className="btn primary" disabled={busy || !v.trim()}>{ch === "sms" ? "Send SMS" : "Save note"}</button><button type="button" className="btn" onClick={onCancel}>Back</button></div>
    </form>
  );
}

function CancelForm({ hasReturn, pickupAt, busy, onSubmit, onCancel }: {
  hasReturn: boolean; pickupAt: string; busy: boolean; onSubmit: (r: string, whole: boolean) => void; onCancel: () => void;
}) {
  const [reason, setReason] = useState("");
  const [whole, setWhole] = useState(true);
  const hours = (new Date(pickupAt).getTime() - Date.now()) / 3.6e6;
  return (
    <form className="card card-pad section" onSubmit={(e) => { e.preventDefault(); if (reason.trim()) onSubmit(reason.trim(), whole); }}>
      {hours < 4 && <div className="banner t-warn">Pickup is less than 4 hours away. If the ride is already confirmed, this cancellation is billed at the full fare.</div>}
      <label className="field"><span>Reason</span><input id="cancel-reason" className="input" value={reason} onChange={(e) => setReason(e.target.value)} autoFocus /></label>
      {hasReturn && <label className="check"><input id="cancel-whole" type="checkbox" checked={whole} onChange={(e) => setWhole(e.target.checked)} /> Cancel the other leg too</label>}
      <div className="actions"><button className="btn danger" disabled={busy || !reason.trim()}>Cancel ride</button><button type="button" className="btn" onClick={onCancel}>Keep ride</button></div>
    </form>
  );
}

function FareForm({ current, busy, onSubmit, onCancel }: { current: number | null; busy: boolean; onSubmit: (a: number, r: string) => void; onCancel: () => void }) {
  const [amount, setAmount] = useState(current != null ? (current / 100).toFixed(2) : "");
  const [reason, setReason] = useState("");
  const pesewas = Math.round(parseFloat(amount) * 100);
  return (
    <form className="card card-pad section" onSubmit={(e) => { e.preventDefault(); if (pesewas >= 0 && reason.trim()) onSubmit(pesewas, reason.trim()); }}>
      <div className="grid2">
        <label className="field"><span>New fare (GH₵)</span><input id="fare-amount" className="input num" inputMode="decimal" value={amount} onChange={(e) => setAmount(e.target.value)} /></label>
        <label className="field"><span>Reason (recorded)</span><input id="fare-reason" className="input" value={reason} onChange={(e) => setReason(e.target.value)} /></label>
      </div>
      <div className="actions"><button className="btn primary" disabled={busy || isNaN(pesewas) || !reason.trim()}>Save fare</button><button type="button" className="btn" onClick={onCancel}>Back</button></div>
    </form>
  );
}

function AssignModal({ rideId, onClose, onDone }: { rideId: string; onClose: () => void; onDone: (d: RideDetail) => void }) {
  const { data, isLoading } = useQuery({ queryKey: ["eligible", rideId], queryFn: () => api.get<EligibleDriver[]>(`/rides/${rideId}/eligible-drivers`) });
  const assign = useMutation({
    mutationFn: (b: { driver_id: string; override: boolean }) => api.post<RideDetail>(`/rides/${rideId}/assign`, b),
    onSuccess: onDone,
  });
  return (
    <Modal title="Assign a driver" onClose={onClose}>
      <p className="muted" style={{ margin: 0 }}>Drivers who can take the ride are listed first, nearest first.</p>
      <ErrorBanner error={assign.error} />
      {isLoading && <p className="muted">Loading drivers…</p>}
      <div className="results">
        {data?.map(({ driver: d, problems, distance_km }) => (
          <div key={d.id} className="result" style={{ cursor: "default" }}>
            <div className="row" style={{ justifyContent: "space-between", alignItems: "center" }}>
              <strong>{d.full_name}</strong>
              <span className="muted">{d.on_shift ? "On shift" : "Off shift"}{distance_km != null ? ` · ${distance_km} km away` : ""}</span>
            </div>
            <span className="muted">{d.vehicle ? `${d.vehicle.make_model} · ${d.vehicle.plate}` : "No vehicle"}{d.vehicle?.capabilities.length ? ` · ${d.vehicle.capabilities.join(", ")}` : ""}</span>
            {problems.length > 0 && <ul style={{ margin: "4px 0", paddingLeft: 18, color: "var(--bad)", fontSize: 13 }}>{problems.map((p) => <li key={p}>{p}</li>)}</ul>}
            <div className="actions" style={{ marginTop: 4 }}>
              {problems.length === 0
                ? <button className="btn small primary" disabled={assign.isPending} onClick={() => assign.mutate({ driver_id: d.id, override: false })}>Assign</button>
                : <button className="btn small" disabled={assign.isPending} onClick={() => assign.mutate({ driver_id: d.id, override: true })}>Assign anyway (logged)</button>}
            </div>
          </div>
        ))}
      </div>
    </Modal>
  );
}
