/**
 * Aba Transport rider app (book.abatransport.app): sign in with a phone number, then
 * Where → When → Needs → Review → Finding a driver → Driver on the way.
 */
import { useEffect, useMemo, useState, type FormEvent, type ReactNode } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { RiderApiError, riderApi, session, type Me, type Place, type RideView, type RiderBrief } from "./api";
import RideMap from "./RideMap";

type LatLng = [number, number];
type Step = "where" | "when" | "needs" | "review" | "finding" | "track";
type Mobility = "walks" | "wheelchair" | "stretcher";

interface Draft {
  riderId: string;
  pickup: Place;
  dropoff: Place | null;
  when: "now" | string | null; // ISO time
  returnAt: string | null;
  mobility: Mobility;
  extras: string[];
  companion: string | null;
  notes: string;
}

const TZ = "Africa/Accra";
const fmtTime = (iso: string) => new Date(iso).toLocaleTimeString("en-GB", { timeZone: TZ, hour: "2-digit", minute: "2-digit" });
const fmtDay = (iso: string) => new Date(iso).toLocaleDateString("en-GB", { timeZone: TZ, weekday: "short", day: "numeric", month: "short" });
const fmtWhen = (iso: string) => `${fmtDay(iso)} at ${fmtTime(iso)}`;
const accraDate = (d: Date) => d.toLocaleDateString("en-CA", { timeZone: TZ }); // YYYY-MM-DD
const VEHICLE: Record<Mobility, string> = { walks: "Passenger van", wheelchair: "Wheelchair van", stretcher: "Stretcher van" };

export default function RiderApp() {
  const [signedIn, setSignedIn] = useState(!!session.token());
  if (!signedIn) return <SignIn onDone={() => setSignedIn(true)} />;
  return <Booking onSignOut={() => { session.clear(); setSignedIn(false); }} />;
}

/* ---------------- Sign in ---------------- */

function SignIn({ onDone }: { onDone: () => void }) {
  const [phone, setPhone] = useState(session.phone());
  const [code, setCode] = useState("");
  const [sent, setSent] = useState<{ sent_to: string; demo_code: string | null } | null>(null);
  const start = useMutation({
    mutationFn: () => riderApi.post<{ sent_to: string; demo_code: string | null }>("/auth/start", { phone }),
    onSuccess: (r) => { setSent(r); setCode(""); },
  });
  const verify = useMutation({
    mutationFn: () => riderApi.post<{ token: string }>("/auth/verify", { phone, code }),
    onSuccess: (r) => { session.set(r.token, phone); onDone(); },
  });
  const submit = (e: FormEvent) => { e.preventDefault(); sent ? verify.mutate() : start.mutate(); };
  return (
    <div className="r-signin">
      <form className="r-signin-card" onSubmit={submit}>
        <img src="/brand/aba-logo.png" alt="Aba Transport" className="r-logo" />
        {!sent ? (
          <>
            <img src="/brand/signin-van.jpg" alt="" className="r-signin-van" width={700} height={480} />
            <h1>Book a ride to your care</h1>
            <p className="r-signin-lead">Sign in with the phone number Aba Transport has for you.</p>
            <label className="r-field">
              <span>Phone number</span>
              <input id="r-phone" className="r-input" type="tel" inputMode="tel" autoComplete="tel" placeholder="024 555 0142"
                value={phone} onChange={(e) => setPhone(e.target.value)} required minLength={9} autoFocus />
            </label>
            <Problem error={start.error} />
            <button className="r-btn r-btn-main" disabled={start.isPending}>{start.isPending ? "Sending…" : "Text me a code"}</button>
          </>
        ) : (
          <>
            <h1>Enter your code</h1>
            <p className="r-signin-lead">We sent a 6-digit code by SMS to {sent.sent_to}.</p>
            {sent.demo_code && (
              <div className="r-demo">Test system: SMS isn't switched on yet, so here's your code: <strong>{sent.demo_code}</strong></div>
            )}
            <label className="r-field">
              <span>Code</span>
              <input id="r-code" className="r-input r-code-input" inputMode="numeric" autoComplete="one-time-code" pattern="[0-9]{6}"
                maxLength={6} value={code} onChange={(e) => setCode(e.target.value.replace(/\D/g, ""))} required autoFocus />
            </label>
            <Problem error={verify.error} />
            <button className="r-btn r-btn-main" disabled={verify.isPending || code.length !== 6}>{verify.isPending ? "Checking…" : "Sign in"}</button>
            <button type="button" className="r-link" onClick={() => setSent(null)}>Use a different number</button>
          </>
        )}
        <p className="r-foot">Prefer to talk to customer service?<br />Call <a href="tel:+233532951284">+233 53 295 1284</a>,<br />every day 9am to 11pm.</p>
      </form>
    </div>
  );
}

