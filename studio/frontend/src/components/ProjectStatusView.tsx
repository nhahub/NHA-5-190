import { CheckCircle2, Clock, FlaskConical, Plug } from "lucide-react";
import type { CapabilityStatusItem, ProjectStatusResponse } from "../types";

interface ProjectStatusViewProps {
  status: ProjectStatusResponse | null;
  loading: boolean;
  error: string | null;
  onRetry?: () => void;
}

function StatusBadge({ status, label }: { status: CapabilityStatusItem["status"]; label: string }) {
  if (status === "connected_wardiq") {
    return <span className="badge badge-wardiq">{label}</span>;
  }
  if (status === "demo_rules") {
    return <span className="badge badge-demo">{label}</span>;
  }
  return <span className="badge badge-waiting">{label}</span>;
}

export function ProjectStatusView({ status, loading, error, onRetry }: ProjectStatusViewProps) {
  if (loading && !status) {
    return <div className="state-card">Loading backend pipeline status…</div>;
  }

  if (error) {
    return (
      <div
        className="alert-error"
        role="alert"
        style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: 12, flexWrap: "wrap" }}
      >
        <span>{error}</span>
        {onRetry && (
          <button type="button" className="btn btn-sm" onClick={onRetry}>
            Retry
          </button>
        )}
      </div>
    );
  }

  if (!status) return null;

  const connected = status.capabilities.filter((c) => c.status === "connected_wardiq");
  const demo = status.capabilities.filter((c) => c.status === "demo_rules");
  const waiting = status.capabilities.filter((c) => c.status === "waiting_artifact");

  return (
    <section aria-label="WARDIQ project integration status">
      <div className="section-header">
        <div>
          <h1 className="editorial-title">Pipeline &amp; Project Status</h1>
          <p className="section-subtitle">
            Derived live from backend configuration (<code>GET /api/status</code>). Labels distinguish trained (provisional), rule-based, manual, demo-fallback, and unavailable outputs.
          </p>
        </div>
        <span className="badge badge-wardiq">
          Adapter: {status.adapter_provider} · Schema v{status.schema_version}
        </span>
      </div>

      <div className="alert-info" role="note">
        <strong>Measurement transparency:</strong> Missing preference, context, and WUS signals remain{" "}
        <code>null</code> rather than being imputed. Provisional M3 Logistic Regression probabilities are uncalibrated
        co-occurrence estimates, WUS uses proposed starting weights (<code>configs/m4/wus.json</code>), and wardrobe
        gaps simulate synthetic category additions rather than real retail products.
      </div>

      <div className="status-summary-grid tabular">
        <div className="status-kpi">
          <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between" }}>
            <span className="status-kpi-num">{connected.length}</span>
            <CheckCircle2 size={22} style={{ color: "var(--green-700)" }} />
          </div>
          <div className="status-kpi-label">Connected to WARDIQ project code</div>
        </div>

        <div className="status-kpi">
          <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between" }}>
            <span className="status-kpi-num">{demo.length}</span>
            <FlaskConical size={22} style={{ color: "var(--amber-ink)" }} />
          </div>
          <div className="status-kpi-label">Deterministic Demo scoring rules</div>
        </div>

        <div className="status-kpi">
          <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between" }}>
            <span className="status-kpi-num">{waiting.length}</span>
            <Clock size={22} style={{ color: "var(--slate-ink)" }} />
          </div>
          <div className="status-kpi-label">Waiting for model artifacts / M5</div>
        </div>
      </div>

      <div className="status-group">
        <h2 className="status-group-title">Connected to WARDIQ Code</h2>
        <div className="capability-grid">
          {connected.map((cap) => (
            <article key={cap.id} className="capability-card">
              <div className="capability-top">
                <span className="capability-name">
                  {cap.milestone} · {cap.name}
                </span>
                <StatusBadge status={cap.status} label={cap.status_label} />
              </div>
              <div className="capability-module">{cap.module_or_provider}</div>
              <p className="capability-detail">{cap.detail}</p>
            </article>
          ))}
        </div>
      </div>

      <div className="status-group">
        <h2 className="status-group-title">Deterministic Demo Scoring</h2>
        <div className="capability-grid">
          {demo.map((cap) => (
            <article key={cap.id} className="capability-card">
              <div className="capability-top">
                <span className="capability-name">
                  {cap.milestone} · {cap.name}
                </span>
                <StatusBadge status={cap.status} label={cap.status_label} />
              </div>
              <div className="capability-module">{cap.module_or_provider}</div>
              <p className="capability-detail">{cap.detail}</p>
            </article>
          ))}
        </div>
      </div>

      <div className="status-group">
        <h2 className="status-group-title">Waiting for Model Artifacts / Team Handoff</h2>
        <div className="capability-grid">
          {waiting.map((cap) => (
            <article key={cap.id} className="capability-card">
              <div className="capability-top">
                <span className="capability-name">
                  {cap.milestone} · {cap.name}
                </span>
                <StatusBadge status={cap.status} label={cap.status_label} />
              </div>
              <div className="capability-module">{cap.module_or_provider}</div>
              <p className="capability-detail">{cap.detail}</p>
            </article>
          ))}
        </div>
      </div>

      <div className="panel" style={{ padding: 20 }}>
        <div style={{ display: "flex", alignItems: "center", gap: 8, marginBottom: 8 }}>
          <Plug size={17} style={{ color: "var(--green-800)" }} />
          <strong style={{ fontSize: 15 }}>M5 Integration Boundary &amp; Runtime Details</strong>
        </div>
        <p style={{ margin: "0 0 12px", color: "var(--ink-secondary)", fontSize: 13 }}>
          {status.m5_swap_instructions}
        </p>
        <div
          style={{
            display: "grid",
            gridTemplateColumns: "repeat(auto-fit, minmax(260px, 1fr))",
            gap: 12,
            padding: 12,
            borderRadius: 12,
            background: "var(--bg-canvas)",
            fontSize: 12.5,
          }}
        >
          <div>
            <strong>WARDIQ package loaded from:</strong>
            <div className="capability-module" style={{ marginTop: 4 }}>
              {status.wardiq_package_path ?? "Not detected"}
            </div>
          </div>
          <div>
            <strong>Storage &amp; SQLite store (v{status.schema_version}):</strong>
            <div style={{ marginTop: 4, color: "var(--ink-secondary)" }} className="tabular">
              Storage: <strong>{status.storage_backend}</strong> · {status.counts.registered_users ?? 0} registered
              users · {status.counts.active_demo_sessions ?? 0} active demos · {status.counts.wardrobe_items ?? 0}{" "}
              garments · {status.counts.saved_outfits ?? 0} saved outfits
            </div>
          </div>
        </div>
      </div>
    </section>
  );
}
