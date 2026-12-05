import { useEffect, useRef } from "react";
import { CheckCircle2, GitCompare, ThumbsDown, ThumbsUp, X } from "lucide-react";
import type { CategoryMeta, RankedOutfitResponse } from "../types";

interface OutfitCompareModalProps {
  open: boolean;
  occasionLabel: string;
  categories: CategoryMeta[];
  left: RankedOutfitResponse | null;
  right: RankedOutfitResponse | null;
  onClose: () => void;
}

function pct(score: number): string {
  return `${Math.round(score * 100)}%`;
}

function formatFeedback(action: "like" | "dislike" | null): string {
  if (action === "like") return "Liked by you";
  if (action === "dislike") return "Disliked by you";
  return "No explicit feedback";
}

export function OutfitCompareModal({
  open,
  occasionLabel,
  categories,
  left,
  right,
  onClose,
}: OutfitCompareModalProps) {
  const closeBtnRef = useRef<HTMLButtonElement | null>(null);

  useEffect(() => {
    if (!open) return;
    const prevActive = document.activeElement as HTMLElement | null;
    closeBtnRef.current?.focus();
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKeyDown);
    return () => {
      window.removeEventListener("keydown", onKeyDown);
      prevActive?.focus();
    };
  }, [open, onClose]);

  if (!open || !left || !right) return null;

  const catLabels = Object.fromEntries(categories.map((c) => [c.id, c.label]));
  const leftIds = new Set(left.pieces.map((p) => p.id));
  const rightIds = new Set(right.pieces.map((p) => p.id));

  const sharedPieces = left.pieces.filter((p) => rightIds.has(p.id));
  const onlyLeft = left.pieces.filter((p) => !rightIds.has(p.id));
  const onlyRight = right.pieces.filter((p) => !leftIds.has(p.id));

  const leftModelRank = left.model_rank ?? left.rank;
  const rightModelRank = right.model_rank ?? right.rank;
  const finalDelta = Math.round((left.scores.final - right.scores.final) * 100);
  const compatDelta = Math.round((left.scores.compatibility - right.scores.compatibility) * 100);

  const summaryPoints: string[] = [];
  if (finalDelta > 0) {
    summaryPoints.push(
      `Outfit A (Model #${leftModelRank}) scores ${finalDelta} points higher overall than Outfit B (Model #${rightModelRank}).`
    );
  } else if (finalDelta < 0) {
    summaryPoints.push(
      `Outfit B (Model #${rightModelRank}) scores ${Math.abs(finalDelta)} points higher overall than Outfit A (Model #${leftModelRank}).`
    );
  } else {
    summaryPoints.push(
      `Both outfits have the same rounded overall score (${pct(left.scores.final)}); tie-breaking follows WARDIQ M4 rerank order.`
    );
  }

  if (compatDelta !== 0) {
    const higher = compatDelta > 0 ? "Outfit A" : "Outfit B";
    summaryPoints.push(
      `${higher} has higher pairwise compatibility (${Math.abs(compatDelta)} points difference via ${
        left.scores.compatibility_source.toLowerCase().includes("provisional")
          ? "provisional uncalibrated M3 LR"
          : "WARDIQ M3 compatibility"
      }).`
    );
  } else {
    summaryPoints.push("Both outfits have identical pairwise compatibility scores.");
  }

  if (left.scores.context === null && right.scores.context === null) {
    summaryPoints.push(
      `Occasion context (${occasionLabel}): No evidence for either outfit (missing explicit garment tags remain null).`
    );
  } else {
    const lc = left.scores.context === null ? "No evidence" : pct(left.scores.context);
    const rc = right.scores.context === null ? "No evidence" : pct(right.scores.context);
    summaryPoints.push(`Occasion context (${occasionLabel}): Outfit A is ${lc} vs Outfit B at ${rc}.`);
  }

  if (left.scores.preference === null && right.scores.preference === null) {
    summaryPoints.push("Explicit preference: No evidence yet for either outfit.");
  } else {
    const lp = left.scores.preference === null ? "No evidence" : pct(left.scores.preference);
    const rp = right.scores.preference === null ? "No evidence" : pct(right.scores.preference);
    summaryPoints.push(`Explicit preference: Outfit A is ${lp} vs Outfit B at ${rp}.`);
  }

  if (sharedPieces.length > 0) {
    summaryPoints.push(
      `Shared garments (${sharedPieces.length}): ${sharedPieces.map((p) => p.name).join(", ")}.`
    );
  } else {
    summaryPoints.push("No garments are shared between these two outfits (100% distinct pieces).");
  }

  const renderColumn = (label: string, outfit: RankedOutfitResponse, uniqueIds: Set<string>) => {
    const modelRank = outfit.model_rank ?? outfit.rank;
    const isProvisional = outfit.scores.compatibility_source.toLowerCase().includes("provisional");
    return (
      <div className="compare-col">
        <div className="compare-col-head">
          <div>
            <span className="compare-col-eyebrow">{label}</span>
            <h3 className="compare-col-title">
              Model Rank #{modelRank}
              {outfit.display_rank && outfit.display_rank !== modelRank ? ` · Display #${outfit.display_rank}` : ""}
            </h3>
            <div className="outfit-id-code">{outfit.outfit_id}</div>
          </div>
          <div className="final-score-box">
            <span className="final-score-value tabular">{pct(outfit.scores.final)}</span>
            <span className="final-score-label">Final</span>
          </div>
        </div>

        <div className="compare-pieces-grid">
          {outfit.pieces.map((piece) => {
            const isShared = !uniqueIds.has(piece.id);
            return (
              <div key={piece.id} className={`compare-piece-card ${isShared ? "shared" : "distinct"}`}>
                <div className="compare-piece-thumb-wrap">
                  {piece.photo_url ? (
                    <img src={piece.photo_url} alt={piece.name} className="compare-piece-thumb" />
                  ) : (
                    <div className="compare-piece-thumb placeholder">No photo</div>
                  )}
                  <span className={`compare-piece-pill ${isShared ? "shared" : "distinct"}`}>
                    {isShared ? "Shared" : "Unique"}
                  </span>
                </div>
                <div className="piece-meta">
                  <div className="piece-cat">
                    {catLabels[piece.category] ?? piece.category} · {piece.dominant_color_name}
                  </div>
                  <div className="piece-name">{piece.name}</div>
                </div>
              </div>
            );
          })}
        </div>

        <div className="compare-metrics-list">
          <div className="compare-metric-row">
            <span>Compatibility (M3 OCS)</span>
            <strong className="tabular">
              {pct(outfit.scores.compatibility)}{" "}
              {isProvisional ? <em className="compare-muted-note">(provisional)</em> : null}
            </strong>
          </div>
          <div className="compare-metric-row">
            <span>Occasion Context ({occasionLabel})</span>
            <strong className="tabular">
              {outfit.scores.context === null ? "— No evidence" : pct(outfit.scores.context)}
            </strong>
          </div>
          <div className="compare-metric-row">
            <span>Explicit Preference (M4)</span>
            <strong className="tabular">
              {outfit.scores.preference === null ? "— No evidence" : pct(outfit.scores.preference)}
            </strong>
          </div>
          <div className="compare-metric-row">
            <span>User Feedback</span>
            <strong style={{ display: "inline-flex", alignItems: "center", gap: 5 }}>
              {outfit.feedback_action === "like" && <ThumbsUp size={13} />}
              {outfit.feedback_action === "dislike" && <ThumbsDown size={13} />}
              {formatFeedback(outfit.feedback_action)}
            </strong>
          </div>
        </div>
      </div>
    );
  };

  return (
    <div className="modal-backdrop" role="dialog" aria-modal="true" aria-labelledby="compare-modal-title">
      <div className="modal-card modal-card-wide">
        <div className="modal-header">
          <div>
            <div style={{ display: "inline-flex", alignItems: "center", gap: 7, marginBottom: 4 }}>
              <GitCompare size={17} style={{ color: "var(--green-800)" }} />
              <span className="badge badge-wardiq">Evidence-only side-by-side comparison</span>
            </div>
            <h2 id="compare-modal-title" className="modal-title">
              Compare Two Outfits ({occasionLabel})
            </h2>
            <p className="section-subtitle" style={{ marginTop: 4 }}>
              Compares actual garments, WARDIQ M3/M4 scores, explicit tags, and feedback without invented material or weather claims.
            </p>
          </div>
          <button
            ref={closeBtnRef}
            type="button"
            className="btn btn-ghost btn-sm"
            onClick={onClose}
            aria-label="Close comparison"
          >
            <X size={18} />
          </button>
        </div>

        <div className="compare-summary-box">
          <div style={{ display: "flex", alignItems: "center", gap: 7, fontWeight: 700, marginBottom: 6 }}>
            <CheckCircle2 size={15} style={{ color: "var(--green-800)" }} />
            Why these two outfits differ
          </div>
          <ul className="compare-summary-list">
            {summaryPoints.map((pt, idx) => (
              <li key={idx}>{pt}</li>
            ))}
          </ul>
          <div style={{ fontSize: 11.5, color: "var(--ink-muted)", marginTop: 6 }}>
            Note: Missing context or preference values stay null (&ldquo;No evidence&rdquo;). Provisional M3 LR scores are uncalibrated co-occurrence estimates, not guaranteed probabilities.
          </div>
        </div>

        <div className="compare-grid">
          {renderColumn("Outfit A", left, new Set(onlyLeft.map((p) => p.id)))}
          {renderColumn("Outfit B", right, new Set(onlyRight.map((p) => p.id)))}
        </div>

        <div className="modal-footer">
          <button type="button" className="btn btn-primary" onClick={onClose}>
            Done comparing
          </button>
        </div>
      </div>
    </div>
  );
}