/* ---------------- Booking flow ---------------- */

function Booking({ onSignOut }: { onSignOut: () => void }) {
  const qc = useQueryClient();
  const { data: me, error } = useQuery({ queryKey: ["rider-me"], queryFn: () => riderApi.get<Me>("/me"), retry: false });
  const [step, setStep] = useState<Step>(session.activeRide() ? "track" : "where");
  const [rideId, setRideId] = useState<string | null>(session.activeRide());
  const [draft, setDraft] = useState<Draft | null>(null);

  useEffect(() => {
    if ((error as RiderApiError | null)?.status === 401) onSignOut();
  }, [error, onSignOut]);

  useEffect(() => {
    if (me && !draft) {
      const r = me.riders.find((x) => x.is_self) ?? me.riders[0];
      setDraft(freshDraft(r));
    }
  }, [me, draft]);

  if (error && (error as RiderApiError).status !== 401) {
    return <div className="r-full-msg"><Problem error={error} /><button className="r-btn" onClick={() => qc.invalidateQueries()}>Try again</button></div>;
  }
  if (!me || !draft) return <div className="r-full-msg r-muted">Loading…</div>;

  const rider = me.riders.find((r) => r.id === draft.riderId)!;
  const set = (patch: Partial<Draft>) => setDraft({ ...draft, ...patch });
  const restart = () => { session.setActiveRide(null); setRideId(null); setDraft(freshDraft(rider)); setStep("where"); };

  if (step === "track" && rideId) return <Tracking rideId={rideId} me={me} onDone={restart} />;
  if (step === "finding") {
    return <Finding me={me} draft={draft} rider={rider} onBack={() => setStep("review")}
      onRequested={(id) => { session.setActiveRide(id); setRideId(id); setStep("track"); }} />;
  }

  const pickup: LatLng = [draft.pickup.lat, draft.pickup.lng];
  const dropoff: LatLng | null = draft.dropoff ? [draft.dropoff.lat, draft.dropoff.lng] : null;
  const back = { when: "where", needs: "when", review: "needs" } as Record<Step, Step>;

  return (
    <div className="r-screen">
      <div className="r-map">
        <RideMap pickup={pickup} dropoff={dropoff} padBottom={step === "where" ? 470 : 420}
          onTap={step === "where" ? (p) => set({ pickup: { name: "Pinned on the map", address: "Pinned on the map", lat: p[0], lng: p[1] } }) : undefined} />
      </div>
      <header className="r-top">
        {step === "where"
          ? <img src="/brand/aba-mark.png" alt="Aba Transport" className="r-mark" />
          : <button className="r-round" aria-label="Back" onClick={() => setStep(back[step])}><BackIcon /></button>}
        {step === "where" && <button className="r-chip" onClick={onSignOut}>Sign out</button>}
      </header>
      <section className="r-sheet" aria-live="polite">
        <Progress step={step} />
        {step === "where" && <WhereStep me={me} draft={draft} rider={rider} set={set} onPickRider={(r) => setDraft(freshDraft(r))} onNext={() => setStep("when")} />}
        {step === "when" && <WhenStep me={me} draft={draft} rider={rider} set={set} onNext={() => setStep("needs")} />}
        {step === "needs" && <NeedsStep me={me} draft={draft} rider={rider} set={set} onNext={() => setStep("review")} />}
        {step === "review" && <ReviewStep me={me} draft={draft} rider={rider} onRequest={() => setStep("finding")} />}
      </section>
    </div>
  );
}

