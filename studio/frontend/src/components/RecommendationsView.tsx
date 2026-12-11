import { useEffect, useState } from "react";
import {
  AlertTriangle,
  ArrowDown,
  ArrowUp,
  Bookmark,
  BookmarkCheck,
  ChevronDown,
  ChevronUp,
  GitCompare,
  Minus,
  Plus,
  Repeat,
  Sparkles,
  ThumbsDown,
  ThumbsUp,
  X,
} from "lucide-react";
import type {
  CategoryMeta,
  OccasionMeta,
  RankedOutfitResponse,
  RecommendationResponse,
  RecommendationViewMode,
  WearLogSummaryResponse,
  WeatherConditionMeta,
} from "../types";
import { OutfitCompareModal } from "./OutfitCompareModal";
import { UnifiedOutfitStudio } from "./UnifiedOutfitStudio";

export interface RankMovementSummary {
  triggeredOutfitId: string;
  action: "like" | "dislike" | "clear";
  previousRanks: Record<string, number>;
  headline: string;
  occasion?: string;
  viewMode?: RecommendationViewMode;
}

interface RecommendationsViewProps {
  ownerName: string;
  occasion: string;
  occasions: OccasionMeta[];
  categories: CategoryMeta[];
  weatherConditions?: WeatherConditionMeta[];
  wearSummary?: WearLogSummaryResponse | null;
  anchorItemId?: string | null;
  anchorItemName?: string | null;
  data: RecommendationResponse | null;
  loading: boolean;
  error: string | null;
  viewMode: RecommendationViewMode;
  submittingOutfitId: string | null;
  savingOutfitId: string | null;
  movement: RankMovementSummary | null;
  onChangeOccasion: (occasion: string) => void;
  onChangeViewMode: (mode: RecommendationViewMode) => void;
  onClearAnchor?: () => void;
  onFeedback: (outfitId: string, action: "like" | "dislike" | "clear") => void;
  onToggleSaveOutfit: (outfit: RankedOutfitResponse) => void;
  onWearLogged?: () => void;
  onNotify?: (msg: string) => void;
  onOpenUpload: (hintCategory?: string | null) => void;
  onRetry?: () => void;
  onLoadMore?: () => void;
  loadingMore?: boolean;
}

function pct(score: number): string {
  return `${Math.round(score * 100)}%`;
}

