import { useState } from "react";
import { Eye, EyeOff, KeyRound, ShieldAlert, Trash2, UserCheck } from "lucide-react";
import { api } from "../api";
import type { MetadataResponse, UserPublic } from "../types";

interface AccountSettingsViewProps {
  user: UserPublic;
  metadata: MetadataResponse;
  onUserUpdated: (user: UserPublic, toastMessage: string) => void;
  onAccountDeleted: () => void;
  onExitDemoToRegister: () => void;
  onOpenStyleQuiz?: () => void;
}

export function AccountSettingsView({
  user,
  metadata,
  onUserUpdated,
  onAccountDeleted,
  onExitDemoToRegister,
  onOpenStyleQuiz,
}: AccountSettingsViewProps) {
  const isDemo = user.account_kind === "demo";

  const [name, setName] = useState(user.name);
  const [defaultOccasion, setDefaultOccasion] = useState(user.default_occasion);
  const [preferredOccasions, setPreferredOccasions] = useState<string[]>(user.preferred_occasions);
  const [stylePrefs, setStylePrefs] = useState<string[]>(user.style_preferences);
  const [avoidedColors, setAvoidedColors] = useState<string[]>(user.avoided_colors ?? []);
  const [maxBudgetEgp, setMaxBudgetEgp] = useState<string>(
    user.max_budget_egp != null ? String(user.max_budget_egp) : ""
  );
  const [sizeTop, setSizeTop] = useState<string>(user.size_top ?? "");
  const [sizeBottom, setSizeBottom] = useState<string>(user.size_bottom ?? "");
  const [sizeFootwear, setSizeFootwear] = useState<string>(user.size_footwear ?? "");
  const [shoppingPref, setShoppingPref] = useState<string>(user.shopping_preference ?? "no_preference");
  const [savingProfile, setSavingProfile] = useState(false);
  const [profileMsg, setProfileMsg] = useState<string | null>(null);
  const [profileError, setProfileError] = useState<string | null>(null);

  const [currentPassword, setCurrentPassword] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [showCurrentPw, setShowCurrentPw] = useState(false);
  const [showNewPw, setShowNewPw] = useState(false);
  const [changingPw, setChangingPw] = useState(false);
  const [pwSuccess, setPwSuccess] = useState<string | null>(null);
  const [pwError, setPwError] = useState<string | null>(null);

  const [deletePassword, setDeletePassword] = useState("");
  const [deleteConfirm, setDeleteConfirm] = useState("");
  const [showDeletePw, setShowDeletePw] = useState(false);
  const [deletingAccount, setDeletingAccount] = useState(false);
  const [deleteError, setDeleteError] = useState<string | null>(null);

  const toggleOccasion = (occId: string) => {
    setPreferredOccasions((prev) =>
      prev.includes(occId) ? prev.filter((o) => o !== occId) : [...prev, occId]
    );
  };

  const toggleStyle = (tag: string) => {
    setStylePrefs((prev) => (prev.includes(tag) ? prev.filter((t) => t !== tag) : [...prev, tag]));
  };

  const handleSaveProfile = async (event: React.FormEvent) => {
    event.preventDefault();
    setProfileError(null);
    setProfileMsg(null);
    if (!name.trim()) {
      setProfileError("Display name cannot be blank.");
      return;
    }
    setSavingProfile(true);
    try {
      const parsedBudget = maxBudgetEgp.trim() === "" ? null : Number(maxBudgetEgp);
      if (parsedBudget !== null && (!Number.isFinite(parsedBudget) || parsedBudget < 0)) {
        setProfileError("Maximum budget must be a valid non-negative amount in EGP.");
        setSavingProfile(false);
        return;
      }
      const updated = await api.updateAccount({
        name: name.trim(),
        default_occasion: defaultOccasion,
        preferred_occasions: preferredOccasions.length > 0 ? preferredOccasions : [defaultOccasion],
        style_preferences: stylePrefs,
        avoided_colors: avoidedColors,
        max_budget_egp: parsedBudget !== null ? Math.round(parsedBudget) : null,
        size_top: sizeTop.trim() || null,
        size_bottom: sizeBottom.trim() || null,
        size_footwear: sizeFootwear.trim() || null,
        shopping_preference: shoppingPref,
      });
      setProfileMsg("Profile and occasion preferences saved.");
      onUserUpdated(updated, "Updated your profile settings.");
    } catch (err) {
      setProfileError(err instanceof Error ? err.message : "Could not save profile changes.");
    } finally {
      setSavingProfile(false);
    }
  };

  const handleChangePassword = async (event: React.FormEvent) => {
    event.preventDefault();
    setPwError(null);
    setPwSuccess(null);
    if (newPassword.length < metadata.auth_policy.min_password_length) {
      setPwError(
        `New password must be at least ${metadata.auth_policy.min_password_length} characters.`
      );
      return;
    }
    setChangingPw(true);
    try {
      const res = await api.changePassword({
        current_password: currentPassword,
        new_password: newPassword,
      });
      setCurrentPassword("");
      setNewPassword("");
      setPwSuccess(
        `Password updated. ${res.other_sessions_revoked} other active session(s) were signed out.`
      );
    } catch (err) {
      setPwError(err instanceof Error ? err.message : "Could not change password.");
    } finally {
      setChangingPw(false);
    }
  };

  const handleDeleteAccount = async (event: React.FormEvent) => {
    event.preventDefault();
    setDeleteError(null);
    if (deleteConfirm.trim().toUpperCase() !== "DELETE") {
      setDeleteError("Type DELETE in the confirmation field to permanently delete your account.");
      return;
    }
    if (!deletePassword) {
      setDeleteError("Enter your current password to confirm account deletion.");
      return;
    }
    setDeletingAccount(true);
    try {
      await api.deleteAccount({
        password: deletePassword,
        confirmation_text: deleteConfirm.trim(),
      });
      onAccountDeleted();
    } catch (err) {
      setDeleteError(err instanceof Error ? err.message : "Could not delete account.");
      setDeletingAccount(false);
    }
  };

  return (
    <section aria-label="Account profile and security settings">
      <div className="section-header">
        <div>
          <h1 className="editorial-title">Profile &amp; Account Settings</h1>
          <p className="section-subtitle">
            Manage your display name, occasion preferences, password security, and account lifecycle.
          </p>
        </div>
        <span className="badge badge-wardiq">
          {user.role === "admin" ? "Administrator Account" : isDemo ? "Temporary Demo Session" : "Private Member Account"}
        </span>
      </div>

      {/* Required Admin Access Transparency Notice */}
      <div className="alert-info" role="note" style={{ display: "flex", alignItems: "flex-start", gap: 10 }}>
        <ShieldAlert size={17} style={{ flexShrink: 0, marginTop: 2 }} />
        <div>
          <strong>Privacy &amp; Project Administration Notice:</strong> Your wardrobe and photos are private from
          other WARDIQ Studio users. However, designated project administrators can view wardrobe content,
          uploaded photos, saved outfits, and feedback in read-only mode for project review and support.
        </div>
      </div>

      {isDemo && (
        <div className="alert-warning" style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: 12, flexWrap: "wrap" }}>
          <span>
            You are currently in a temporary isolated demo session. Create a free registered account to keep
            your private wardrobe and manage password settings.
          </span>
          <button type="button" className="btn btn-primary btn-sm" onClick={onExitDemoToRegister}>
            Sign out &amp; create account
          </button>
        </div>
      )}

      <div className="settings-grid">
        {/* Profile & Occasion Preferences */}
        <article className="panel" style={{ padding: 22 }}>
          <div style={{ display: "flex", alignItems: "center", gap: 8, marginBottom: 14 }}>
            <UserCheck size={18} style={{ color: "var(--green-800)" }} />
            <h2 style={{ margin: 0, fontSize: 18 }}>Profile &amp; Occasion Preferences</h2>
          </div>

          {profileError && (
            <div className="alert-error" role="alert">
              {profileError}
            </div>
          )}
          {profileMsg && (
            <div className="alert-success" role="status">
              {profileMsg}
            </div>
          )}

          <form onSubmit={handleSaveProfile}>
            <div className="field-group">
              <label className="field-label" htmlFor="settings-name">
                Display name
              </label>
              <input
                id="settings-name"
                type="text"
                className="text-input"
                maxLength={80}
                value={name}
                onChange={(e) => setName(e.target.value)}
              />
            </div>

            <div className="field-group">
              <span className="field-label">Email</span>
              <div style={{ fontSize: 13.5, color: "var(--ink-secondary)" }}>{user.email}</div>
            </div>

            <div className="field-group">
              <label className="field-label" htmlFor="settings-default-occasion">
                Default occasion
              </label>
              <select
                id="settings-default-occasion"
                className="select-input"
                value={defaultOccasion}
                onChange={(e) => setDefaultOccasion(e.target.value)}
              >
                {metadata.occasions.map((occ) => (
                  <option key={occ.id} value={occ.id}>
                    {occ.label} — {occ.description}
                  </option>
                ))}
              </select>
            </div>

            <div className="field-group">
              <span className="field-label">Preferred occasions</span>
              <div className="tag-toggle-grid">
                {metadata.occasions.map((occ) => (
                  <button
                    key={occ.id}
                    type="button"
                    className={`tag-toggle ${preferredOccasions.includes(occ.id) ? "selected" : ""}`}
                    aria-pressed={preferredOccasions.includes(occ.id)}
                    onClick={() => toggleOccasion(occ.id)}
                  >
                    {occ.label}
                  </button>
                ))}
              </div>
            </div>

            <div className="field-group">
              <span className="field-label">Explicit style preferences</span>
              <div className="tag-toggle-grid">
                {metadata.style_tags.map((tag) => (
                  <button
                    key={tag}
                    type="button"
                    className={`tag-toggle ${stylePrefs.includes(tag) ? "selected" : ""}`}
                    aria-pressed={stylePrefs.includes(tag)}
                    onClick={() => toggleStyle(tag)}
                  >
                    {tag.replace("_", " ")}
                  </button>
                ))}
              </div>
            </div>

            {metadata.avoidable_colors && metadata.avoidable_colors.length > 0 && (
              <div className="field-group">
                <span className="field-label">Colors to avoid in daily styling &amp; trip planning</span>
                <div className="tag-toggle-grid">
                  {metadata.avoidable_colors.map((col) => {
                    const selected = avoidedColors.includes(col);
                    return (
                      <button
                        key={col}
                        type="button"
                        className={`tag-toggle ${selected ? "selected" : ""}`}
                        aria-pressed={selected}
                        onClick={() =>
                          setAvoidedColors((prev) =>
                            prev.includes(col) ? prev.filter((c) => c !== col) : [...prev, col]
                          )
                        }
                      >
                        {col}
                      </button>
                    );
                  })}
                </div>
              </div>
            )}

            <div className="field-group" style={{ marginTop: 14, paddingTop: 14, borderTop: "1px solid var(--border-subtle)" }}>
              <span className="field-label">
                Optional shopping &amp; fit preferences (for independent Egyptian brand catalog matching)
              </span>
              <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(150px, 1fr))", gap: 10, marginTop: 6 }}>
                <div>
                  <label className="field-label" htmlFor="settings-max-budget" style={{ fontSize: 12 }}>
                    Max item budget (EGP)
                  </label>
                  <input
                    id="settings-max-budget"
                    type="number"
                    min={0}
                    max={500000}
                    step={50}
                    className="text-input"
                    placeholder="e.g. 2500"
                    value={maxBudgetEgp}
                    onChange={(e) => setMaxBudgetEgp(e.target.value)}
                  />
                </div>
                <div>
                  <label className="field-label" htmlFor="settings-shopping-pref" style={{ fontSize: 12 }}>
                    Shopping preference
                  </label>
                  <select
                    id="settings-shopping-pref"
                    className="select-input"
                    value={shoppingPref}
                    onChange={(e) => setShoppingPref(e.target.value)}
                  >
                    {(metadata.shopping_preferences && metadata.shopping_preferences.length > 0
                      ? metadata.shopping_preferences
                      : [
                          { id: "no_preference", label: "No preference" },
                          { id: "menswear", label: "Menswear (+ unisex)" },
                          { id: "womenswear", label: "Womenswear (+ unisex)" },
                          { id: "mixed", label: "Mixed (all)" },
                        ]
                    ).map((opt) => (
                      <option key={opt.id} value={opt.id}>
                        {opt.label}
                      </option>
                    ))}
                  </select>
                </div>
                <div>
                  <label className="field-label" htmlFor="settings-size-top" style={{ fontSize: 12 }}>
                    Top / Outerwear size
                  </label>
                  <input
                    id="settings-size-top"
                    type="text"
                    maxLength={24}
                    className="text-input"
                    placeholder="e.g. M, L, XL"
                    value={sizeTop}
                    onChange={(e) => setSizeTop(e.target.value)}
                  />
                </div>
                <div>
                  <label className="field-label" htmlFor="settings-size-bottom" style={{ fontSize: 12 }}>
                    Bottom size
                  </label>
                  <input
                    id="settings-size-bottom"
                    type="text"
                    maxLength={24}
                    className="text-input"
                    placeholder="e.g. 32, M"
                    value={sizeBottom}
                    onChange={(e) => setSizeBottom(e.target.value)}
                  />
                </div>
                <div>
                  <label className="field-label" htmlFor="settings-size-footwear" style={{ fontSize: 12 }}>
                    Footwear size
                  </label>
                  <input
                    id="settings-size-footwear"
                    type="text"
                    maxLength={24}
                    className="text-input"
                    placeholder="e.g. 42, EU 39"
                    value={sizeFootwear}
                    onChange={(e) => setSizeFootwear(e.target.value)}
                  />
                </div>
              </div>
              <div style={{ fontSize: 11.5, color: "var(--ink-muted)", marginTop: 6 }}>
                WARDIQ never infers gender from names/photos or assumes equivalent fit across brands. Catalog prices exclude delivery unless stated.
              </div>
            </div>

            {onOpenStyleQuiz && (
              <div style={{ marginBottom: 12 }}>
                <button type="button" className="btn btn-sm" onClick={onOpenStyleQuiz}>
                  Open Quick Style Quiz
                </button>
              </div>
            )}

            <button type="submit" className="btn btn-primary" disabled={savingProfile}>
              {savingProfile ? "Saving…" : "Save preferences"}
            </button>
          </form>
        </article>

        {/* Change Password & Account Deletion (registered accounts only) */}
        {!isDemo && (
          <div style={{ display: "grid", gap: 18 }}>
            <article className="panel" style={{ padding: 22 }}>
              <div style={{ display: "flex", alignItems: "center", gap: 8, marginBottom: 14 }}>
                <KeyRound size={18} style={{ color: "var(--green-800)" }} />
                <h2 style={{ margin: 0, fontSize: 18 }}>Change Password</h2>
              </div>
              <p className="section-subtitle" style={{ marginBottom: 14 }}>
                Changing your password keeps this browser signed in and immediately revokes all other active sessions.
              </p>

              {pwError && (
                <div className="alert-error" role="alert">
                  {pwError}
                </div>
              )}
              {pwSuccess && (
                <div className="alert-success" role="status">
                  {pwSuccess}
                </div>
              )}

              <form onSubmit={handleChangePassword}>
                <div className="field-group">
                  <label className="field-label" htmlFor="current-password">
                    Current password
                  </label>
                  <div className="password-wrap">
                    <input
                      id="current-password"
                      type={showCurrentPw ? "text" : "password"}
                      className="text-input"
                      autoComplete="current-password"
                      value={currentPassword}
                      onChange={(e) => setCurrentPassword(e.target.value)}
                      required
                    />
                    <button
                      type="button"
                      className="password-toggle"
                      onClick={() => setShowCurrentPw((v) => !v)}
                      aria-label={showCurrentPw ? "Hide current password" : "Show current password"}
                    >
                      {showCurrentPw ? <EyeOff size={15} /> : <Eye size={15} />}
                    </button>
                  </div>
                </div>

                <div className="field-group">
                  <label className="field-label" htmlFor="new-password">
                    New password
                  </label>
                  <div className="password-wrap">
                    <input
                      id="new-password"
                      type={showNewPw ? "text" : "password"}
                      className="text-input"
                      autoComplete="new-password"
                      placeholder={`At least ${metadata.auth_policy.min_password_length} characters`}
                      value={newPassword}
                      onChange={(e) => setNewPassword(e.target.value)}
                      required
                    />
                    <button
                      type="button"
                      className="password-toggle"
                      onClick={() => setShowNewPw((v) => !v)}
                      aria-label={showNewPw ? "Hide new password" : "Show new password"}
                    >
                      {showNewPw ? <EyeOff size={15} /> : <Eye size={15} />}
                    </button>
                  </div>
                </div>

                <button type="submit" className="btn btn-primary" disabled={changingPw}>
                  {changingPw ? "Updating password…" : "Update password"}
                </button>
              </form>
            </article>

            <article
              className="panel"
              style={{ padding: 22, borderColor: "var(--rose-border)", background: "#fffdfc" }}
            >
              <div style={{ display: "flex", alignItems: "center", gap: 8, marginBottom: 10 }}>
                <Trash2 size={18} style={{ color: "var(--rose-ink)" }} />
                <h2 style={{ margin: 0, fontSize: 18, color: "var(--rose-ink)" }}>Delete Account</h2>
              </div>
              <p className="section-subtitle" style={{ marginBottom: 14 }}>
                Permanently deletes your account, wardrobe items, uploaded garment photos, saved outfits,
                feedback history, and active sessions. This action cannot be undone.
              </p>

              {deleteError && (
                <div className="alert-error" role="alert">
                  {deleteError}
                </div>
              )}

              <form onSubmit={handleDeleteAccount}>
                <div className="field-group">
                  <label className="field-label" htmlFor="delete-confirm-text">
                    Type <code>DELETE</code> to confirm
                  </label>
                  <input
                    id="delete-confirm-text"
                    type="text"
                    className="text-input"
                    placeholder="DELETE"
                    value={deleteConfirm}
                    onChange={(e) => setDeleteConfirm(e.target.value)}
                  />
                </div>

                <div className="field-group">
                  <label className="field-label" htmlFor="delete-password">
                    Verify your password
                  </label>
                  <div className="password-wrap">
                    <input
                      id="delete-password"
                      type={showDeletePw ? "text" : "password"}
                      className="text-input"
                      autoComplete="current-password"
                      value={deletePassword}
                      onChange={(e) => setDeletePassword(e.target.value)}
                    />
                    <button
                      type="button"
                      className="password-toggle"
                      onClick={() => setShowDeletePw((v) => !v)}
                      aria-label={showDeletePw ? "Hide password" : "Show password"}
                    >
                      {showDeletePw ? <EyeOff size={15} /> : <Eye size={15} />}
                    </button>
                  </div>
                </div>

                <button
                  type="submit"
                  className="btn btn-danger"
                  disabled={deletingAccount || deleteConfirm.trim().toUpperCase() !== "DELETE" || !deletePassword}
                >
                  <Trash2 size={15} />
                  {deletingAccount ? "Deleting account…" : "Permanently delete my account"}
                </button>
              </form>
            </article>
          </div>
        )}
      </div>
    </section>
  );
}