function freshDraft(r: RiderBrief): Draft {
  const opts = r.standing_options;
  const mobility: Mobility = opts.includes("stretcher") ? "stretcher" : opts.includes("wheelchair") ? "wheelchair" : "walks";
  return {
    riderId: r.id, pickup: { name: "Home", address: r.home_address, lat: r.home_lat, lng: r.home_lng }, dropoff: null,
    when: null, returnAt: null, mobility, extras: opts.filter((o) => o !== "wheelchair" && o !== "stretcher"),
    companion: null, notes: "",
  };
}

function Progress({ step }: { step: Step }) {
  const steps: Step[] = ["where", "when", "needs", "review"];
  const i = steps.indexOf(step);
  return (
    <div className="r-progress" aria-label={`Step ${i + 1} of 4`}>
      {steps.map((s, n) => <span key={s} className={n <= i ? "on" : ""} />)}
    </div>
  );
}

/* Where */
function WhereStep({ me, draft, rider, set, onPickRider, onNext }: {
  me: Me; draft: Draft; rider: RiderBrief; set: (p: Partial<Draft>) => void; onPickRider: (r: RiderBrief) => void; onNext: () => void;
}) {
  const [q, setQ] = useState("");
  const [locating, setLocating] = useState(false);
  const [locErr, setLocErr] = useState<string | null>(null);
  const shown = me.facilities.filter((f) => `${f.name} ${f.address}`.toLowerCase().includes(q.trim().toLowerCase()));
  const here = () => {
    if (!navigator.geolocation) { setLocErr("This phone can't share its location. Tap the map instead."); return; }
    setLocating(true); setLocErr(null);
    navigator.geolocation.getCurrentPosition(
      (p) => { setLocating(false); set({ pickup: { name: "Where I am now", address: "Current location", lat: p.coords.latitude, lng: p.coords.longitude } }); },
      () => { setLocating(false); setLocErr("Couldn't get your location. Allow location for this site, or tap the map."); },
      { enableHighAccuracy: true, timeout: 10000 },
    );
  };
  return (
    <>
      {me.riders.length > 1 && (
        <div className="r-who" role="radiogroup" aria-label="Who is riding">
          {me.riders.map((r) => (
            <button key={r.id} role="radio" aria-checked={r.id === rider.id} className={`r-who-opt${r.id === rider.id ? " on" : ""}`}
              onClick={() => r.id !== rider.id && onPickRider(r)}>
              {r.is_self ? "Me" : r.first_name}
            </button>
          ))}
        </div>
      )}
      {!rider.can_book && (
        <div className="r-note r-note-warn">{rider.first_name}'s record is being checked by our team. Call {me.booking_line} to book in the meantime.</div>
      )}
      <div className="r-route">
        <div className="r-route-row">
          <span className="r-dot r-dot-pickup" aria-hidden="true" />
          <div className="r-route-text">
            <span className="r-route-label">Pickup</span>
            <strong>{draft.pickup.name === "Home" ? `Home · ${draft.pickup.address}` : draft.pickup.name}</strong>
          </div>
        </div>
        <div className="r-pickup-alts">
          {draft.pickup.name !== "Home" && <button className="r-chip" onClick={() => set({ pickup: { name: "Home", address: rider.home_address, lat: rider.home_lat, lng: rider.home_lng } })}>Home</button>}
          <button className="r-chip" onClick={here} disabled={locating}>{locating ? "Finding you…" : "Where I am now"}</button>
          <span className="r-muted r-small">or tap the map</span>
        </div>
        {locErr && <p className="r-small r-bad">{locErr}</p>}
      </div>
      <h2 className="r-h">Where to?</h2>
      <input className="r-input" type="search" placeholder="Search hospitals and clinics" value={q} onChange={(e) => setQ(e.target.value)} aria-label="Search hospitals and clinics" />
      <ul className="r-places">
        {shown.map((f) => (
          <li key={f.id}>
            <button className={`r-place${draft.dropoff?.id === f.id ? " on" : ""}`} onClick={() => set({ dropoff: f })}>
              <HospitalIcon />
              <span><strong>{f.name}</strong><span className="r-muted">{f.address}</span></span>
            </button>
          </li>
        ))}
        {!shown.length && <li className="r-muted r-small">No match. Call {me.booking_line} for somewhere not listed.</li>}
      </ul>
      <button className="r-btn r-btn-main" disabled={!draft.dropoff || !rider.can_book} onClick={onNext}>
        {draft.dropoff ? `Continue to ${short(draft.dropoff.name)}` : "Choose where to go"}
      </button>
    </>
  );
}

