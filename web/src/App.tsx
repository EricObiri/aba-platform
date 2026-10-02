import { useEffect, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { NavLink, Navigate, Route, Routes } from "react-router-dom";
import { api } from "./api";
import { AUTH_MODE, cognitoSignIn, isSignedIn, logOut, setDevUser } from "./auth";
import { ROLE_LABEL } from "./format";
import { useMe, useSummary } from "./hooks";
import type { Staff } from "./types";
import Dispatch from "./pages/Dispatch";
import Book from "./pages/Book";
import Riders from "./pages/Riders";
import Drivers from "./pages/Drivers";
import Settings from "./pages/Settings";

export default function App() {
  const [ready, setReady] = useState<boolean | null>(null);
  useEffect(() => { isSignedIn().then(setReady); }, []);
  if (ready === null) return null;
  if (!ready) return <SignIn onDone={() => setReady(true)} />;
  return <Shell onSignOut={() => setReady(false)} />;
}

function Shell({ onSignOut }: { onSignOut: () => void }) {
  const { data: me, error } = useMe();
  const { data: s } = useSummary();
  const qc = useQueryClient();
  if (error) return <SignIn onDone={() => qc.invalidateQueries()} error="This sign-in has no staff account. Ask an admin to add you." />;
  return (
    <div className="shell">
      <nav className="side" aria-label="Main">
        <div className="brand">Aba <small>DISPATCH</small></div>
        <NavLink to="/" end>Dispatch {!!s?.unclaimed_alerts && <span className="count" title="Unclaimed rides needing attention">{s.unclaimed_alerts}</span>}</NavLink>
        <NavLink to="/book">Book a ride</NavLink>
        <NavLink to="/riders">Riders</NavLink>
        <NavLink to="/drivers">Drivers & vehicles</NavLink>
        <NavLink to="/settings">Settings</NavLink>
        <div className="soon">Billing <span>PHASE 2</span></div>
        <div className="soon">Reports <span>PHASE 2</span></div>
        <div className="soon">HR & payroll <span>PHASE 3</span></div>
        {me && (
          <div className="me">
            <strong>{me.name}</strong>
            <span className="muted">{ROLE_LABEL[me.role]}</span>
            <button onClick={async () => { await logOut(); qc.clear(); onSignOut(); }}>Sign out</button>
          </div>
        )}
      </nav>
      <main className="main">
        <Routes>
          <Route path="/" element={<Dispatch />} />
          <Route path="/book" element={<Book />} />
          <Route path="/riders" element={<Riders />} />
          <Route path="/drivers" element={<Drivers />} />
          <Route path="/settings" element={<Settings />} />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </main>
    </div>
  );
}

function SignIn({ onDone, error }: { onDone: () => void; error?: string }) {
  return (
    <div className="signin">
      <div className="card">
        <div>
          <h1>Aba Transport</h1>
          <p className="muted" style={{ margin: "4px 0 0" }}>Dispatch and booking for staff</p>
        </div>
        {error && <div className="banner t-bad">{error}</div>}
        {AUTH_MODE === "dev" ? <DevPicker onDone={onDone} /> : <CognitoForm onDone={onDone} />}
      </div>
    </div>
  );
}

function DevPicker({ onDone }: { onDone: () => void }) {
  const qc = useQueryClient();
  const { data, isLoading } = useQuery({ queryKey: ["staff-dev"], queryFn: () => api.get<Staff[]>("/staff") });
  return (
    <div className="section">
      <div className="banner t-warn">Development sign-in: pick a sample staff member to see the app as their role.</div>
      {isLoading && <p className="muted">Loading staff…</p>}
      <div className="results">
        {data?.map((u) => (
          <button key={u.id} className="result" onClick={() => { setDevUser(u.email); qc.clear(); onDone(); }}>
            <strong>{u.name}</strong><span className="muted">{ROLE_LABEL[u.role]}</span>
          </button>
        ))}
      </div>
    </div>
  );
}

function CognitoForm({ onDone }: { onDone: () => void }) {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  return (
    <form className="section" onSubmit={async (e) => {
      e.preventDefault(); setBusy(true); setErr(null);
      try { await cognitoSignIn(email.trim().toLowerCase(), password); onDone(); }
      catch (x) { setErr(x instanceof Error ? x.message : "Sign-in failed. Check your email and password."); }
      finally { setBusy(false); }
    }}>
      <label className="field"><span>Work email</span><input id="email" className="input" type="email" autoComplete="username" value={email} onChange={(e) => setEmail(e.target.value)} required /></label>
      <label className="field"><span>Password</span><input id="password" className="input" type="password" autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} required /></label>
      {err && <div className="banner t-bad">{err}</div>}
      <button className="btn primary" disabled={busy}>{busy ? "Signing in…" : "Sign in"}</button>
    </form>
  );
}
