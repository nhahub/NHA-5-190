import { useState } from "react";
import { Check, Sparkles, X } from "lucide-react";
import { api } from "../api";
import type { MetadataResponse, UserPublic } from "../types";

interface StyleQuizBannerProps {
  user: UserPublic;
  metadata: MetadataResponse;
  forceOpen?: boolean;
  onCompleted: (updated: UserPublic, message: string) => void;
  onDismiss?: () => void;
}

const DEFAULT_COLORS = [
  "Black",
  "White",
  "Gray",
  "Navy",
  "Blue",
  "Beige",
  "Brown",
  "Green",
  "Olive",
  "Red",
  "Burgundy",
  "Pink",
  "Yellow",
  "Orange",
  "Purple",
];

export function StyleQuizBanner({
  user,
  metadata,
  forceOpen = false,
  onCompleted,
  onDismiss,
}: StyleQuizBannerProps) {
  const [defaultOccasion, setDefaultOccasion] = useState(user.default_occasion || "smart_casual");
  const [preferredOccasions, setPreferredOccasions] = useState<string[]>(
    user.preferred_occasions.length > 0 ? user.preferred_occasions : ["smart_casual", "casual"]
  );
  const [stylePrefs, setStylePrefs] = useState<string[]>(user.style_preferences || []);
  const [avoidedColors, setAvoidedColors] = useState<string[]>(user.avoided_colors || []);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const shouldShow =
    forceOpen || (user.account_kind === "registered" && user.onboarding_completed === false);

  if (!shouldShow) return null;

  const colorOptions = metadata.avoidable_colors && metadata.avoidable_colors.length > 0
    ? metadata.avoidable_colors
    : DEFAULT_COLORS;

  const toggleItem = (list: string[], val: string, setter: (next: string[]) => void) => {
    setter(list.includes(val) ? list.filter((x) => x !== val) : [...list, val]);
  };

  const handleSave = async () => {
    setSaving(true);
    setError(null);
    try {
      const updated = await api.completeOnboarding({
        default_occasion: defaultOccasion,
        preferred_occasions: preferredOccasions.length > 0 ? preferredOccasions : [defaultOccasion],
        style_preferences: stylePrefs,
        avoided_colors: avoidedColors,
        skipped: false,
      });
      onCompleted(updated, "Style profile saved! Daily styling and recommendations updated.");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not save style preferences.");
    } finally {
      setSaving(false);
    }
  };

  const handleSkip = async () => {
    setSaving(true);
    setError(null);
    try {
      const updated = await api.completeOnboarding({
        default_occasion: defaultOccasion,
        preferred_occasions: preferredOccasions,
        style_preferences: stylePrefs,
        avoided_colors: avoidedColors,
        skipped: true,
      });
      onCompleted(updated, "You can update your style quiz anytime in Settings.");
      onDismiss?.();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not dismiss style quiz.");
    } finally {
      setSaving(false);
    }
  };

  return (
    <section className="quiz-banner" aria-label="Quick style quiz">
      <div className="quiz-banner-head">
        <div>
          <span className="badge badge-wardiq">
            <Sparkles size={12} /> Quick Style Quiz · 30 seconds
          </span>
          <h2 className="quiz-banner-title">Personalize WARDIQ Studio for {user.name}</h2>
          <p className="quiz-banner-sub">
            Tell us your go-to occasions, style vibes, and any colors to avoid so Today&apos;s Outfit and Trip Planner fit you from day one.
          </p>
        </div>
        <button
          type="button"
          className="btn btn-ghost btn-sm"
          disabled={saving}
          onClick={handleSkip}
          aria-label="Skip style quiz"
        >
          <X size={16} />
          Skip for now
        </button>
      </div>

      {error && (
        <div className="alert-error" role="alert" style={{ marginBottom: 12 }}>
          {error}
        </div>
      )}

      <div className="quiz-grid">
        <div className="quiz-step">
          <span className="field-label">1. Favorite occasions</span>
          <div className="tag-toggle-grid">
            {metadata.occasions.map((occ) => {
              const active = preferredOccasions.includes(occ.id);
              return (
                <button
                  key={occ.id}
                  type="button"
                  className={`tag-toggle ${active ? "selected" : ""}`}
                  aria-pressed={active}
                  onClick={() => {
                    toggleItem(preferredOccasions, occ.id, setPreferredOccasions);
                    if (!active && !preferredOccasions.includes(defaultOccasion)) {
                      setDefaultOccasion(occ.id);
                    }
                  }}
                >
                  {occ.label}
                </button>
              );
            })}
          </div>
          <label className="field-label" htmlFor="quiz-default-occasion" style={{ marginTop: 8, display: "block" }}>
            Primary occasion
          </label>
          <select
            id="quiz-default-occasion"
            className="select-input"
            value={defaultOccasion}
            onChange={(e) => setDefaultOccasion(e.target.value)}
          >
            {metadata.occasions.map((occ) => (
              <option key={occ.id} value={occ.id}>
                {occ.label}
              </option>
            ))}
          </select>
        </div>

        <div className="quiz-step">
          <span className="field-label">2. Preferred style vibes</span>
          <div className="tag-toggle-grid">
            {metadata.style_tags.map((tag) => {
              const active = stylePrefs.includes(tag);
              return (
                <button
                  key={tag}
                  type="button"
                  className={`tag-toggle ${active ? "selected" : ""}`}
                  aria-pressed={active}
                  onClick={() => toggleItem(stylePrefs, tag, setStylePrefs)}
                >
                  {tag.replace(/_/g, " ")}
                </button>
              );
            })}
          </div>
        </div>

        <div className="quiz-step">
          <span className="field-label">3. Colors to avoid (optional)</span>
          <div className="tag-toggle-grid">
            {colorOptions.map((col) => {
              const active = avoidedColors.includes(col);
              return (
                <button
                  key={col}
                  type="button"
                  className={`tag-toggle ${active ? "selected" : ""}`}
                  aria-pressed={active}
                  onClick={() => toggleItem(avoidedColors, col, setAvoidedColors)}
                >
                  {col}
                </button>
              );
            })}
          </div>
        </div>
      </div>

      <div className="quiz-footer">
        <button type="button" className="btn btn-primary" disabled={saving} onClick={handleSave}>
          <Check size={15} />
          {saving ? "Saving style profile…" : "Save style profile"}
        </button>
        <button type="button" className="btn" disabled={saving} onClick={handleSkip}>
          Skip for now
        </button>
      </div>
    </section>
  );
}