/* When */
function WhenStep({ me, draft, rider, set, onNext }: { me: Me; draft: Draft; rider: RiderBrief; set: (p: Partial<Draft>) => void; onNext: () => void }) {
  const days = useMemo(() => bookableDays(me), [me]);
  const [day, setDay] = useState(() => (draft.when && draft.when !== "now" ? accraDate(new Date(draft.when)) : days[0]?.date));
  const [mode, setMode] = useState<"now" | "later">(draft.when === "now" ? "now" : me.demo_auto_dispatch && !draft.when ? "now" : "later");
  useEffect(() => { if (mode === "now" && draft.when !== "now") set({ when: "now", returnAt: null }); }, []); // eslint-disable-line react-hooks/exhaustive-deps
  const slots = days.find((d) => d.date === day)?.slots ?? [];
  const returnSlots = draft.when && draft.when !== "now"
    ? slotsFor(me, accraDate(new Date(draft.when))).filter((s) => new Date(s) > new Date(new Date(draft.when!).getTime() + 30 * 60_000))
    : draft.when === "now" ? slotsFor(me, accraDate(new Date())).filter((s) => new Date(s) > new Date(Date.now() + 60 * 60_000)) : [];
  const ready = mode === "now" ? true : !!draft.when && draft.when !== "now";
  return (
    <>
      <h2 className="r-h">When should we pick up {rider.is_self ? "you" : rider.first_name}?</h2>
      <div className="r-choices">
        {me.demo_auto_dispatch && (
          <button className={`r-choice${mode === "now" ? " on" : ""}`} onClick={() => { setMode("now"); set({ when: "now", returnAt: null }); }}>
            <strong>Now</strong><span className="r-muted">The nearest free van comes to you</span>
          </button>
        )}
        <button className={`r-choice${mode === "later" ? " on" : ""}`} onClick={() => { setMode("later"); if (draft.when === "now") set({ when: null, returnAt: null }); }}>
          <strong>Schedule</strong><span className="r-muted">Up to {me.max_days_ahead} days ahead</span>
        </button>
      </div>
      {mode === "later" && (
        <>
          <div className="r-days" role="radiogroup" aria-label="Day">
            {days.map((d) => (
              <button key={d.date} role="radio" aria-checked={d.date === day} className={`r-day${d.date === day ? " on" : ""}`}
                onClick={() => { setDay(d.date); set({ when: null, returnAt: null }); }}>
                <span>{d.label}</span><strong>{d.num}</strong>
              </button>
            ))}
          </div>
          <label className="r-field">
            <span>Pickup time</span>
            <select className="r-input" value={draft.when && draft.when !== "now" ? draft.when : ""} onChange={(e) => set({ when: e.target.value || null, returnAt: null })}>
              <option value="">Choose a time</option>
              {slots.map((s) => <option key={s} value={s}>{fmtTime(s)}</option>)}
            </select>
          </label>
          <p className="r-small r-muted">Pickups run {me.operating_start} to {me.operating_end}, booked at least {me.min_lead_hours} hours ahead.</p>
        </>
      )}
      {(draft.when === "now" || (draft.when && mode === "later")) && (
        <label className="r-field">
          <span>Ride home afterwards (optional)</span>
          <select className="r-input" value={draft.returnAt ?? ""} onChange={(e) => set({ returnAt: e.target.value || null })}>
            <option value="">No return ride</option>
            {returnSlots.map((s) => <option key={s} value={s}>{fmtTime(s)}</option>)}
          </select>
        </label>
      )}
      <button className="r-btn r-btn-main" disabled={!ready} onClick={onNext}>Continue</button>
    </>
  );
}

