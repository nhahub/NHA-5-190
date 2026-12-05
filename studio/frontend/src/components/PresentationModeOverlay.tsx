import { useEffect, useRef, useState } from "react";
import {
  ChevronLeft,
  ChevronRight,
  GitCompare,
  Plus,
  Presentation,
  RotateCcw,
  Sparkles,
  ThumbsDown,
  ThumbsUp,
  X,
} from "lucide-react";
import type {
  CategoryMeta,
  GarmentItem,
  OccasionMeta,
  ProjectStatusResponse,
  RankedOutfitResponse,
  RecommendationResponse,
  RecommendationViewMode,
  UserPublic,
} from "../types";
import type { RankMovementSummary } from "./RecommendationsView";

interface PresentationModeOverlayProps {
  open: boolean;
  user: UserPublic;
  items: GarmentItem[];
  occasion: string;
  occasions: OccasionMeta[];
  categories: CategoryMeta[];
  recommendations: RecommendationResponse | null;
  projectStatus: ProjectStatusResponse | null;
  viewMode: RecommendationViewMode;
  submittingOutfitId: string | null;
  movement: RankMovementSummary | null;
  onChangeOccasion: (occ: string) => void;
  onChangeViewMode: (mode: RecommendationViewMode) => void;
  onFeedback: (outfitId: string, action: "like" | "dislike" | "clear") => void;
  onOpenUpload: (hintCategory?: string | null) => void;
  onRequestResetDemo: () => void;
  onClose: () => void;
}

const STEPS = [
  { id: 0, title: "1. Persona & Wardrobe" },
  { id: 1, title: "2. Top Ranked Looks" },
  { id: 2, title: "3. Compare Two Looks" },
  { id: 3, title: "4. Wardrobe Gap & Sample Upload" },
  { id: 4, title: "5. Pipeline Honesty" },
];

function pct(score: number): string {
  return `${Math.round(score * 100)}%`;
}