export function RecommendationsView({
  ownerName,
  occasion,
  occasions,
  categories,
  weatherConditions = [],
  wearSummary = null,
  anchorItemId = null,
  anchorItemName = null,
  data,
  loading,
  error,
  viewMode,
  submittingOutfitId,
  savingOutfitId,
  movement,
  onChangeOccasion,
  onChangeViewMode,
  onClearAnchor,
  onFeedback,
  onToggleSaveOutfit,
  onWearLogged,
  onNotify,
  onOpenUpload,
  onRetry,
  onLoadMore,
  loadingMore = false,
}: RecommendationsViewProps) {
  const [expandedPairs, setExpandedPairs] = useState<Record<string, boolean>>({});
  const [compareIds, setCompareIds] = useState<string[]>([]);
  const [compareOpen, setCompareOpen] = useState(false);
  const categoryLabels = Object.fromEntries(categories.map((c) => [c.id, c.label]));

  useEffect(() => {
    if (!data) {
      setCompareIds([]);
      setCompareOpen(false);
      return;
    }
    const validIds = new Set(data.outfits.map((o) => o.outfit_id));
    setCompareIds((prev) => prev.filter((id) => validIds.has(id)));
  }, [data]);

  const togglePairs = (outfitId: string) => {
    setExpandedPairs((prev) => ({ ...prev, [outfitId]: !prev[outfitId] }));
  };

  const toggleCompare = (outfitId: string) => {
    setCompareIds((prev) => {
      if (prev.includes(outfitId)) return prev.filter((id) => id !== outfitId);
      if (prev.length >= 2) return [prev[1], outfitId];
      return [...prev, outfitId];
    });
  };

  const compareOutfits = compareIds
    .map((id) => data?.outfits.find((o) => o.outfit_id === id) ?? null)
    .filter((o): o is RankedOutfitResponse => o !== null);

  const activeMovement =
    movement &&
    (!movement.occasion || movement.occasion === occasion) &&
    (!movement.viewMode || movement.viewMode === viewMode)
      ? movement
      : null;

  return (
    <section aria-label="Outfit recommendations and wardrobe gap" aria-busy={loading}>
      <div className="section-header">
        <div>
          <h1 className="editorial-title">Ranked Outfits for {ownerName}</h1>
          <p className="section-subtitle">
            Compare compatibility, occasion context, and explicit preferences. Save favorites, compare two looks side by side, or like/dislike outfits to watch rankings update live.
          </p>
        </div>

        <div style={{ display: "flex", flexDirection: "column", alignItems: "flex-end", gap: 8 }}>
          <div className="occasion-bar" role="group" aria-label="Select occasion">
            {occasions.map((occ) => (
              <button
                key={occ.id}
                type="button"
                className={`occasion-pill ${occasion === occ.id ? "active" : ""}`}
                aria-pressed={occasion === occ.id}
                onClick={() => onChangeOccasion(occ.id)}
                title={occ.description}
              >
                {occ.label}
              </button>
            ))}
          </div>

          <div className="view-mode-toggle" role="group" aria-label="Recommendation display order">
            <button
              type="button"
              className={`view-mode-btn ${viewMode === "model_rank" ? "active" : ""}`}
              aria-pressed={viewMode === "model_rank"}
              onClick={() => onChangeViewMode("model_rank")}
            >
              Model rank (WARDIQ M3/M4)
            </button>
            <button
              type="button"
              className={`view-mode-btn ${viewMode === "more_variety" ? "active" : ""}`}
              aria-pressed={viewMode === "more_variety"}
              onClick={() => onChangeViewMode("more_variety")}
            >
              More variety (Studio display)
            </button>
          </div>
        </div>
      </div>

      {!anchorItemId && (
        <UnifiedOutfitStudio
          occasion={occasion}
          occasionLabel={occasions.find((o) => o.id === occasion)?.label ?? occasion}
          weatherConditions={weatherConditions}
          categories={categories}
          wearSummary={wearSummary}
          initialOutfit={data?.outfits[0] ?? null}
          savingOutfitId={savingOutfitId}
          onToggleSaveOutfit={onToggleSaveOutfit}
          onWearLogged={() => onWearLogged?.()}
          onNotify={(msg) => onNotify?.(msg)}
        />
      )}

      {anchorItemId && (
        <div className="anchor-filter-banner" role="status">
          <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
            <Sparkles size={15} />
            <strong>Styling around piece:</strong>{" "}
            <span>{data?.anchor_item_name || anchorItemName || anchorItemId}</span>
            <span style={{ fontSize: 12, opacity: 0.85 }}>
              (showing only valid WARDIQ M3/M4 outfits containing this garment)
            </span>
          </div>
          {onClearAnchor && (
            <button type="button" className="btn btn-sm" onClick={onClearAnchor}>
              <X size={13} /> Clear piece filter
            </button>
          )}
        </div>
      )}

      {data && (
        <div style={{ display: "flex", alignItems: "center", gap: 10, flexWrap: "wrap", marginBottom: 12 }}>
          <details style={{ fontSize: 12, color: "var(--ink-muted)" }}>
            <summary style={{ cursor: "pointer", fontWeight: 600 }}>
              Model &amp; scoring details
            </summary>
            <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap", marginTop: 8 }}>
              <span className="badge badge-wardiq">Connected: WARDIQ M3 Templates &amp; OCS</span>
              <span className="badge badge-wardiq">Connected: WARDIQ M4 Preferences, Context, Rerank &amp; WUS</span>
              <span
                className={`badge ${
                  (data.pipeline_summary.pairwise_scoring || "").toLowerCase().includes("demo")
                    ? "badge-demo"
                    : "badge-wardiq"
                }`}
              >
                {data.pipeline_summary.pairwise_scoring || data.scoring_label}
              </span>
            </div>
          </details>
          <span style={{ fontSize: 12, color: "var(--ink-muted)", marginLeft: "auto" }} className="tabular">
            {loading ? "Refreshing recommendations… · " : ""}
            Showing {data.outfits.length} of {data.total_valid_candidates} valid candidate combinations
            {data.variety_metrics
              ? ` · ${data.variety_metrics.unique_garments_shown}/${data.variety_metrics.total_wardrobe_items} garments shown`
              : ""}
          </span>
        </div>
      )}

      {data && data.display_mode === "more_variety" && (
        <div className="variety-banner" role="note">
          <div>
            <strong>More variety (Studio display order):</strong>{" "}
            {data.display_mode_note ||
              "Studio-only display heuristic selecting from valid WARDIQ M3/M4 candidates to show more distinct garments. Original ML model ranks and scores remain unchanged."}
          </div>
          {data.variety_metrics && (
            <span className="badge badge-wardiq tabular" style={{ flexShrink: 0 }}>
              Avg shared: {data.variety_metrics.avg_shared_garments_per_pair} pieces/pair
            </span>
          )}
        </div>
      )}

      {error && (
        <div
          className="alert-error"
          role="alert"
          style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: 12, flexWrap: "wrap" }}
        >
          <div style={{ display: "flex", alignItems: "flex-start", gap: 10 }}>
            <AlertTriangle size={17} style={{ flexShrink: 0, marginTop: 2 }} />
            <div>
              <strong>Recommendations currently unavailable:</strong> {error}
            </div>
          </div>
          {onRetry && (
            <button type="button" className="btn btn-sm" onClick={onRetry} disabled={loading}>
              Retry
            </button>
          )}
        </div>
      )}

      {activeMovement && (
        <div className="movement-banner" role="status" aria-live="polite">
          <span>{activeMovement.headline}</span>
          <span className="badge badge-wardiq">Saved to your profile</span>
        </div>
      )}

      {loading && !data ? (
        <div className="state-card">Generating ranked outfits and running WARDIQ gap analysis…</div>
      ) : data ? (
        <div className="rec-layout">
          <div>
            {data.outfits.length === 0 ? (
              <div className="state-card">
                <h3 className="state-title">No complete outfits yet</h3>
                <p style={{ maxWidth: 540, margin: "0 auto 14px" }}>
                  {data.empty_reason ||
                    "Add footwear plus either a dress/one-piece or a top and bottom to generate ranked outfits."}
                </p>

                {data.missing_categories.length > 0 && (
                  <div
                    style={{
                      display: "flex",
                      alignItems: "center",
                      justifyContent: "center",
                      gap: 8,
                      flexWrap: "wrap",
                      marginBottom: 18,
                    }}
                  >
                    <span style={{ fontSize: 12, fontWeight: 700, color: "var(--ink-secondary)" }}>
                      Missing categories:
                    </span>
                    {data.missing_categories.map((cat) => (
                      <span key={cat} className="badge badge-demo">
                        {categoryLabels[cat] ?? cat}
                      </span>
                    ))}
                  </div>
                )}

                <button
                  type="button"
                  className="btn btn-primary"
                  onClick={() =>
                    onOpenUpload(data.missing_categories[0] ?? data.gap.recommended_category)
                  }
                >
                  <Plus size={16} />
                  Upload{" "}
                  {data.missing_categories[0]
                    ? categoryLabels[data.missing_categories[0]] ?? data.missing_categories[0]
                    : "a garment"}{" "}
                  photo
                </button>
              </div>
            ) : (
              <div className="outfit-stack">
                {data.outfits.map((outfit) => {
                  const prevRank = activeMovement?.previousRanks[outfit.outfit_id];
                  const delta = prevRank !== undefined ? prevRank - outfit.rank : null;
                  const isTriggered = activeMovement?.triggeredOutfitId === outfit.outfit_id;
                  const isBusy = submittingOutfitId === outfit.outfit_id;
                  const isSaving = savingOutfitId === outfit.outfit_id;
                  const pairsOpen = Boolean(expandedPairs[outfit.outfit_id]);
                  const isComparing = compareIds.includes(outfit.outfit_id);
                  const modelRank = outfit.model_rank ?? outfit.rank;
                  const displayRank = outfit.display_rank ?? outfit.rank;
                  const showSeparateDisplayRank = data.display_mode === "more_variety";
                  const repeatedNames = outfit.repeated_garment_names ?? [];

                  return (
                    <article
                      key={outfit.outfit_id}
                      className={`outfit-card ${displayRank === 1 ? "top-rank" : ""} ${
                        isTriggered ? "just-moved" : ""
                      } ${isComparing ? "compare-selected" : ""}`}
                    >
                      <div className="outfit-card-head">
                        <div className="outfit-rank-group">
                          <span className="rank-number tabular">
                            {showSeparateDisplayRank ? `Display #${displayRank}` : `#${modelRank}`}
                          </span>
                          {showSeparateDisplayRank && (
                            <span className="badge badge-demo tabular" title="Original WARDIQ M3/M4 rerank rank">
                              Model rank #{modelRank}
                            </span>
                          )}

                          {delta !== null && delta > 0 && (
                            <span className="badge badge-move-up tabular">
                              <ArrowUp size={12} /> +{delta} {delta === 1 ? "spot" : "spots"}
                            </span>
                          )}
                          {delta !== null && delta < 0 && (
                            <span className="badge badge-move-down tabular">
                              <ArrowDown size={12} /> {delta} {Math.abs(delta) === 1 ? "spot" : "spots"}
                            </span>
                          )}
                          {delta === 0 && isTriggered && (
                            <span className="badge badge-move-same">
                              <Minus size={12} /> Rank unchanged
                            </span>
                          )}

                          <span className="badge badge-wardiq">
                            {outfit.template_id.replace(/_/g, " ")}
                          </span>
                          <span className="outfit-id-code" title="Deterministic WARDIQ M3 outfit ID">
                            {outfit.outfit_id}
                          </span>
                        </div>

                        <div className="final-score-box">
                          <span
                            className={`badge ${
                              outfit.scores.compatibility_source.toLowerCase().includes("demo")
                                ? "badge-demo"
                                : outfit.scores.compatibility_source.toLowerCase().includes("provisional")
                                ? "badge-demo"
                                : "badge-wardiq"
                            }`}
                          >
                            {outfit.scores.compatibility_source.toLowerCase().includes("demo")
                              ? "Demo fallback"
                              : outfit.scores.compatibility_source.toLowerCase().includes("provisional")
                              ? "Trained (provisional)"
                              : "Rule-based M3/M4"}
                          </span>
                          <span className="final-score-value tabular">{pct(outfit.scores.final)}</span>
                          <span className="final-score-label">Final</span>
                        </div>
                      </div>

                      <div className="outfit-pieces-grid">
                        {outfit.pieces.map((piece) => (
                          <div key={piece.id} className="piece-tile">
                            <div className="piece-photo-wrap">
                              {piece.photo_url ? (
                                <img
                                  src={piece.photo_url}
                                  alt={piece.name}
                                  className="piece-photo"
                                  loading="lazy"
                                />
                              ) : (
                                <span style={{ fontSize: 12, color: "var(--ink-muted)" }}>No photo</span>
                              )}
                            </div>
                            <div className="piece-meta">
                              <div className="piece-cat">
                                {categoryLabels[piece.category] ?? piece.category} · {piece.dominant_color_name}
                              </div>
                              <div className="piece-name">{piece.name}</div>
                            </div>
                          </div>
                        ))}
                      </div>

                      <div className="score-breakdown-grid">
                        <div className="metric-cell">
                          <div className="metric-top">
                            <span className="metric-name">Compatibility</span>
                            <span className="metric-value tabular">{pct(outfit.scores.compatibility)}</span>
                          </div>
                          <div className="metric-bar-track">
                            <div
                              className={`metric-bar-fill ${
                                outfit.scores.compatibility_source.toLowerCase().includes("demo")
                                  ? "demo"
                                  : "liked"
                              }`}
                              style={{ width: pct(outfit.scores.compatibility) }}
                            />
                          </div>
                          <span className="metric-source">{outfit.scores.compatibility_source}</span>
                        </div>

                        <div className="metric-cell">
                          <div className="metric-top">
                            <span className="metric-name">Context ({data.occasion_label})</span>
                            {outfit.scores.context === null ? (
                              <span className="metric-missing">— No evidence</span>
                            ) : (
                              <span className="metric-value tabular">{pct(outfit.scores.context)}</span>
                            )}
                          </div>
                          <div className="metric-bar-track">
                            {outfit.scores.context !== null && (
                              <div
                                className="metric-bar-fill liked"
                                style={{ width: `${Math.max(8, Math.round(outfit.scores.context * 100))}%` }}
                              />
                            )}
                          </div>
                          <span className="metric-source">{outfit.scores.context_source}</span>
                        </div>

                        <div className="metric-cell">
                          <div className="metric-top">
                            <span className="metric-name">Preference</span>
                            {outfit.scores.preference === null ? (
                              <span className="metric-missing">— No evidence</span>
                            ) : (
                              <span className="metric-value tabular">{pct(outfit.scores.preference)}</span>
                            )}
                          </div>
                          <div className="metric-bar-track">
                            {outfit.scores.preference !== null && (
                              <div
                                className={`metric-bar-fill ${
                                  outfit.scores.preference >= 0.5 ? "liked" : "disliked"
                                }`}
                                style={{ width: `${Math.max(8, Math.round(outfit.scores.preference * 100))}%` }}
                              />
                            )}
                          </div>
                          <span className="metric-source">
                            WARDIQ M4 Preferences ({outfit.scores.preference_method})
                          </span>
                        </div>
                      </div>

                      <div
                        style={{
                          marginTop: 8,
                          fontSize: 11.5,
                          color: "var(--ink-muted)",
                        }}
                        className="tabular"
                      >
                        Effective rerank weights:{" "}
                        {Object.entries(outfit.scores.weights_used)
                          .map(([k, v]) => `${k} ${Math.round(v * 100)}%`)
                          .join(" · ")}{" "}
                        (missing signals stay null and are excluded rather than imputed).
                        {outfit.scores.compatibility_source.toLowerCase().includes("provisional") &&
                          " Provisional M3 LR scores are uncalibrated co-occurrence estimates."}
                      </div>

                      {repeatedNames.length > 0 && (
                        <div className="repeated-garments-note">
                          <Repeat size={12} style={{ flexShrink: 0 }} />
                          <span>
                            Also appears in earlier looks: <strong>{repeatedNames.join(", ")}</strong>
                          </span>
                        </div>
                      )}

                      <div className="outfit-footer">
                        <div style={{ display: "flex", alignItems: "center", gap: 10, flexWrap: "wrap" }}>
                          <span className="outfit-explanation">{outfit.explanation}</span>
                          {outfit.pairwise.length > 0 && (
                            <button
                              type="button"
                              className="btn btn-ghost btn-sm"
                              onClick={() => togglePairs(outfit.outfit_id)}
                            >
                              {pairsOpen ? <ChevronUp size={14} /> : <ChevronDown size={14} />}
                              {pairsOpen ? "Hide pairs" : `${outfit.pairwise.length} pair scores`}
                            </button>
                          )}
                        </div>

                        <div className="feedback-controls">
                          <button
                            type="button"
                            className={`fb-btn ${isComparing ? "active-like" : ""}`}
                            aria-pressed={isComparing}
                            onClick={() => toggleCompare(outfit.outfit_id)}
                          >
                            <GitCompare size={14} />
                            {isComparing ? "Selected" : "Compare"}
                          </button>

                          <button
                            type="button"
                            className={`fb-btn ${outfit.is_saved ? "active-like" : ""}`}
                            aria-pressed={outfit.is_saved}
                            disabled={isSaving}
                            onClick={() => onToggleSaveOutfit(outfit)}
                          >
                            {outfit.is_saved ? <BookmarkCheck size={14} /> : <Bookmark size={14} />}
                            {outfit.is_saved ? "Saved" : "Save"}
                          </button>

                          <button
                            type="button"
                            className={`fb-btn ${outfit.feedback_action === "like" ? "active-like" : ""}`}
                            aria-pressed={outfit.feedback_action === "like"}
                            disabled={isBusy}
                            onClick={() =>
                              onFeedback(
                                outfit.outfit_id,
                                outfit.feedback_action === "like" ? "clear" : "like"
                              )
                            }
                          >
                            <ThumbsUp size={14} />
                            {outfit.feedback_action === "like" ? "Liked" : "Like"}
                          </button>

                          <button
                            type="button"
                            className={`fb-btn ${
                              outfit.feedback_action === "dislike" ? "active-dislike" : ""
                            }`}
                            aria-pressed={outfit.feedback_action === "dislike"}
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
                      </div>

                      {pairsOpen && (
                        <div
                          style={{
                            marginTop: 12,
                            paddingTop: 12,
                            borderTop: "1px solid var(--border-subtle)",
                            display: "grid",
                            gap: 6,
                          }}
                        >
                          {outfit.pairwise.map((pair) => (
                            <div
                              key={pair.pair_id}
                              style={{
                                display: "flex",
                                justifyContent: "space-between",
                                gap: 10,
                                fontSize: 12,
                                color: "var(--ink-secondary)",
                              }}
                            >
                              <span>
                                {pair.left_name} ↔ {pair.right_name}
                              </span>
                              <span className="tabular" style={{ fontWeight: 600 }}>
                                {pct(pair.score)}{" "}
                                <span style={{ color: "var(--ink-muted)", fontWeight: 400 }}>
                                  (color {pair.color_harmony !== null ? pct(pair.color_harmony) : "—"} · cat{" "}
                                  {pct(pair.category_rule_score)})
                                </span>
                              </span>
                            </div>
                          ))}
                        </div>
                      )}
                    </article>
                  );
                })}
              </div>
            )}
            {data && data.has_more && onLoadMore && (
              <div style={{ marginTop: 14, display: "flex", justifyContent: "center" }}>
                <button
                  type="button"
                  className="btn"
                  disabled={loadingMore || loading}
                  onClick={onLoadMore}
                >
                  {loadingMore
                    ? "Loading more outfits…"
                    : `Load more outfits (${data.outfits.length} of ${data.total_valid_candidates} shown)`}
                </button>
              </div>
            )}
          </div>

          <aside className="gap-card" aria-label="Wardrobe gap recommendation">
            <div className="gap-eyebrow">
              <span className="gap-tag">
                <Sparkles size={12} style={{ verticalAlign: "text-bottom", marginRight: 4 }} />
                Wardrobe Gap
              </span>
              <span
                className="badge"
                style={{
                  background: "rgba(255,255,255,0.14)",
                  color: "#eef7f1",
                  borderColor: "rgba(255,255,255,0.22)",
                }}
              >
                {data.gap.source_label}
              </span>
            </div>

            <h2 className="gap-headline">{data.gap.headline}</h2>
            <p className="gap-copy">{data.gap.plain_explanation}</p>

            {data.gap.pairing_insight && (
              <div
                style={{
                  marginBottom: 12,
                  padding: "9px 11px",
                  borderRadius: 10,
                  background: "rgba(255,255,255,0.1)",
                  fontSize: 12,
                  lineHeight: 1.45,
                }}
              >
                <div style={{ fontWeight: 700, marginBottom: 4 }}>Best colors to look for</div>
                {data.gap.recommended_colors && data.gap.recommended_colors.length > 0 && (
                  <div style={{ display: "flex", gap: 6, flexWrap: "wrap", marginBottom: 5 }}>
                    {data.gap.recommended_colors.map((c) => (
                      <span
                        key={c}
                        className="badge"
                        style={{
                          background: "rgba(255,255,255,0.18)",
                          color: "#ffffff",
                          borderColor: "rgba(255,255,255,0.28)",
                          fontSize: 11,
                        }}
                      >
                        {c}
                      </span>
                    ))}
                  </div>
                )}
                <div style={{ opacity: 0.9 }}>{data.gap.pairing_insight}</div>
              </div>
            )}

            <div className="gap-stats-row tabular">
              <div className="gap-stat">
                <div className="gap-stat-num">+{data.gap.unlocked_combinations}</div>
                <div className="gap-stat-label">New valid outfits unlocked</div>
              </div>
              <div className="gap-stat">
                <div className="gap-stat-num">
                  {data.gap.baseline_combinations} → {data.gap.projected_combinations}
                </div>
                <div className="gap-stat-label">Total wardrobe combinations</div>
              </div>
            </div>

            {data.gap.wus_score !== null && data.gap.wus_score !== undefined && (
              <div
                style={{
                  marginTop: 12,
                  padding: "10px 12px",
                  borderRadius: 10,
                  background: "rgba(255,255,255,0.09)",
                  fontSize: 12,
                  lineHeight: 1.45,
                }}
                className="tabular"
              >
                <div style={{ display: "flex", justifyContent: "space-between", fontWeight: 700 }}>
                  <span>Provisional WUS Score</span>
                  <span>
                    {data.gap.wus_score.toFixed(3)} ({data.gap.wus_status ?? "partial"})
                  </span>
                </div>
                <div style={{ opacity: 0.88, fontSize: 11, marginTop: 4 }}>
                  Simulated synthetic category addition (not a real retail product). Uses provisional starting weights
                  {data.gap.wus_config_ref ? ` (${data.gap.wus_config_ref})` : ""}.
                </div>
                {data.gap.wus_missing && data.gap.wus_missing.length > 0 && (
                  <div style={{ opacity: 0.82, fontSize: 11, marginTop: 4 }}>
                    Unavailable (null) WUS inputs:{" "}
                    {data.gap.wus_missing.map((m) => m.component).join(", ")}
                  </div>
                )}
              </div>
            )}

            {data.gap.unlocked_templates.length > 0 && (
              <div>
                <div className="gap-alt-title">Templates unlocked</div>
                <div className="gap-templates">
                  {data.gap.unlocked_templates.map((tpl) => (
                    <span key={tpl} className="gap-template-pill">
                      {tpl}
                    </span>
                  ))}
                </div>
              </div>
            )}

            {data.gap.alternative_gaps.length > 0 && (
              <div className="gap-alt-list">
                <div className="gap-alt-title">Next best additions</div>
                {data.gap.alternative_gaps.map((alt) => (
                  <div key={alt.category} className="gap-alt-row tabular">
                    <span>{alt.label}</span>
                    <strong>+{alt.unlocked_combinations} outfits</strong>
                  </div>
                ))}
              </div>
            )}

            <button
              type="button"
              className="btn gap-cta"
              onClick={() => onOpenUpload(data.gap.recommended_category)}
            >
              <Plus size={15} />
              Upload{" "}
              {data.gap.recommended_category
                ? categoryLabels[data.gap.recommended_category] ?? data.gap.recommended_category
                : "garment"}{" "}
              photo
            </button>
          </aside>
        </div>
      ) : null}

      {compareOutfits.length > 0 && (
        <div className="compare-tray" role="region" aria-label="Outfit comparison selector">
          <div style={{ display: "flex", alignItems: "center", gap: 10, flexWrap: "wrap" }}>
            <GitCompare size={16} />
            <strong>
              {compareOutfits.length === 1
                ? `1 outfit selected (Model #${compareOutfits[0].model_rank ?? compareOutfits[0].rank}) — select 1 more to compare`
                : `Ready to compare Model #${compareOutfits[0].model_rank ?? compareOutfits[0].rank} vs Model #${
                    compareOutfits[1].model_rank ?? compareOutfits[1].rank
                  }`}
            </strong>
          </div>
          <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
            <button type="button" className="btn btn-sm" onClick={() => setCompareIds([])}>
              Clear
            </button>
            <button
              type="button"
              className="btn btn-primary btn-sm"
              disabled={compareOutfits.length < 2}
              onClick={() => setCompareOpen(true)}
            >
              Compare side by side
            </button>
          </div>
        </div>
      )}

      <OutfitCompareModal
        open={compareOpen && compareOutfits.length === 2}
        occasionLabel={data?.occasion_label ?? occasion}
        categories={categories}
        left={compareOutfits[0] ?? null}
        right={compareOutfits[1] ?? null}
        onClose={() => setCompareOpen(false)}
      />
    </section>
  );
}