function slotsFor(me: Me, date: string): string[] {
  const [sh, sm] = me.operating_start.split(":").map(Number);
  const [eh, em] = me.operating_end.split(":").map(Number);
  const earliest = Date.now() + me.min_lead_hours * 3600_000 + 5 * 60_000;
  const latest = Date.now() + me.max_days_ahead * 86400_000;
  const out: string[] = [];
  for (let m = sh * 60 + sm; m <= eh * 60 + em; m += 15) {
    // Accra is on GMT all year, so local time is UTC.
    const iso = `${date}T${String(Math.floor(m / 60)).padStart(2, "0")}:${String(m % 60).padStart(2, "0")}:00+00:00`;
    const t = new Date(iso).getTime();
    if (t >= earliest && t <= latest) out.push(iso);
  }
  return out;
}

function bookableDays(me: Me) {
  const out: { date: string; label: string; num: string; slots: string[] }[] = [];
  for (let i = 0; i <= me.max_days_ahead; i++) {
    const d = new Date(Date.now() + i * 86400_000);
    const date = accraDate(d);
    const slots = slotsFor(me, date);
    if (!slots.length) continue;
    const label = i === 0 ? "Today" : i === 1 ? "Tomorrow" : d.toLocaleDateString("en-GB", { timeZone: TZ, weekday: "short" });
    out.push({ date, label, num: d.toLocaleDateString("en-GB", { timeZone: TZ, day: "numeric", month: "short" }), slots });
  }
  return out;
}

/* Needs */
function NeedsStep({ me, draft, rider, set, onNext }: { me: Me; draft: Draft; rider: RiderBrief; set: (p: Partial<Draft>) => void; onNext: () => void }) {
  const extras = me.options.filter((o) => o.code !== "wheelchair" && o.code !== "stretcher");
  const [bringing, setBringing] = useState(draft.companion !== null);
  const kinds: { k: Mobility; title: string; sub: string; icon: ReactNode }[] = [
    { k: "walks", title: "Walks", sub: "With or without a little help", icon: <WalkIcon /> },
    { k: "wheelchair", title: "Wheelchair", sub: "Stays in the chair; the van has a ramp", icon: <ChairIcon /> },
    { k: "stretcher", title: "Stretcher", sub: "Lies flat for the journey", icon: <StretcherIcon /> },
  ];
  return (
    <>
      <h2 className="r-h">How {rider.is_self ? "do you" : `does ${rider.first_name}`} travel?</h2>
      <div className="r-kinds" role="radiogroup" aria-label="Mobility">
        {kinds.map((x) => (
          <button key={x.k} role="radio" aria-checked={draft.mobility === x.k} className={`r-kind${draft.mobility === x.k ? " on" : ""}`} onClick={() => set({ mobility: x.k })}>
            {x.icon}<span><strong>{x.title}</strong><span className="r-muted">{x.sub}</span></span>
          </button>
        ))}
      </div>
      <span className="r-sub">Anything else the driver should know about?</span>
      <div className="r-chips">
        {extras.map((o) => {
          const on = draft.extras.includes(o.code);
          return <button key={o.code} aria-pressed={on} className={`r-chip${on ? " on" : ""}`}
            onClick={() => set({ extras: on ? draft.extras.filter((x) => x !== o.code) : [...draft.extras, o.code] })}>{o.name}</button>;
        })}
      </div>
      <label className="r-check">
        <input type="checkbox" checked={bringing} onChange={(e) => { setBringing(e.target.checked); set({ companion: e.target.checked ? draft.companion ?? "" : null }); }} />
        Someone is coming along
      </label>
      {bringing && (
        <input className="r-input" placeholder="Their name" value={draft.companion ?? ""} onChange={(e) => set({ companion: e.target.value })} aria-label="Companion's name" />
      )}
      <input className="r-input" placeholder="Note for the driver (gate, landmark, floor)" value={draft.notes} onChange={(e) => set({ notes: e.target.value })} aria-label="Note for the driver" />
      <button className="r-btn r-btn-main" disabled={bringing && !draft.companion?.trim()} onClick={onNext}>Continue</button>
    </>
  );
}

