import { useEffect, useState, type FormEvent } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { NavLink, Navigate, Route, Routes } from "react-router-dom";
import { api } from "./api";
import {
  AUTH_MODE, cognitoConfirm, cognitoSignIn, finishReset, friendlyAuthError, isSignedIn, keepSignedIn, logOut, sendResetCode, setDevUser, setKeepSignedIn,
  type SignInStep,
} from "./auth";
import { ROLE_LABEL } from "./format";
import { useMe, useSummary } from "./hooks";
import type { Staff } from "./types";
import Dispatch from "./pages/Dispatch";
import Book from "./pages/Book";
import Riders from "./pages/Riders";
import Drivers from "./pages/Drivers";
import Settings from "./pages/Settings";

const HELP_URL = import.meta.env.VITE_HELP_URL || "https://training.abatransport.app";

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
        <div className="brand"><img src="/brand/aba-logo.png" alt="Aba Transport" /></div>
        <NavLink to="/" end>Dispatch {!!s?.unclaimed_alerts && <span className="count" title="Unclaimed rides needing attention">{s.unclaimed_alerts}</span>}</NavLink>
        <NavLink to="/book">Book a ride</NavLink>
        <NavLink to="/riders">Riders</NavLink>
        <NavLink to="/drivers">Drivers & vehicles</NavLink>
        <NavLink to="/settings">Settings</NavLink>
        <div className="soon">Billing <span>PHASE 2</span></div>
        <div className="soon">Reports <span>PHASE 2</span></div>
        <div className="soon">HR & payroll <span>PHASE 3</span></div>
        <a className="help" href={HELP_URL} target="_blank" rel="noopener noreferrer">Help & guides</a>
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
      <div className="signin-card">
        <img className="signin-logo" src="/brand/aba-logo.png" alt="Aba Transport" />
        <p className="signin-sub">Dispatch and booking for staff</p>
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

type Stage = "signIn" | "newPassword" | "totp" | "forgot" | "reset";