export function PresentationModeOverlay({
  open,
  user,
  items,
  occasion,
  occasions,
  categories,
  recommendations,
  projectStatus,
  viewMode,
  submittingOutfitId,
  movement,
  onChangeOccasion,
  onChangeViewMode,
  onFeedback,
  onOpenUpload,
  onRequestResetDemo,
  onClose,
}: PresentationModeOverlayProps) {
  const [step, setStep] = useState(0);
  const [compareLeftIdx, setCompareLeftIdx] = useState(0);
  const [compareRightIdx, setCompareRightIdx] = useState(1);
  const exitBtnRef = useRef<HTMLButtonElement | null>(null);
  const onCloseRef = useRef(onClose);
  onCloseRef.current = onClose;

  useEffect(() => {
    if (!open) return;
    exitBtnRef.current?.focus();
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") onCloseRef.current();
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [open]);

  if (!open) return null;

  const catLabels = Object.fromEntries(categories.map((c) => [c.id, c.label]));
  const outfits = recommendations?.outfits ?? [];
  const topOutfits = outfits.slice(0, 3);
  const leftCompare: RankedOutfitResponse | null = outfits[compareLeftIdx] ?? outfits[0] ?? null;
  const rightCompare: RankedOutfitResponse | null = outfits[compareRightIdx] ?? outfits[1] ?? null;

  const catCounts: Record<string, number> = {};
  for (const item of items) {
    catCounts[item.category] = (catCounts[item.category] || 0) + 1;
  }

  return (
    <div
      className="presentation-overlay"
      role="dialog"
      aria-modal="true"
      aria-labelledby="presentation-mode-title"
    >
      <header className="presentation-topbar">
        <div style={{ display: "flex", alignItems: "center", gap: 12, flexWrap: "wrap" }}>
          <span className="presentation-brand">
            <Presentation size={18} />
            <strong id="presentation-mode-title">WARDIQ Studio · Presentation Mode</strong>
          </span>
          <span className="badge badge-wardiq">{user.name}</span>
          <span className="badge badge-demo">{items.length} garments</span>
        </div>

        <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
          {user.account_kind === "demo" && (
            <button type="button" className="btn btn-sm" onClick={onRequestResetDemo}>
              <RotateCcw size={14} />
              Reset demo
            </button>
          )}
          <button
            ref={exitBtnRef}
            type="button"
            className="btn btn-primary btn-sm"
            onClick={onClose}
          >
            <X size={15} />
            Exit presentation
          </button>
        </div>
      </header>

      <nav className="presentation-stepper" aria-label="Guided demonstration steps">
        {STEPS.map((s) => (
          <button
            key={s.id}
            type="button"
            className={`presentation-step-btn ${step === s.id ? "active" : ""}`}
            aria-current={step === s.id ? "step" : undefined}
            onClick={() => setStep(s.id)}
          >
            {s.title}
          </button>
        ))}
      </nav>

      <div className="presentation-body">
        {step === 0 && (
          <div className="presentation-slide">
            <h2 className="presentation-heading">
              {user.name} — {items.length} Private Wardrobe Garments
            </h2>
            <p className="presentation-lead">
              Every garment carries deterministic WARDIQ CIE LAB color swatches and verified 512-d CLIP embeddings.
              {recommendations?.gap.has_gap && recommendations.gap.recommended_category
                ? ` Deliberate wardrobe gap: missing ${
                    catLabels[recommendations.gap.recommended_category] ??
                    recommendations.gap.recommended_category
                  } (+${recommendations.gap.unlocked_combinations} outfits when added).`
                : ""}
            </p>
            <div className="presentation-cat-pills">
              {Object.entries(catCounts).map(([cat, count]) => (
                <span key={cat} className="badge badge-wardiq" style={{ fontSize: 13, padding: "5px 12px" }}>
                  {catLabels[cat] ?? cat}: {count}
                </span>
              ))}
            </div>
            <div className="presentation-wardrobe-strip">
              {items.slice(0, 12).map((item) => (
                <div key={item.id} className="presentation-mini-garment">
                  <img src={item.photo_url} alt={item.name} />
                  <div className="presentation-mini-meta">
                    <span>{catLabels[item.category] ?? item.category}</span>
                    <strong>{item.name}</strong>
                  </div>
                </div>
              ))}
            </div>
          </div>
        )}

        {step === 1 && (
          <div className="presentation-slide">
            <div className="presentation-slide-header">
              <div>
                <h2 className="presentation-heading">
                  Ranked Outfits — {recommendations?.occasion_label ?? occasion}
                </h2>
                <p className="presentation-lead">
                  {recommendations?.display_mode_note ||
                    "Switch occasions, toggle More variety vs WARDIQ Model Rank, or click Like/Dislike to show live reranking."}
                </p>
              </div>
              <div style={{ display: "flex", gap: 8, flexWrap: "wrap", alignItems: "center" }}>
                <div className="occasion-bar" role="group" aria-label="Presentation occasion selector">
                  {occasions.map((occ) => (
                    <button
                      key={occ.id}
                      type="button"
                      className={`occasion-pill ${occasion === occ.id ? "active" : ""}`}
                      aria-pressed={occasion === occ.id}
                      onClick={() => onChangeOccasion(occ.id)}
                    >
                      {occ.label}
                    </button>
                  ))}
                </div>
                <div className="view-mode-toggle" role="group" aria-label="Presentation display order">
                  <button
                    type="button"
                    className={`view-mode-btn ${viewMode === "model_rank" ? "active" : ""}`}
                    aria-pressed={viewMode === "model_rank"}
                    onClick={() => onChangeViewMode("model_rank")}
                  >
                    Model rank
                  </button>
                  <button
                    type="button"
                    className={`view-mode-btn ${viewMode === "more_variety" ? "active" : ""}`}
                    aria-pressed={viewMode === "more_variety"}
                    onClick={() => onChangeViewMode("more_variety")}
                  >
                    More variety
                  </button>
                </div>
              </div>
            </div>

            {movement &&
              (!movement.occasion || movement.occasion === occasion) &&
              (!movement.viewMode || movement.viewMode === viewMode) && (
              <div className="movement-banner" role="status" style={{ marginBottom: 16 }}>
                <span>{movement.headline}</span>
                <span className="badge badge-wardiq">Live rerank</span>
              </div>
            )}

            <div className="presentation-outfits-grid">
              {topOutfits.map((outfit) => {
                const modelRank = outfit.model_rank ?? outfit.rank;
                const displayRank = outfit.display_rank ?? outfit.rank;
                const isBusy = submittingOutfitId === outfit.outfit_id;
                return (
                  <article key={outfit.outfit_id} className="presentation-outfit-card">
                    <div className="outfit-card-head">
                      <div className="outfit-rank-group">
                        <span className="rank-number tabular">
                          {viewMode === "more_variety" ? `Display #${displayRank}` : `#${modelRank}`}
                        </span>
                        {viewMode === "more_variety" && (
                          <span className="badge badge-demo">Model rank #{modelRank}</span>
                        )}
                      </div>
                      <div className="final-score-box">
                        <span className="final-score-value tabular">{pct(outfit.scores.final)}</span>
                        <span className="final-score-label">Final</span>
                      </div>
                    </div>

                    <div className="presentation-piece-row">
                      {outfit.pieces.map((p) => (
                        <div key={p.id} className="presentation-piece-tile">
                          {p.photo_url ? <img src={p.photo_url} alt={p.name} /> : null}
                          <div className="piece-meta">
                            <div className="piece-cat">{catLabels[p.category] ?? p.category}</div>
                            <div className="piece-name">{p.name}</div>
                          </div>
                        </div>
                      ))}
                    </div>

                    <div className="presentation-score-strip">
                      <span>Compat: <strong>{pct(outfit.scores.compatibility)}</strong></span>
                      <span>
                        Context:{" "}
                        <strong>
                          {outfit.scores.context === null ? "— No evidence" : pct(outfit.scores.context)}
                        </strong>
                      </span>
                      <span>
                        Pref:{" "}
                        <strong>
                          {outfit.scores.preference === null ? "— No evidence" : pct(outfit.scores.preference)}
                        </strong>
                      </span>
                    </div>

                    <div className="outfit-actions" style={{ marginTop: 10 }}>
                      <button
                        type="button"
                        className={`fb-btn ${outfit.feedback_action === "like" ? "liked" : ""}`}
                        disabled={isBusy}
                        onClick={() =>
                          onFeedback(outfit.outfit_id, outfit.feedback_action === "like" ? "clear" : "like")
                        }
                      >
                        <ThumbsUp size={14} />
                        {outfit.feedback_action === "like" ? "Liked" : "Like"}
                      </button>
                      <button
                        type="button"
                        className={`fb-btn ${outfit.feedback_action === "dislike" ? "disliked" : ""}`}
                        disabled={isBusy}
                        onClick={() =>
                          onFeedback(
                            outfit.outfit_id,
                            outfit.feedback_action === "dislike" ? "clear" : "dislike"
                          )
                        }
                      >
                        <ThumbsDown size={14} />
                        {outfit.feedback_action === "dislike" ? "Disliked" : "Dislike"}
                      </button>
                    </div>
                  </article>
                );
              })}
            </div>
          </div>
        )}

        {step === 2 && (
          <div className="presentation-slide">
            <div className="presentation-slide-header">
              <div>
                <h2 className="presentation-heading">
                  <GitCompare size={24} style={{ verticalAlign: "middle", marginRight: 8 }} />
                  Side-by-Side Outfit Comparison
                </h2>
                <p className="presentation-lead">
                  Compare any two valid recommendations by actual pieces, WARDIQ scores, occasion tags, and explicit feedback.
                </p>
              </div>
              {outfits.length >= 2 && (
                <div style={{ display: "flex", gap: 10, flexWrap: "wrap" }}>
                  <label className="presentation-select-label">
                    Left:
                    <select
                      className="select-input"
                      value={compareLeftIdx}
                      onChange={(e) => setCompareLeftIdx(Number(e.target.value))}
                    >
                      {outfits.slice(0, 8).map((o, i) => (
                        <option key={o.outfit_id} value={i}>
                          Model #{o.model_rank ?? o.rank} ({pct(o.scores.final)})
                        </option>
                      ))}
                    </select>
                  </label>
                  <label className="presentation-select-label">
                    Right:
                    <select
                      className="select-input"
                      value={compareRightIdx}
                      onChange={(e) => setCompareRightIdx(Number(e.target.value))}
                    >
                      {outfits.slice(0, 8).map((o, i) => (
                        <option key={o.outfit_id} value={i}>
                          Model #{o.model_rank ?? o.rank} ({pct(o.scores.final)})
                        </option>
                      ))}
                    </select>
                  </label>
                </div>
              )}
            </div>

            {leftCompare && rightCompare ? (
              <div className="compare-grid">
                {[
                  { tag: "Outfit A", data: leftCompare },
                  { tag: "Outfit B", data: rightCompare },
                ].map(({ tag, data }) => (
                  <div key={`${tag}_${data.outfit_id}`} className="compare-col">
                    <div className="compare-col-head">
                      <div>
                        <span className="compare-col-eyebrow">{tag}</span>
                        <h3 className="compare-col-title">Model Rank #{data.model_rank ?? data.rank}</h3>
                      </div>
                      <span className="final-score-value tabular">{pct(data.scores.final)}</span>
                    </div>
                    <div className="presentation-piece-row">
                      {data.pieces.map((p) => (
                        <div key={p.id} className="presentation-piece-tile">
                          {p.photo_url ? <img src={p.photo_url} alt={p.name} /> : null}
                          <div className="piece-meta">
                            <div className="piece-cat">{catLabels[p.category] ?? p.category}</div>
                            <div className="piece-name">{p.name}</div>
                          </div>
                        </div>
                      ))}
                    </div>
                    <div className="compare-metrics-list">
                      <div className="compare-metric-row">
                        <span>Compatibility</span>
                        <strong>{pct(data.scores.compatibility)}</strong>
                      </div>
                      <div className="compare-metric-row">
                        <span>Context ({recommendations?.occasion_label ?? occasion})</span>
                        <strong>
                          {data.scores.context === null ? "— No evidence" : pct(data.scores.context)}
                        </strong>
                      </div>
                      <div className="compare-metric-row">
                        <span>Preference</span>
                        <strong>
                          {data.scores.preference === null ? "— No evidence" : pct(data.scores.preference)}
                        </strong>
                      </div>
                    </div>
                  </div>
                ))}
              </div>
            ) : (
              <div className="state-card">Generate at least 2 outfits to compare side by side.</div>
            )}
          </div>
        )}

        {step === 3 && (
          <div className="presentation-slide">
            <h2 className="presentation-heading">
              <Sparkles size={24} style={{ verticalAlign: "middle", marginRight: 8 }} />
              Wardrobe Gap Analysis &amp; Sample-Garment Upload
            </h2>
            {recommendations?.gap ? (
              <div className="presentation-gap-hero">
                <div className="gap-card" style={{ position: "static" }}>
                  <div className="gap-eyebrow">
                    <span className="gap-tag">WARDROBE GAP SIMULATION</span>
                    <span className="badge badge-wardiq">{recommendations.gap.source_label}</span>
                  </div>
                  <h3 className="gap-headline">{recommendations.gap.headline}</h3>
                  <p className="gap-copy" style={{ fontSize: 15 }}>
                    {recommendations.gap.plain_explanation}
                  </p>
                  <div className="gap-stats-row">
                    <div className="gap-stat">
                      <div className="gap-stat-value tabular">
                        +{recommendations.gap.unlocked_combinations}
                      </div>
                      <div className="gap-stat-label">New valid outfits unlocked</div>
                    </div>
                    <div className="gap-stat">
                      <div className="gap-stat-value tabular">
                        {recommendations.gap.baseline_combinations} →{" "}
                        {recommendations.gap.projected_combinations}
                      </div>
                      <div className="gap-stat-label">Total combinations</div>
                    </div>
                  </div>
                  <div style={{ fontSize: 12.5, color: "#cde2d6", marginBottom: 16 }}>
                    Simulated synthetic category candidate (not a real retail product). Provisional WUS score:{" "}
                    <strong>
                      {recommendations.gap.wus_score !== null && recommendations.gap.wus_score !== undefined
                        ? `${recommendations.gap.wus_score.toFixed(3)} (${recommendations.gap.wus_status ?? "partial"})`
                        : "Unscorable"}
                    </strong>
                    .
                  </div>
                  <button
                    type="button"
                    className="btn"
                    style={{ background: "#ffffff", color: "#153427", fontWeight: 700 }}
                    onClick={() => onOpenUpload(recommendations.gap.recommended_category)}
                  >
                    <Plus size={16} />
                    Open Sample-Garment Gallery &amp; Upload{" "}
                    {recommendations.gap.recommended_category
                      ? catLabels[recommendations.gap.recommended_category] ??
                        recommendations.gap.recommended_category
                      : "Garment"}
                  </button>
                </div>
              </div>
            ) : (
              <div className="state-card">No wardrobe gap summary available.</div>
            )}
          </div>
        )}

        {step === 4 && (
          <div className="presentation-slide">
            <h2 className="presentation-heading">Transparent Pipeline &amp; Model Status</h2>
            <p className="presentation-lead">
              WARDIQ Studio distinguishes trained (provisional/uncalibrated), rule-based, manual confirmation, demo fallback, and awaiting-artifact modules — never fabricating missing attributes or scores.
            </p>
            <div className="status-grid">
              {(projectStatus?.capabilities ?? []).map((cap) => (
                <article key={cap.id} className="panel" style={{ padding: 16 }}>
                  <div style={{ display: "flex", justifyContent: "space-between", gap: 8, marginBottom: 6 }}>
                    <strong>
                      {cap.milestone} · {cap.name}
                    </strong>
                    <span
                      className={`badge ${
                        cap.mode_tag === "rule_based"
                          ? "badge-wardiq"
                          : cap.mode_tag === "unavailable" || cap.mode_tag === "manual"
                          ? "badge-waiting"
                          : "badge-demo"
                      }`}
                    >
                      {cap.status_label}
                    </span>
                  </div>
                  <p style={{ margin: 0, fontSize: 13, color: "var(--ink-secondary)" }}>{cap.detail}</p>
                </article>
              ))}
            </div>
          </div>
        )}
      </div>

      <footer className="presentation-footer">
        <button
          type="button"
          className="btn"
          disabled={step === 0}
          onClick={() => setStep((s) => Math.max(0, s - 1))}
        >
          <ChevronLeft size={16} />
          Previous step
        </button>
        <span style={{ fontSize: 13, color: "var(--ink-secondary)", fontWeight: 600 }}>
          Step {step + 1} of {STEPS.length} · Press Esc to exit presentation
        </span>
        <button
          type="button"
          className="btn btn-primary"
          disabled={step === STEPS.length - 1}
          onClick={() => setStep((s) => Math.min(STEPS.length - 1, s + 1))}
        >
          Next step
          <ChevronRight size={16} />
        </button>
      </footer>
    </div>
  );
}