/* Review */
function ReviewStep({ me, draft, rider, onRequest }: { me: Me; draft: Draft; rider: RiderBrief; onRequest: () => void }) {
  const est = useQuery({
    queryKey: ["rider-est", draft.pickup.lat, draft.pickup.lng, draft.dropoff?.lat, draft.dropoff?.lng],
    queryFn: () => riderApi.post<{ distance_km: number; duration_min: number }>("/estimate", { pickup: toPoint(draft.pickup), dropoff: toPoint(draft.dropoff!) }),
  });
  const names = new Map(me.options.map((o) => [o.code, o.name]));
  return (
    <>
      <h2 className="r-h">Check the ride</h2>
      <dl className="r-review">
        <Row k="Rider">{rider.full_name}</Row>
        <Row k="Pickup">{draft.pickup.name === "Home" ? draft.pickup.address : draft.pickup.name}</Row>
        <Row k="Going to">{draft.dropoff!.name}</Row>
        <Row k="When">{draft.when === "now" ? "Now" : fmtWhen(draft.when!)}{draft.returnAt ? `, home at ${fmtTime(draft.returnAt)}` : ""}</Row>
        <Row k="Vehicle">{VEHICLE[draft.mobility]}{draft.extras.length ? ` · ${draft.extras.map((e) => names.get(e) ?? e).join(", ")}` : ""}</Row>
        {draft.companion && <Row k="With">{draft.companion}</Row>}
        <Row k="Trip">{est.data ? `${est.data.distance_km} km, about ${est.data.duration_min} min` : "Working it out…"}</Row>
      </dl>
      <div className="r-free"><strong>No charge to {rider.is_self ? "you" : rider.first_name}.</strong> Aba Transport bills the care programme, not the rider.</div>
      <button className="r-btn r-btn-book" onClick={onRequest}>Request ride</button>
    </>
  );
}

function Row({ k, children }: { k: string; children: ReactNode }) {
  return <div className="r-row"><dt>{k}</dt><dd>{children}</dd></div>;
}

const toPoint = (p: Place) => ({ address: p.name === "Home" ? p.address : p.name, lat: p.lat, lng: p.lng });

/* Finding: sends the request, holding the searching screen for a moment so it reads as a search. */
function Finding({ me, draft, rider, onRequested, onBack }: { me: Me; draft: Draft; rider: RiderBrief; onRequested: (id: string) => void; onBack: () => void }) {
  const req = useMutation({
    mutationFn: async () => {
      const options = [...(draft.mobility === "walks" ? [] : [draft.mobility]), ...draft.extras];
      const [out] = await Promise.all([
        riderApi.post<{ rides: RideView[]; codes: Record<string, string> }>("/rides", {
          rider_id: draft.riderId, pickup: toPoint(draft.pickup), dropoff: toPoint(draft.dropoff!), facility_id: draft.dropoff!.id,
          when: draft.when, return_at: draft.returnAt, mobility_options: options,
          companion_name: draft.companion?.trim() || null, notes_for_driver: draft.notes.trim() || null,
        }),
        new Promise((r) => setTimeout(r, me.demo_auto_dispatch ? 2600 : 900)),
      ]);
      return out;
    },
    onSuccess: (out) => { session.addCodes(out.codes); onRequested(out.rides[0].id); },
  });
  useEffect(() => { req.mutate(); /* once */ }, []); // eslint-disable-line react-hooks/exhaustive-deps
  return (
    <div className="r-screen">
      <div className="r-map"><RideMap pickup={[draft.pickup.lat, draft.pickup.lng]} pulse padBottom={300} /></div>
      <section className="r-sheet">
        {req.error ? (
          <>
            <h2 className="r-h">We couldn't book that ride</h2>
            <Problem error={req.error} />
            <button className="r-btn r-btn-main" onClick={onBack}>Change the ride</button>
          </>
        ) : (
          <>
            <div className="r-searching" aria-hidden="true"><span /></div>
            <h2 className="r-h">{me.demo_auto_dispatch ? `Finding the nearest ${VEHICLE[draft.mobility].toLowerCase()}…` : "Sending your request…"}</h2>
            <p className="r-muted">For {rider.full_name}, to {draft.dropoff!.name}.</p>
          </>
        )}
      </section>
    </div>
  );
}

