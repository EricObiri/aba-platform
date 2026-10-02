import { useEffect, useMemo, useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { api } from "../api";
import { ErrorBanner, OptionChips, StatusPill } from "../components/bits";
import { ageFrom, cedis, dayTime, fromLocalInput, toLocalInput } from "../format";
import { useCan, useFacilities, useOptions } from "../hooks";
import type { Ride, Rider } from "../types";

interface Quote { per_leg: number; legs: number; total: number; distance_source: string; rate_card: string }

function nextMorning(hour = 9) {
  const d = new Date();
  d.setUTCDate(d.getUTCDate() + 1);
  d.setUTCHours(hour, 0, 0, 0);
  return d;
}

export default function Book() {
  const [params, setParams] = useSearchParams();
  const [q, setQ] = useState("");
  const [term, setTerm] = useState("");
  const riderId = params.get("rider");
  const { data: results, isFetching } = useQuery({
    queryKey: ["lookup", term], queryFn: () => api.get<Rider[]>(`/riders/lookup?q=${encodeURIComponent(term)}`), enabled: term.length >= 3,
  });
  const { data: rider } = useQuery({ queryKey: ["rider", riderId], queryFn: () => api.get<Rider>(`/riders/${riderId}`), enabled: !!riderId });

  useEffect(() => { if (results?.length === 1 && !riderId) setParams({ rider: results[0].id }); }, [results]); // eslint-disable-line

  return (
    <div className="page">
      <div className="page-head">
        <div>
          <h1>Book a ride</h1>
          <p className="muted" style={{ margin: "2px 0 0" }}>Find the rider by the caller's phone number, NHIS number or name.</p>
        </div>
        <Link className="btn" to="/riders?new=1">Register a new rider</Link>
      </div>

      <div className="book">
        <div className="section">
          <form className="row" onSubmit={(e) => { e.preventDefault(); setTerm(q.trim()); }}>
            <label className="field" style={{ flex: 1 }}>
              <span>Phone or NHIS number</span>
              <input id="lookup" className="input" value={q} onChange={(e) => setQ(e.target.value)} placeholder="024 555 0142" autoFocus />
            </label>
            <button className="btn primary">Find rider</button>
          </form>
          {isFetching && <p className="muted">Searching…</p>}
          {results && results.length === 0 && <div className="banner t-warn">No rider matches “{term}”. Check the number or register them.</div>}
          {results && results.length > 1 && (
            <div className="results">
              {results.map((r) => (
                <button key={r.id} className={`result${r.id === riderId ? " sel" : ""}`} onClick={() => setParams({ rider: r.id })}>
                  <strong>{r.full_name}</strong><span className="muted">{r.phone} · NHIS {r.nhis_number}</span>
                </button>
              ))}
            </div>
          )}
          {rider && <RiderProfile rider={rider} />}
        </div>

        {rider ? <BookingForm rider={rider} /> : (
          <div className="card card-pad empty">Find a rider to start a booking. Their home address, caregiver and mobility needs fill in automatically.</div>
        )}
      </div>
    </div>
  );
}

function RiderProfile({ rider }: { rider: Rider }) {
  const age = ageFrom(rider.date_of_birth);
  const { data: recent = [] } = useQuery({ queryKey: ["rides", "rider", rider.id], queryFn: () => api.get<Ride[]>(`/rides?view=all&rider_id=${rider.id}`) });
  return (
    <div className="card card-pad section">
      <div className="row" style={{ justifyContent: "space-between", alignItems: "center" }}>
        <h2>{rider.full_name}{age != null ? `, ${age}` : ""}</h2>
        <span className={`pill ${rider.status === "active" ? "t-good" : "t-warn"}`}>{rider.status === "active" ? "Active rider" : rider.status === "inactive" ? "Inactive" : "Awaiting verification"}</span>
      </div>
      <dl className="kv">
        <dt>NHIS number</dt><dd className="mono">{rider.nhis_number}</dd>
        <dt>Phone</dt><dd>{rider.phone}</dd>
        <dt>Home</dt><dd>{rider.home_address}{rider.home_digital_address ? ` · ${rider.home_digital_address}` : ""}</dd>
        {rider.weight_kg && <><dt>Weight</dt><dd>{rider.weight_kg} kg</dd></>}
      </dl>
      {rider.caregivers.map((c) => (
        <div key={c.id} className="banner t-accent">
          <strong>{c.handles_booking ? "Caregiver handles booking" : "Caregiver"}</strong>
          <span>{c.name}{c.relationship_to_rider ? ` (${c.relationship_to_rider})` : ""} · {c.phone}</span>
        </div>
      ))}
      <div className="section" style={{ gap: 6 }}><span className="label">Standing needs</span>{rider.standing_options.length ? <OptionChips codes={rider.standing_options} /> : <span className="muted">None recorded</span>}</div>
      {rider.notes && <p className="muted" style={{ margin: 0 }}>{rider.notes}</p>}
      {recent.length > 0 && (
        <div className="section" style={{ gap: 6 }}>
          <span className="label">Recent and upcoming rides</span>
          {recent.slice(-4).reverse().map((r) => (
            <Link key={r.id} to={`/?ride=${r.id}&view=today`} className="row" style={{ justifyContent: "space-between", textDecoration: "none", color: "inherit", fontSize: 13 }}>
              <span>{dayTime(r.pickup_at)} · {r.dropoff_address}</span><StatusPill status={r.status} />
            </Link>
          ))}
        </div>
      )}
    </div>
  );
}

function BookingForm({ rider }: { rider: Rider }) {
  const nav = useNavigate();
  const can = useCan();
  const { data: facilities = [] } = useFacilities();
  const { data: options = [] } = useOptions();
  const [facilityId, setFacilityId] = useState("");
  const [pickupAt, setPickupAt] = useState(toLocalInput(nextMorning(9)));
  const [apptAt, setApptAt] = useState(toLocalInput(nextMorning(10)));
  const [withReturn, setWithReturn] = useState(true);
  const [returnAt, setReturnAt] = useState(toLocalInput(nextMorning(13)));
  const [opts, setOpts] = useState<string[]>(rider.standing_options);
  const [companion, setCompanion] = useState(rider.caregivers[0]?.name ?? "");
  const [withCompanion, setWithCompanion] = useState(false);
  const [notes, setNotes] = useState("");
  useEffect(() => { setOpts(rider.standing_options); setCompanion(rider.caregivers[0]?.name ?? ""); setWithCompanion(false); }, [rider.id]); // eslint-disable-line

  const facility = facilities.find((f) => f.id === facilityId);
  const body = useMemo(() => facility && ({
    rider_id: rider.id,
    pickup: { address: rider.home_address, lat: rider.home_lat, lng: rider.home_lng },
    dropoff: { address: facility.name, lat: facility.lat, lng: facility.lng },
    facility_id: facility.id,
    pickup_at: fromLocalInput(pickupAt),
    appointment_at: fromLocalInput(apptAt),
    return_pickup_at: withReturn ? fromLocalInput(returnAt) : null,
    mobility_options: opts,
    companion_name: withCompanion && companion.trim() ? companion.trim() : null,
    companion_relationship: withCompanion ? rider.caregivers.find((c) => c.name === companion)?.relationship_to_rider ?? null : null,
    notes_for_driver: notes.trim() || null,
  }), [rider, facility, pickupAt, apptAt, withReturn, returnAt, opts, companion, withCompanion, notes]);

  const { data: quote } = useQuery({
    queryKey: ["quote", body], queryFn: () => api.post<Quote>("/rides/quote", body), enabled: !!body && !!body.pickup_at,
  });
  const save = useMutation({
    mutationFn: () => api.post<{ rides: Ride[] }>("/rides", body),
    onSuccess: (d) => nav(`/?view=pending&ride=${d.rides[0].id}`),
  });
  const blocked = rider.status !== "active";

  return (
    <form className="card card-pad section" onSubmit={(e) => { e.preventDefault(); save.mutate(); }}>
      <h2>New ride for {rider.first_name}</h2>
      {blocked && <div className="banner t-warn">This rider can't book until their record is active.</div>}
      <div className="grid2">
        <label className="field"><span>Pickup</span><input id="pickup" className="input" value={`Home · ${rider.home_digital_address ?? rider.home_address}`} readOnly /></label>
        <label className="field"><span>Destination</span>
          <select id="facility" className="input" value={facilityId} onChange={(e) => setFacilityId(e.target.value)} required>
            <option value="">Choose a clinic or hospital…</option>
            {facilities.map((f) => <option key={f.id} value={f.id}>{f.name}</option>)}
          </select>
        </label>
        <label className="field"><span>Pickup time (Accra)</span><input id="pickup-at" className="input" type="datetime-local" value={pickupAt} onChange={(e) => setPickupAt(e.target.value)} required /></label>
        <label className="field"><span>Appointment time</span><input id="appt-at" className="input" type="datetime-local" value={apptAt} onChange={(e) => setApptAt(e.target.value)} /></label>
      </div>
      <label className="check"><input id="with-return" type="checkbox" checked={withReturn} onChange={(e) => setWithReturn(e.target.checked)} /> Book the return trip home too (posted to drivers at the same time)</label>
      {withReturn && (
        <label className="field" style={{ maxWidth: 260 }}><span>Return pickup time</span><input id="return-at" className="input" type="datetime-local" value={returnAt} onChange={(e) => setReturnAt(e.target.value)} /></label>
      )}
      <div className="section" style={{ gap: 6 }}>
        <span className="label">Mobility options</span>
        <div className="chips">
          {options.filter((o) => o.active).map((o) => (
            <button type="button" key={o.code} className={`chip${opts.includes(o.code) ? " on" : ""}`}
              onClick={() => setOpts(opts.includes(o.code) ? opts.filter((x) => x !== o.code) : [...opts, o.code])}>{o.name}</button>
          ))}
        </div>
      </div>
      <div className="row">
        <label className="check"><input id="with-companion" type="checkbox" checked={withCompanion} onChange={(e) => setWithCompanion(e.target.checked)} /> One companion rides along (no charge)</label>
        {withCompanion && <input id="companion" className="input" style={{ maxWidth: 260 }} value={companion} onChange={(e) => setCompanion(e.target.value)} placeholder="Companion's name" />}
      </div>
      <label className="field"><span>Notes for the driver</span><textarea id="notes" className="input" value={notes} onChange={(e) => setNotes(e.target.value)} placeholder="Gate code, stairs, which entrance at the hospital…" /></label>
      <div className="quote">
        <span className="muted">{quote ? `${quote.legs === 2 ? "Two legs" : "One leg"} · ${quote.distance_source === "google" ? "Google route" : "estimated distance"} · ${quote.rate_card}` : "Choose a destination to see the fare estimate"}</span>
        <b className="num">{quote ? cedis(quote.total) : "—"}</b>
      </div>
      <ErrorBanner error={save.error} />
      <div className="actions">
        <button className="btn primary" disabled={!body || blocked || save.isPending || !can("book")}>{save.isPending ? "Saving…" : "Save request"}</button>
        <span className="muted" style={{ alignSelf: "center" }}>The booking goes to the pending queue for a dispatcher to confirm.</span>
      </div>
    </form>
  );
}
