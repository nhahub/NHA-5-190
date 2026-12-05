import { useCallback, useEffect, useState } from "react";
import {
  Activity,
  ArrowLeft,
  Ban,
  CheckCircle2,
  ClipboardList,
  Eye,
  Search,
  Shield,
  Users,
  X,
} from "lucide-react";
import { api } from "../api";
import type {
  AdminAuditEventRecord,
  AdminUserDetailResponse,
  AdminUserSummary,
  CategoryMeta,
  ProjectStatusResponse,
} from "../types";
import { ProjectStatusView } from "./ProjectStatusView";

interface AdminViewProps {
  currentAdminId: string;
  categories: CategoryMeta[];
}

function fmtDate(iso: string | null): string {
  if (!iso) return "—";
  try {
    return new Date(iso).toLocaleString();
  } catch {
    return iso;
  }
}

export function AdminView({ currentAdminId, categories }: AdminViewProps) {
  const [subTab, setSubTab] = useState<"users" | "audit" | "status">("users");
  const [users, setUsers] = useState<AdminUserSummary[]>([]);
  const [auditEvents, setAuditEvents] = useState<AdminAuditEventRecord[]>([]);
  const [projectStatus, setProjectStatus] = useState<ProjectStatusResponse | null>(null);

  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState("all");
  const [kindFilter, setKindFilter] = useState("registered");

  const [selectedUserId, setSelectedUserId] = useState<string | null>(null);
  const [userDetail, setUserDetail] = useState<AdminUserDetailResponse | null>(null);

  const [loading, setLoading] = useState(false);
  const [detailLoading, setDetailLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [successMsg, setSuccessMsg] = useState<string | null>(null);

  const [disableModalUser, setDisableModalUser] = useState<AdminUserSummary | null>(null);
  const [disableReason, setDisableReason] = useState("");
  const [reactivateModalUser, setReactivateModalUser] = useState<AdminUserSummary | null>(null);
  const [reactivateReason, setReactivateReason] = useState("Reactivated by administrator");
  const [actionBusy, setActionBusy] = useState(false);

  const catLabels = Object.fromEntries(categories.map((c) => [c.id, c.label]));

  const loadUsers = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const list = await api.adminListUsers({
        q: search.trim() || undefined,
        status: statusFilter,
        kind: kindFilter,
      });
      setUsers(list);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not load users.");
    } finally {
      setLoading(false);
    }
  }, [search, statusFilter, kindFilter]);

  const loadAudit = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const rows = await api.adminListAudit(100);
      setAuditEvents(rows);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not load audit trail.");
    } finally {
      setLoading(false);
    }
  }, []);

  const loadStatus = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const st = await api.adminGetStatus();
      setProjectStatus(st);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not load project status.");
    } finally {
      setLoading(false);
    }
  }, []);

  const loadUserDetail = useCallback(async (userId: string) => {
    setSelectedUserId(userId);
    setDetailLoading(true);
    setError(null);
    try {
      const detail = await api.adminGetUserDetail(userId);
      setUserDetail(detail);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not load user detail.");
    } finally {
      setDetailLoading(false);
    }
  }, []);

  useEffect(() => {
    if (subTab === "users") loadUsers();
    else if (subTab === "audit") loadAudit();
    else if (subTab === "status") loadStatus();
  }, [subTab, loadUsers, loadAudit, loadStatus]);

  useEffect(() => {
    if (!disableModalUser && !reactivateModalUser) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape" && !actionBusy) {
        setDisableModalUser(null);
        setReactivateModalUser(null);
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [disableModalUser, reactivateModalUser, actionBusy]);

  const handleConfirmDisable = async (event: React.FormEvent) => {
    event.preventDefault();
    if (!disableModalUser) return;
    if (disableReason.trim().length < 3) {
      setError("Please enter a reason (at least 3 characters) when disabling an account.");
      return;
    }
    setActionBusy(true);
    setError(null);
    setSuccessMsg(null);
    try {
      const updated = await api.adminDisableUser(disableModalUser.id, disableReason.trim());
      setDisableModalUser(null);
      setDisableReason("");
      setSuccessMsg(
        `Disabled account "${updated.name}" (${updated.email}). All active sessions were revoked immediately.`
      );
      await loadUsers();
      if (selectedUserId === updated.id) await loadUserDetail(updated.id);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not disable account.");
    } finally {
      setActionBusy(false);
    }
  };

  const handleConfirmReactivate = async (event: React.FormEvent) => {
    event.preventDefault();
    if (!reactivateModalUser) return;
    setActionBusy(true);
    setError(null);
    setSuccessMsg(null);
    try {
      const updated = await api.adminReactivateUser(
        reactivateModalUser.id,
        reactivateReason.trim() || "Reactivated by administrator"
      );
      setReactivateModalUser(null);
      setReactivateReason("Reactivated by administrator");
      setSuccessMsg(`Reactivated account "${updated.name}" (${updated.email}).`);
      await loadUsers();
      if (selectedUserId === updated.id) await loadUserDetail(updated.id);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not reactivate account.");
    } finally {
      setActionBusy(false);
    }
  };

  return (
    <section aria-label="WARDIQ Studio Admin Dashboard">
      <div className="section-header">
        <div>
          <h1 className="editorial-title">Admin Dashboard</h1>
          <p className="section-subtitle">
            Read-only inspection of user wardrobes, photos, saved outfits, and feedback, plus audited account lifecycle controls.
          </p>
        </div>

        <div className="nav-tabs" role="tablist" aria-label="Admin sections">
          <button
            type="button"
            role="tab"
            aria-selected={subTab === "users"}
            className={`nav-tab ${subTab === "users" ? "active" : ""}`}
            onClick={() => {
              setSubTab("users");
              setSelectedUserId(null);
              setUserDetail(null);
            }}
          >
            <Users size={14} />
            Users
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={subTab === "audit"}
            className={`nav-tab ${subTab === "audit" ? "active" : ""}`}
            onClick={() => setSubTab("audit")}
          >
            <ClipboardList size={14} />
            Audit Log
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={subTab === "status"}
            className={`nav-tab ${subTab === "status" ? "active" : ""}`}
            onClick={() => setSubTab("status")}
          >
            <Activity size={14} />
            Project Status
          </button>
        </div>
      </div>

      {successMsg && (
        <div className="alert-success" role="status">
          {successMsg}
        </div>
      )}
      {error && (
        <div className="alert-error" role="alert">
          {error}
        </div>
      )}

      {/* USERS TAB: Detail view OR List view */}
      {subTab === "users" && selectedUserId ? (
        <div>
          <button
            type="button"
            className="btn btn-sm"
            style={{ marginBottom: 16 }}
            onClick={() => {
              setSelectedUserId(null);
              setUserDetail(null);
            }}
          >
            <ArrowLeft size={14} />
            Back to all users
          </button>

          {detailLoading || !userDetail ? (
            <div className="state-card">Loading user record…</div>
          ) : (
            <div style={{ display: "grid", gap: 18 }}>
              <div className="panel" style={{ padding: 20 }}>
                <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start", gap: 14, flexWrap: "wrap" }}>
                  <div>
                    <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
                      <h2 style={{ margin: 0, fontFamily: "var(--font-serif)", fontSize: 30, color: "var(--green-900)" }}>
                        {userDetail.user.name}
                      </h2>
                      <span className={`badge ${userDetail.user.status === "active" ? "badge-wardiq" : "badge-move-down"}`}>
                        {userDetail.user.status}
                      </span>
                      {userDetail.user.role === "admin" && (
                        <span className="badge badge-demo">
                          <Shield size={11} /> Admin
                        </span>
                      )}
                      <span className="badge badge-waiting">{userDetail.user.account_kind}</span>
                    </div>
                    <div style={{ color: "var(--ink-secondary)", marginTop: 4 }}>{userDetail.user.email}</div>
                    <div style={{ fontSize: 12, color: "var(--ink-muted)", marginTop: 6 }}>
                      Registered: {fmtDate(userDetail.user.created_at)} · Last login:{" "}
                      {fmtDate(userDetail.user.last_login_at)} · Active sessions:{" "}
                      <strong>{userDetail.user.active_sessions}</strong>
                    </div>
                    {userDetail.user.disabled_reason && (
                      <div className="alert-warning" style={{ marginTop: 10, marginBottom: 0 }}>
                        <strong>Disabled reason:</strong> {userDetail.user.disabled_reason} (
                        {fmtDate(userDetail.user.disabled_at)})
                      </div>
                    )}
                  </div>

                  <div style={{ display: "flex", gap: 8 }}>
                    {userDetail.user.status === "active" ? (
                      <button
                        type="button"
                        className="btn btn-danger btn-sm"
                        onClick={() => {
                          setDisableModalUser(userDetail.user);
                          setDisableReason("");
                        }}
                      >
                        <Ban size={14} />
                        Disable account
                      </button>
                    ) : userDetail.user.account_kind !== "legacy_archive" ? (
                      <button
                        type="button"
                        className="btn btn-primary btn-sm"
                        onClick={() => {
                          setReactivateModalUser(userDetail.user);
                          setReactivateReason("Reactivated by administrator");
                        }}
                      >
                        <CheckCircle2 size={14} />
                        Reactivate account
                      </button>
                    ) : null}
                  </div>
                </div>

                <div
                  style={{
                    marginTop: 14,
                    paddingTop: 14,
                    borderTop: "1px solid var(--border-subtle)",
                    display: "flex",
                    gap: 16,
                    flexWrap: "wrap",
                    fontSize: 12.5,
                    color: "var(--ink-secondary)",
                  }}
                >
                  <span>
                    <strong>Default occasion:</strong> {userDetail.preferences.default_occasion}
                  </span>
                  <span>
                    <strong>Preferred occasions:</strong>{" "}
                    {userDetail.preferences.preferred_occasions.join(", ") || "—"}
                  </span>
                  <span>
                    <strong>Style preferences:</strong>{" "}
                    {userDetail.preferences.style_preferences.join(", ") || "None set"}
                  </span>
                </div>
              </div>

              {/* Read-only Wardrobe Grid */}
              <div className="panel" style={{ padding: 20 }}>
                <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 14 }}>
                  <h3 style={{ margin: 0 }}>
                    Wardrobe ({userDetail.wardrobe_items.length} garments · read-only)
                  </h3>
                  <span className="badge badge-waiting">Read-only admin view</span>
                </div>
                {userDetail.wardrobe_items.length === 0 ? (
                  <p style={{ margin: 0, color: "var(--ink-muted)" }}>No uploaded garments.</p>
                ) : (
                  <div className="wardrobe-grid">
                    {userDetail.wardrobe_items.map((item) => (
                      <article key={item.id} className="garment-card">
                        <div className="garment-thumb-box">
                          <img src={item.photo_url} alt={item.name} className="garment-thumb" loading="lazy" />
                          <span className="garment-cat-pill">
                            {catLabels[item.category] ?? item.category}
                          </span>
                        </div>
                        <div className="garment-body">
                          <h4 className="garment-title">{item.name}</h4>
                          <div className="color-label-text">
                            Color: <strong>{item.dominant_color_name}</strong> · Source: {item.category_source}
                          </div>
                        </div>
                      </article>
                    ))}
                  </div>
                )}
              </div>

              {/* Saved Outfits & Feedback History */}
              <div className="settings-grid">
                <div className="panel" style={{ padding: 20 }}>
                  <h3 style={{ margin: "0 0 12px" }}>
                    Saved Outfits ({userDetail.saved_outfits.length})
                  </h3>
                  {userDetail.saved_outfits.length === 0 ? (
                    <p style={{ margin: 0, color: "var(--ink-muted)" }}>No saved outfits.</p>
                  ) : (
                    <div style={{ display: "grid", gap: 10 }}>
                      {userDetail.saved_outfits.map((so) => (
                        <div
                          key={so.id}
                          style={{
                            padding: 12,
                            borderRadius: 10,
                            background: "var(--bg-canvas)",
                            border: "1px solid var(--border-subtle)",
                          }}
                        >
                          <div style={{ fontWeight: 700 }}>{so.name}</div>
                          <div style={{ fontSize: 12, color: "var(--ink-muted)" }}>
                            {so.occasion} · {so.pieces.map((p) => p.name).join(" + ")}
                          </div>
                          {so.has_missing_items && (
                            <div style={{ fontSize: 11.5, color: "var(--amber-ink)", marginTop: 4 }}>
                              Missing removed garment(s): {so.missing_item_names.join(", ")}
                            </div>
                          )}
                        </div>
                      ))}
                    </div>
                  )}
                </div>

                <div className="panel" style={{ padding: 20 }}>
                  <h3 style={{ margin: "0 0 12px" }}>
                    Feedback History ({userDetail.feedback_events.length})
                  </h3>
                  {userDetail.feedback_events.length === 0 ? (
                    <p style={{ margin: 0, color: "var(--ink-muted)" }}>No like/dislike events recorded.</p>
                  ) : (
                    <div style={{ display: "grid", gap: 8, maxHeight: 300, overflowY: "auto" }}>
                      {userDetail.feedback_events.map((ev) => (
                        <div
                          key={ev.event_id}
                          style={{
                            display: "flex",
                            justifyContent: "space-between",
                            gap: 8,
                            fontSize: 12.5,
                            paddingBottom: 6,
                            borderBottom: "1px solid var(--border-subtle)",
                          }}
                        >
                          <span>
                            <span
                              className={`badge ${
                                ev.action === "like"
                                  ? "badge-move-up"
                                  : ev.action === "dislike"
                                  ? "badge-move-down"
                                  : "badge-move-same"
                              }`}
                            >
                              {ev.action}
                            </span>{" "}
                            <span className="outfit-id-code">{ev.target_id}</span>
                          </span>
                          <span style={{ color: "var(--ink-muted)", fontSize: 11.5 }}>
                            {fmtDate(ev.occurred_at)}
                          </span>
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              </div>
            </div>
          )}
        </div>
      ) : subTab === "users" ? (
        <div>
          <div className="wardrobe-toolbar admin-toolbar">
            <div style={{ position: "relative" }}>
              <Search
                size={15}
                style={{
                  position: "absolute",
                  left: 11,
                  top: "50%",
                  transform: "translateY(-50%)",
                  color: "var(--ink-muted)",
                }}
              />
              <input
                type="search"
                className="text-input"
                style={{ paddingLeft: 34 }}
                placeholder="Search users by name or email…"
                value={search}
                onChange={(e) => setSearch(e.target.value)}
              />
            </div>

            <select
              className="select-input"
              aria-label="Filter users by status"
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value)}
            >
              <option value="all">All statuses</option>
              <option value="active">Active</option>
              <option value="disabled">Disabled</option>
            </select>

            <select
              className="select-input"
              aria-label="Filter users by account type"
              value={kindFilter}
              onChange={(e) => setKindFilter(e.target.value)}
            >
              <option value="registered">Registered accounts</option>
              <option value="demo">Temporary demo sessions</option>
              <option value="legacy_archive">Migrated v1 archives</option>
              <option value="all">All account kinds</option>
            </select>

            <button type="button" className="btn btn-sm" onClick={loadUsers}>
              Refresh
            </button>
          </div>

          {loading ? (
            <div className="state-card">Loading users…</div>
          ) : users.length === 0 ? (
            <div className="state-card">No users match the current search and filters.</div>
          ) : (
            <div className="data-table-wrap">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>User</th>
                    <th>Status</th>
                    <th>Registered</th>
                    <th>Activity</th>
                    <th style={{ textAlign: "right" }}>Actions</th>
                  </tr>
                </thead>
                <tbody>
                  {users.map((u) => (
                    <tr key={u.id}>
                      <td>
                        <div style={{ fontWeight: 700, display: "flex", alignItems: "center", gap: 6 }}>
                          {u.name}
                          {u.role === "admin" && <span className="badge badge-demo">Admin</span>}
                          {u.id === currentAdminId && <span className="badge badge-wardiq">You</span>}
                        </div>
                        <div style={{ fontSize: 12, color: "var(--ink-muted)" }}>{u.email}</div>
                      </td>
                      <td>
                        <span className={`badge ${u.status === "active" ? "badge-wardiq" : "badge-move-down"}`}>
                          {u.status}
                        </span>
                        {u.disabled_reason && (
                          <div style={{ fontSize: 11.5, color: "var(--ink-muted)", marginTop: 3 }}>
                            {u.disabled_reason}
                          </div>
                        )}
                      </td>
                      <td style={{ fontSize: 12, color: "var(--ink-secondary)" }}>{fmtDate(u.created_at)}</td>
                      <td className="tabular" style={{ fontSize: 12.5 }}>
                        <strong>{u.wardrobe_count}</strong> items · <strong>{u.saved_outfit_count}</strong> saved ·{" "}
                        <strong>{u.feedback_count}</strong> rated
                      </td>
                      <td style={{ textAlign: "right" }}>
                        <div style={{ display: "inline-flex", gap: 6 }}>
                          <button
                            type="button"
                            className="btn btn-sm"
                            onClick={() => loadUserDetail(u.id)}
                          >
                            <Eye size={13} />
                            Inspect
                          </button>
                          {u.status === "active" ? (
                            <button
                              type="button"
                              className="btn btn-danger btn-sm"
                              onClick={() => {
                                setDisableModalUser(u);
                                setDisableReason("");
                              }}
                            >
                              Disable
                            </button>
                          ) : u.account_kind !== "legacy_archive" ? (
                            <button
                              type="button"
                              className="btn btn-primary btn-sm"
                              onClick={() => {
                                setReactivateModalUser(u);
                                setReactivateReason("Reactivated by administrator");
                              }}
                            >
                              Reactivate
                            </button>
                          ) : null}
                        </div>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      ) : null}

      {/* AUDIT LOG TAB */}
      {subTab === "audit" && (
        <div>
          {loading ? (
            <div className="state-card">Loading admin audit trail…</div>
          ) : auditEvents.length === 0 ? (
            <div className="state-card">No account disable or reactivate audit events recorded yet.</div>
          ) : (
            <div className="data-table-wrap">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Timestamp</th>
                    <th>Action</th>
                    <th>Target Account</th>
                    <th>Acting Admin</th>
                    <th>Reason</th>
                  </tr>
                </thead>
                <tbody>
                  {auditEvents.map((ev) => (
                    <tr key={ev.id}>
                      <td style={{ fontSize: 12, whiteSpace: "nowrap" }}>{fmtDate(ev.occurred_at)}</td>
                      <td>
                        <span
                          className={`badge ${
                            ev.action === "disable_account" ? "badge-move-down" : "badge-wardiq"
                          }`}
                        >
                          {ev.action.replace(/_/g, " ")}
                        </span>
                      </td>
                      <td>
                        <strong>{ev.target_name}</strong>
                        <div style={{ fontSize: 11.5, color: "var(--ink-muted)" }}>{ev.target_email}</div>
                      </td>
                      <td>
                        <strong>{ev.admin_name}</strong>
                        <div style={{ fontSize: 11.5, color: "var(--ink-muted)" }}>{ev.admin_email}</div>
                      </td>
                      <td>{ev.reason}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      )}

      {/* PROJECT STATUS TAB */}
      {subTab === "status" && (
        <ProjectStatusView status={projectStatus} loading={loading} error={error} onRetry={loadStatus} />
      )}

      {/* Disable Account Confirmation Modal */}
      {disableModalUser && (
        <div className="modal-backdrop" role="dialog" aria-modal="true" aria-labelledby="disable-modal-title">
          <div className="modal-card" style={{ maxWidth: 480 }}>
            <div className="modal-header">
              <h2 id="disable-modal-title" className="modal-title">
                Disable account?
              </h2>
              <button
                type="button"
                className="btn btn-ghost btn-sm"
                onClick={() => setDisableModalUser(null)}
                aria-label="Close"
              >
                <X size={18} />
              </button>
            </div>
            <p style={{ margin: "0 0 12px", color: "var(--ink-secondary)" }}>
              Disabling <strong>{disableModalUser.name}</strong> ({disableModalUser.email}) immediately revokes
              all active sessions and prevents signing in until reactivated.
            </p>
            <form onSubmit={handleConfirmDisable}>
              <div className="field-group">
                <label className="field-label" htmlFor="disable-reason-input">
                  Reason for disabling (required · recorded in audit log)
                </label>
                <textarea
                  id="disable-reason-input"
                  className="text-input"
                  rows={3}
                  maxLength={300}
                  placeholder="e.g. Demo review suspension or policy violation"
                  value={disableReason}
                  onChange={(e) => setDisableReason(e.target.value)}
                  required
                />
              </div>
              <div className="modal-footer">
                <button
                  type="button"
                  className="btn"
                  onClick={() => setDisableModalUser(null)}
                  disabled={actionBusy}
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  className="btn btn-danger"
                  disabled={actionBusy || disableReason.trim().length < 3}
                >
                  <Ban size={14} />
                  {actionBusy ? "Disabling…" : "Confirm disable"}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}

      {/* Reactivate Account Confirmation Modal */}
      {reactivateModalUser && (
        <div className="modal-backdrop" role="dialog" aria-modal="true" aria-labelledby="reactivate-modal-title">
          <div className="modal-card" style={{ maxWidth: 460 }}>
            <div className="modal-header">
              <h2 id="reactivate-modal-title" className="modal-title">
                Reactivate account?
              </h2>
              <button
                type="button"
                className="btn btn-ghost btn-sm"
                onClick={() => setReactivateModalUser(null)}
                aria-label="Close"
              >
                <X size={18} />
              </button>
            </div>
            <p style={{ margin: "0 0 12px", color: "var(--ink-secondary)" }}>
              Restore sign-in access for <strong>{reactivateModalUser.name}</strong> ({reactivateModalUser.email}).
            </p>
            <form onSubmit={handleConfirmReactivate}>
              <div className="field-group">
                <label className="field-label" htmlFor="reactivate-reason-input">
                  Audit note
                </label>
                <input
                  id="reactivate-reason-input"
                  type="text"
                  className="text-input"
                  maxLength={300}
                  value={reactivateReason}
                  onChange={(e) => setReactivateReason(e.target.value)}
                />
              </div>
              <div className="modal-footer">
                <button
                  type="button"
                  className="btn"
                  onClick={() => setReactivateModalUser(null)}
                  disabled={actionBusy}
                >
                  Cancel
                </button>
                <button type="submit" className="btn btn-primary" disabled={actionBusy}>
                  <CheckCircle2 size={14} />
                  {actionBusy ? "Reactivating…" : "Confirm reactivate"}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </section>
  );
}