/* Tracking */
function Tracking({ rideId, me, onDone }: { rideId: string; me: Me; onDone: () => void }) {
  const qc = useQueryClient();
  const { data: ride, error } = useQuery({
    queryKey: ["rider-ride", rideId], queryFn: () => riderApi.get<RideView>(`/rides/${rideId}`),
    refetchInterval: (q) => (q.state.data && ["completed", "cancelled", "late_cancel", "no_show"].includes(q.state.data.status) ? false : 4000),
  });
  const cancel = useMutation({
    mutationFn: () => riderApi.post<RideView[]>(`/rides/${rideId}/cancel`, {}),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["rider-ride", rideId] }),
  });
  const [confirming, setConfirming] = useState(false);
  if (error) return <div className="r-full-msg"><Problem error={error} /><button className="r-btn" onClick={onDone}>Book a ride</button></div>;
  if (!ride) return <div className="r-full-msg r-muted">Loading your ride…</div>;

  const code = session.codes()[ride.ref];
  const pickup: LatLng = [ride.pickup_lat, ride.pickup_lng];
  const dropoff: LatLng = [ride.dropoff_lat, ride.dropoff_lng];
  const van: LatLng | null = ride.vehicle_lat != null && ride.vehicle_lng != null ? [ride.vehicle_lat, ride.vehicle_lng] : null;
  const live = ["en_route", "arrived", "onboard"].includes(ride.status);
  const ended = ["completed", "cancelled", "late_cancel", "no_show"].includes(ride.status);
  const d = ride.driver;
  const mins = ride.eta_min != null ? Math.round(ride.eta_min) : null;

  let title: ReactNode;
  let sub: ReactNode = null;
  switch (ride.status) {
    case "requested": case "needs_info":
      title = "Request received";
      sub = `Our team will confirm ${ride.rider_first_name}'s ride and text the pickup code. If we need anything, we'll call.`; break;
    case "confirmed":
      title = "Confirmed. Finding a driver"; sub = `Pickup ${fmtWhen(ride.pickup_at)}. We'll show the driver here as soon as one is assigned.`; break;
    case "claimed":
      title = `${d?.first_name} will collect ${ride.rider_first_name}`; sub = `${fmtWhen(ride.pickup_at)} from ${ride.pickup_address}.`; break;
    case "en_route":
      title = mins != null ? <>{d?.first_name} is <span className="r-eta">{mins} min</span> away</> : `${d?.first_name} is on the way`; sub = "Be ready at the pickup point."; break;
    case "arrived":
      title = `${d?.first_name} has arrived`; sub = "Head out to the van and give the driver your pickup code."; break;
    case "onboard":
      title = `On the way to ${short(ride.dropoff_address)}`; break;
    case "completed":
      title = "You've arrived"; sub = "Thank you for riding with Aba Transport."; break;
    default:
      title = "Ride cancelled"; sub = ride.status === "late_cancel" ? "It was cancelled close to pickup time." : null;
  }

  return (
    <div className="r-screen">
      <div className="r-map">
        <RideMap pickup={ride.status === "onboard" ? null : pickup} dropoff={dropoff} vehicle={live ? van : null}
          follow={live && van ? (ride.status === "onboard" ? [van, dropoff] : [van, pickup]) : [pickup, dropoff]} padBottom={430} />
      </div>
      <header className="r-top"><img src="/brand/aba-mark.png" alt="Aba Transport" className="r-mark" /><span className="r-chip r-chip-static">{ride.booking_ref}</span></header>
      <section className="r-sheet" aria-live="polite">
        <h2 className="r-h r-h-big">{title}</h2>
        {sub && <p className="r-muted r-sub-line">{sub}</p>}
        {d && !ended && (
          <div className="r-vehicle">
            <div className="r-vehicle-text">
              <strong>{d.first_name}</strong>
              <span className="r-muted">{d.vehicle}</span>
            </div>
            <span className="r-plate" aria-label={`Number plate ${d.plate}`}>{d.plate}</span>
          </div>
        )}
        {code && !ended && ride.status !== "onboard" && (
          <div className="r-code">
            <span>Pickup code</span>
            <strong aria-label={`Pickup code ${code.split("").join(" ")}`}>{code.slice(0, 3)} {code.slice(3)}</strong>
            <span className="r-muted r-small">Give it to the driver at pickup. It's also in your SMS.</span>
          </div>
        )}
        {cancel.error && <Problem error={cancel.error} />}
        <div className="r-actions">
          {d && !ended && <a className="r-btn r-btn-main" href={`tel:${d.phone}`}><PhoneIcon /> Call {d.first_name}</a>}
          {!d && !ended && <a className="r-btn r-btn-main" href={`tel:${me.booking_line.replace(/\s/g, "")}`}><PhoneIcon /> Call Aba</a>}
          {ride.can_cancel && !confirming && <button className="r-btn r-btn-quiet" onClick={() => setConfirming(true)}>Cancel ride</button>}
          {(ended || ride.status === "claimed" || ride.status === "requested" || ride.status === "confirmed") && (
            <button className="r-btn r-btn-quiet" onClick={onDone}>Book another ride</button>
          )}
        </div>
        {confirming && (
          <div className="r-confirm">
            <p>{ride.cancel_is_free ? "Cancel this ride? There's no charge." : "Cancel this ride? It's close to pickup time, so the programme is still billed."}</p>
            <div className="r-actions">
              <button className="r-btn r-btn-danger" disabled={cancel.isPending} onClick={() => { cancel.mutate(); setConfirming(false); }}>Yes, cancel</button>
              <button className="r-btn r-btn-quiet" onClick={() => setConfirming(false)}>Keep the ride</button>
            </div>
          </div>
        )}
      </section>
    </div>
  );
}

