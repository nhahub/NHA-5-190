import { useEffect, useRef, useState } from "react";
import { ArrowRight, Eye, EyeOff, Lock, Sparkles, UserPlus } from "lucide-react";
import { api } from "../api";
import type { AuthSessionResponse, DemoTemplateSummary, MetadataResponse } from "../types";

interface AuthViewProps {
  metadata: MetadataResponse;
  bannerNotice: { kind: "warning" | "error" | "info"; text: string } | null;
  onAuthenticated: (session: AuthSessionResponse, toastMessage: string) => void;
}

export function AuthView({ metadata, bannerNotice, onAuthenticated }: AuthViewProps) {
  const [mode, setMode] = useState<"login" | "register">("login");
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);

  const [submitting, setSubmitting] = useState(false);
  const [demoLoadingId, setDemoLoadingId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const mountedRef = useRef(true);
  const authReqSeqRef = useRef(0);

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
      authReqSeqRef.current += 1;
    };
  }, []);

  const minPw = metadata.auth_policy.min_password_length;

  const handleSubmit = async (event: React.FormEvent) => {
    event.preventDefault();
    setError(null);

    if (mode === "register" && !name.trim()) {
      setError("Please enter your name.");
      return;
    }
    if (!email.trim() || !email.includes("@")) {
      setError("Please enter a valid email address.");
      return;
    }
    if (mode === "register" && password.length < minPw) {
      setError(`Password must be at least ${minPw} characters long (passphrases with spaces are supported).`);
      return;
    }
    if (!password) {
      setError("Please enter your password.");
      return;
    }

    const reqSeq = ++authReqSeqRef.current;
    setSubmitting(true);
    try {
      if (mode === "register") {
        const session = await api.register({
          name: name.trim(),
          email: email.trim(),
          password,
        });
        if (!mountedRef.current || reqSeq !== authReqSeqRef.current) return;
        onAuthenticated(session, `Welcome to WARDIQ Studio, ${session.user.name}.`);
      } else {
        const session = await api.login({
          email: email.trim(),
          password,
        });
        if (!mountedRef.current || reqSeq !== authReqSeqRef.current) return;
        onAuthenticated(session, `Signed in as ${session.user.name}.`);
      }
    } catch (err) {
      if (!mountedRef.current || reqSeq !== authReqSeqRef.current) return;
      setError(err instanceof Error ? err.message : "Authentication failed. Please try again.");
    } finally {
      if (mountedRef.current && reqSeq === authReqSeqRef.current) {
        setSubmitting(false);
      }
    }
  };

  const handleTryDemo = async (tpl: DemoTemplateSummary) => {
    setError(null);
    const reqSeq = ++authReqSeqRef.current;
    setDemoLoadingId(tpl.id);
    try {
      const session = await api.startDemo(tpl.id);
      if (!mountedRef.current || reqSeq !== authReqSeqRef.current) return;
      onAuthenticated(
        session,
        `Started isolated temporary demo session for ${tpl.name}.`
      );
    } catch (err) {
      if (!mountedRef.current || reqSeq !== authReqSeqRef.current) return;
      setError(err instanceof Error ? err.message : "Could not start demo session.");
    } finally {
      if (mountedRef.current && reqSeq === authReqSeqRef.current) {
        setDemoLoadingId(null);
      }
    }
  };

  return (
    <div className="auth-shell">
      <div className="auth-grid">
        {/* Left: Editorial Intro & Isolated Try Demo Launcher */}
        <section className="auth-hero" aria-label="WARDIQ Studio overview and demo launcher">
          <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: 10 }}>
            <span style={{ fontFamily: "var(--font-serif)", fontSize: 28, fontWeight: 700, letterSpacing: "0.08em" }}>
              WARDIQ STUDIO
            </span>
            <span
              className="badge"
              style={{
                background: "rgba(255,255,255,0.14)",
                color: "#eaf5ee",
                borderColor: "rgba(255,255,255,0.22)",
              }}
            >
              Local Wardrobe Intelligence
            </span>
          </div>

          <h1 className="auth-hero-title">Private wardrobes, transparent outfit scoring.</h1>
          <p className="auth-hero-copy">
            Upload garment photos, organize your private wardrobe, rank outfits with real WARDIQ M2–M4
            pipeline modules, save favorite looks, and discover high-impact wardrobe gaps.
          </p>

          <div
            style={{
              borderTop: "1px solid rgba(255,255,255,0.16)",
              paddingTop: 18,
            }}
          >
            <div
              style={{
                display: "flex",
                alignItems: "center",
                gap: 6,
                fontSize: 11.5,
                fontWeight: 700,
                textTransform: "uppercase",
                letterSpacing: "0.1em",
                color: "#bce0cb",
                marginBottom: 8,
              }}
            >
              <Sparkles size={14} />
              Try demo (no account needed)
            </div>
            <p style={{ margin: "0 0 12px", fontSize: 12.5, color: "#cfe3d8" }}>
              Each demo opens an isolated temporary copy (expires after {metadata.auth_policy.demo_ttl_hours}h).
              Uploads, edits, and likes never affect seed data or any other visitor.
            </p>

            <div className="demo-cards-stack">
              {metadata.demo_templates.map((tpl) => {
                const busy = demoLoadingId === tpl.id;
                return (
                  <button
                    key={tpl.id}
                    type="button"
                    className="demo-launch-card"
                    disabled={demoLoadingId !== null || submitting}
                    onClick={() => handleTryDemo(tpl)}
                  >
                    <div>
                      <div style={{ fontWeight: 700, fontSize: 14 }}>
                        {tpl.name} · {tpl.subtitle}
                      </div>
                      <div style={{ fontSize: 12, color: "#cde2d6", marginTop: 2 }}>
                        {tpl.accent_hint} · {tpl.item_count} seeded garments
                      </div>
                    </div>
                    <span style={{ display: "inline-flex", alignItems: "center", gap: 5, fontSize: 12.5, fontWeight: 600 }}>
                      {busy ? "Launching…" : "Try demo"}
                      <ArrowRight size={14} />
                    </span>
                  </button>
                );
              })}
            </div>
          </div>
        </section>

        {/* Right: Sign In / Create Account Card */}
        <section className="auth-card" aria-label="Account sign in and registration">
          <div style={{ display: "flex", gap: 8, marginBottom: 20 }}>
            <button
              type="button"
              className={`btn ${mode === "login" ? "btn-primary" : ""}`}
              aria-pressed={mode === "login"}
              style={{ flex: 1 }}
              onClick={() => {
                setMode("login");
                setError(null);
              }}
            >
              <Lock size={14} />
              Sign in
            </button>
            <button
              type="button"
              className={`btn ${mode === "register" ? "btn-primary" : ""}`}
              aria-pressed={mode === "register"}
              style={{ flex: 1 }}
              onClick={() => {
                setMode("register");
                setError(null);
              }}
            >
              <UserPlus size={14} />
              Create account
            </button>
          </div>

          <h2 style={{ fontFamily: "var(--font-serif)", fontSize: 32, margin: "0 0 6px", color: "var(--green-900)" }}>
            {mode === "login" ? "Welcome back" : "Create your private wardrobe"}
          </h2>
          <p className="section-subtitle" style={{ marginBottom: 18 }}>
            {mode === "login"
              ? "Sign in to access your private wardrobe, saved outfits, and personalized rankings."
              : "Register a private WARDIQ Studio account. Standard accounts start with an empty wardrobe ready for your own photos."}
          </p>

          {bannerNotice && (
            <div
              className={
                bannerNotice.kind === "error"
                  ? "alert-error"
                  : bannerNotice.kind === "warning"
                  ? "alert-warning"
                  : "alert-info"
              }
              role="alert"
            >
              {bannerNotice.text}
            </div>
          )}

          {error && (
            <div className="alert-error" role="alert">
              {error}
            </div>
          )}

          <form onSubmit={handleSubmit} noValidate>
            {mode === "register" && (
              <div className="field-group">
                <label className="field-label" htmlFor="auth-name">
                  Full name
                </label>
                <input
                  id="auth-name"
                  type="text"
                  className="text-input"
                  autoComplete="name"
                  maxLength={80}
                  placeholder="e.g. Salma Hassan"
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  required
                />
              </div>
            )}

            <div className="field-group">
              <label className="field-label" htmlFor="auth-email">
                Email address
              </label>
              <input
                id="auth-email"
                type="email"
                className="text-input"
                autoComplete="email"
                maxLength={254}
                placeholder="you@example.com"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                required
              />
            </div>

            <div className="field-group">
              <label className="field-label" htmlFor="auth-password">
                Password
              </label>
              <div className="password-wrap">
                <input
                  id="auth-password"
                  type={showPassword ? "text" : "password"}
                  className="text-input"
                  autoComplete={mode === "login" ? "current-password" : "new-password"}
                  maxLength={metadata.auth_policy.max_password_length}
                  placeholder={
                    mode === "register"
                      ? `At least ${minPw} characters (passphrases welcome)`
                      : "Enter your password"
                  }
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  required
                />
                <button
                  type="button"
                  className="password-toggle"
                  onClick={() => setShowPassword((prev) => !prev)}
                  aria-label={showPassword ? "Hide password" : "Show password"}
                >
                  {showPassword ? <EyeOff size={16} /> : <Eye size={16} />}
                </button>
              </div>
              {mode === "register" && (
                <span className="field-hint">
                  Minimum {minPw} characters. Long passphrases with spaces are supported and hashed with Argon2id.
                </span>
              )}
            </div>

            <button
              type="submit"
              className="btn btn-primary"
              style={{ width: "100%", padding: "11px 16px", marginTop: 6 }}
              disabled={submitting || demoLoadingId !== null}
            >
              {submitting
                ? mode === "login"
                  ? "Signing in…"
                  : "Creating account…"
                : mode === "login"
                ? "Sign in"
                : "Create account"}
            </button>
          </form>

          <p style={{ margin: "16px 0 0", fontSize: 12, color: "var(--ink-muted)", lineHeight: 1.5 }}>
            {metadata.auth_policy.email_recovery_note}
          </p>
        </section>
      </div>
    </div>
  );
}