function CognitoForm({ onDone }: { onDone: () => void }) {
  const [stage, setStage] = useState<Stage>("signIn");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [password2, setPassword2] = useState("");
  const [code, setCode] = useState("");
  const [err, setErr] = useState<string | null>(null);
  const [note, setNote] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [show, setShow] = useState(false);
  const [keep, setKeep] = useState(keepSignedIn);
  const pwType = show ? "text" : "password";
  const showBox = (
    <label className="check"><input type="checkbox" checked={show} onChange={(e) => setShow(e.target.checked)} /> Show password</label>
  );

  const go = (step: SignInStep) => {
    setPassword(""); setPassword2(""); setCode("");
    if (step === "done") onDone(); else setStage(step);
  };
  const run = (fn: () => Promise<void>) => async (e: FormEvent) => {
    e.preventDefault(); setBusy(true); setErr(null); setNote(null);
    try { await fn(); } catch (x) { setErr(friendlyAuthError(x)); } finally { setBusy(false); }
  };
  const mail = () => email.trim().toLowerCase();
  const samePasswords = () => { if (password !== password2) throw new Error("The two passwords don't match."); };
  const back = <button type="button" className="linkish" onClick={() => { setStage("signIn"); setErr(null); }}>Back to sign in</button>;
  const messages = <>{note && <div className="banner t-good">{note}</div>}{err && <div className="banner t-bad">{err}</div>}</>;

  if (stage === "newPassword") return (
    <form className="section" onSubmit={run(async () => { samePasswords(); go(await cognitoConfirm(password)); })}>
      <h2>Choose your password</h2>
      <p className="muted">This is your first sign-in. Replace the temporary password from your invite email with your own. Use at least 12 characters, with upper and lower case letters and a number.</p>
      <input type="email" autoComplete="username" value={mail()} readOnly hidden />
      <label className="field"><span>New password</span><input className="input" type={pwType} autoComplete="new-password" minLength={12} value={password} onChange={(e) => setPassword(e.target.value)} required autoFocus /></label>
      <label className="field"><span>Repeat new password</span><input className="input" type={pwType} autoComplete="new-password" minLength={12} value={password2} onChange={(e) => setPassword2(e.target.value)} required /></label>
      {showBox}
      {messages}
      <button className="btn primary" disabled={busy}>{busy ? "Saving…" : "Save password and sign in"}</button>
    </form>
  );

  if (stage === "totp") return (
    <form className="section" onSubmit={run(async () => go(await cognitoConfirm(code.trim())))}>
      <h2>Authenticator code</h2>
      <p className="muted">Enter the 6-digit code from your authenticator app.</p>
      <label className="field"><span>Code</span><input className="input mono" inputMode="numeric" autoComplete="one-time-code" pattern="[0-9]{6}" maxLength={6} value={code} onChange={(e) => setCode(e.target.value)} required autoFocus /></label>
      {messages}
      <button className="btn primary" disabled={busy}>{busy ? "Checking…" : "Sign in"}</button>
      {back}
    </form>
  );

  if (stage === "forgot") return (
    <form className="section" onSubmit={run(async () => { await sendResetCode(mail()); setStage("reset"); setNote(`If ${mail()} has an account, a reset code is on its way.`); })}>
      <h2>Reset your password</h2>
      <p className="muted">We'll email you a code. If you haven't signed in yet, use the temporary password from your invite email instead. If it has expired, ask an admin to resend the invite.</p>
      <label className="field"><span>Work email</span><input className="input" type="email" autoComplete="username" value={email} onChange={(e) => setEmail(e.target.value)} required autoFocus /></label>
      {messages}
      <button className="btn primary" disabled={busy}>{busy ? "Sending…" : "Email me a code"}</button>
      {back}
    </form>
  );

  if (stage === "reset") return (
    <form className="section" onSubmit={run(async () => {
      samePasswords(); await finishReset(mail(), code.trim(), password);
      setStage("signIn"); setPassword(""); setPassword2(""); setCode(""); setNote("Password changed. Sign in with your new password.");
    })}>
      <h2>Set a new password</h2>
      <label className="field"><span>Code from the email</span><input className="input mono" inputMode="numeric" autoComplete="one-time-code" value={code} onChange={(e) => setCode(e.target.value)} required autoFocus /></label>
      <label className="field"><span>New password</span><input className="input" type={pwType} autoComplete="new-password" minLength={12} value={password} onChange={(e) => setPassword(e.target.value)} required /></label>
      <label className="field"><span>Repeat new password</span><input className="input" type={pwType} autoComplete="new-password" minLength={12} value={password2} onChange={(e) => setPassword2(e.target.value)} required /></label>
      {showBox}
      {messages}
      <button className="btn primary" disabled={busy}>{busy ? "Saving…" : "Change password"}</button>
      {back}
    </form>
  );

  return (
    <form className="section" onSubmit={run(async () => { setKeepSignedIn(keep); go(await cognitoSignIn(mail(), password)); })}>
      <label className="field"><span>Work email</span><input id="email" className="input" type="email" autoComplete="username" value={email} onChange={(e) => setEmail(e.target.value)} required /></label>
      <label className="field"><span>Password</span><input id="password" className="input" type={pwType} autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} required /></label>
      <div className="checks">
        {showBox}
        <label className="check"><input type="checkbox" checked={keep} onChange={(e) => setKeep(e.target.checked)} /> Keep me signed in</label>
      </div>
      <p className="hint">First time? Use the temporary password from your invite email. You'll choose your own next.</p>
      {messages}
      <button className="btn primary" disabled={busy}>{busy ? "Signing in…" : "Sign in"}</button>
      <button type="button" className="linkish" onClick={() => { setStage("forgot"); setErr(null); setNote(null); }}>Forgot password?</button>
    </form>
  );
}
