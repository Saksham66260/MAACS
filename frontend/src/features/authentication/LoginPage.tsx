import { useEffect, useState, type FormEvent } from "react";
import { Navigate, useLocation, useNavigate } from "react-router-dom";
import { Icon } from "@/components/Icon";
import { useAuth } from "@/hooks/useAuth";
import { api } from "@/services/api";

export function LoginPage() {
  const { user, login, register } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const [mode, setMode] = useState<"login" | "register">("login");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [fullName, setFullName] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [allowRegistration, setAllowRegistration] = useState(false);

  useEffect(() => {
    api.authConfig().then((cfg) => setAllowRegistration(cfg.allow_registration)).catch(() => undefined);
  }, []);

  if (user) {
    const target = (location.state as { from?: string } | null)?.from ?? "/";
    return <Navigate to={target} replace />;
  }

  async function submit(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      if (mode === "login") await login(email.trim(), password);
      else await register(email.trim(), fullName.trim(), password);
      navigate((location.state as { from?: string } | null)?.from ?? "/", { replace: true });
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : "Sign-in failed");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="login">
      <section className="login-art">
        <div className="login-art-inner">
          <svg viewBox="0 0 400 300" className="login-figure" aria-hidden="true">
            <defs>
              <radialGradient id="g" cx="50%" cy="45%" r="60%">
                <stop offset="0%" stopColor="#1f4f56" />
                <stop offset="100%" stopColor="#0b1f24" />
              </radialGradient>
            </defs>
            <path d="M200 20 L380 280 L20 280 Z" fill="url(#g)" opacity="0.9" />
            <ellipse cx="200" cy="185" rx="78" ry="60" fill="none" stroke="#2dd4bf" strokeWidth="3" strokeDasharray="6 5" />
            <line x1="122" y1="185" x2="278" y2="185" stroke="#e2e8f0" strokeOpacity="0.5" />
            <line x1="200" y1="125" x2="200" y2="245" stroke="#e2e8f0" strokeOpacity="0.5" />
            <path d="M228 170 q14 -6 22 6" stroke="#f472b6" strokeWidth="3" fill="none" />
            <circle cx="200" cy="185" r="4" fill="#fbbf24" />
          </svg>
          <h1>Maternal Assistive AI Care System</h1>
          <p>Automated fetal plane classification, biometry, uncertainty estimation and explainable reporting for prenatal ultrasound.</p>
          <ul className="login-points">
            <li>
              <Icon name="check" size={16} /> Plane &amp; brain subplane classification with MC Dropout uncertainty
            </li>
            <li>
              <Icon name="check" size={16} /> HC, BPD, OFD, AC and LVW biometry with INTERGROWTH-21st z-scores
            </li>
            <li>
              <Icon name="check" size={16} /> Grad-CAM++ explanations and clinician-approved PDF/DOCX reports
            </li>
          </ul>
        </div>
      </section>
      <section className="login-panel">
        <form className="login-card" onSubmit={submit}>
          <h2>{mode === "login" ? "Sign in" : "Create account"}</h2>
          <p className="muted">{mode === "login" ? "Use your MAACS clinical account." : "New accounts start with the sonographer role."}</p>
          {mode === "register" && (
            <label className="field">
              <span className="field-label">Full name</span>
              <input value={fullName} onChange={(e) => setFullName(e.target.value)} required minLength={2} autoComplete="name" />
            </label>
          )}
          <label className="field">
            <span className="field-label">Email</span>
            <input type="email" value={email} onChange={(e) => setEmail(e.target.value)} required autoComplete="username" autoFocus />
          </label>
          <label className="field">
            <span className="field-label">Password</span>
            <input type="password" value={password} onChange={(e) => setPassword(e.target.value)} required autoComplete={mode === "login" ? "current-password" : "new-password"} />
          </label>
          {error && <div className="alert alert-error">{error}</div>}
          <button className="btn btn-primary btn-block" disabled={busy}>
            {busy ? "Please wait..." : mode === "login" ? "Sign in" : "Create account"}
          </button>
          {allowRegistration && (
            <button type="button" className="link-btn" onClick={() => setMode(mode === "login" ? "register" : "login")}>
              {mode === "login" ? "Need an account? Register" : "Have an account? Sign in"}
            </button>
          )}
          <div className="login-foot">For clinical decision support only. Outputs require review by a qualified clinician.</div>
        </form>
      </section>
    </div>
  );
}