/* ---------------- Bits ---------------- */

const short = (name: string) => name.split(/[,(]/)[0].trim();

function Problem({ error }: { error: unknown }) {
  if (!error) return null;
  const e = error as RiderApiError;
  const problems = e.problems && e.problems.length > 1 ? e.problems : null;
  return (
    <div className="r-note r-note-bad" role="alert">
      {e.message}
      {problems && <ul>{problems.map((p) => <li key={p}>{p}</li>)}</ul>}
    </div>
  );
}

const ico = { width: 26, height: 26, viewBox: "0 0 24 24", fill: "none", stroke: "currentColor", strokeWidth: 1.8, strokeLinecap: "round" as const, strokeLinejoin: "round" as const, "aria-hidden": true };
function BackIcon() { return <svg {...ico}><path d="M15 5l-7 7 7 7" /></svg>; }
function PhoneIcon() { return <svg {...ico} width={20} height={20}><path d="M5 4h3l2 5-2.5 1.5a11 11 0 0 0 6 6L15 14l5 2v3a2 2 0 0 1-2 2A16 16 0 0 1 3 6a2 2 0 0 1 2-2" /></svg>; }
function HospitalIcon() { return <svg {...ico}><rect x="4" y="3" width="16" height="18" rx="2" /><path d="M12 7v6M9 10h6M9 21v-4h6v4" /></svg>; }
function WalkIcon() { return <svg {...ico}><circle cx="13" cy="4" r="2" /><path d="M9 21l2-6 3 3v3M11 15l-1-5 4-2 2 4 3 1M10 10l-3 2v3" /></svg>; }
function ChairIcon() { return <svg {...ico}><circle cx="9" cy="4" r="2" /><path d="M9 7v6h6l2 5h2" /><path d="M7 10a6 6 0 1 0 8 7" /></svg>; }
function StretcherIcon() { return <svg {...ico}><path d="M3 12h18M5 12v4M19 12v4" /><circle cx="5" cy="18" r="1.5" /><circle cx="19" cy="18" r="1.5" /><circle cx="7" cy="9" r="1.8" /><path d="M10 10h8" /></svg>; }
