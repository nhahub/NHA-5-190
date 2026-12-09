import { useEffect, useRef, useState } from "react";
import {
  AlertTriangle,
  Ban,
  CheckCircle2,
  ExternalLink,
  Lock,
  RefreshCw,
  RotateCcw,
  ShoppingBag,
  Sparkles,
  Undo2,
  Unlock,
} from "lucide-react";
import { api } from "../api";
import type {
  CatalogMatchesResponse,
  CategoryMeta,
  ControlledOutfitResponse,
  RankedOutfitResponse,
  ReliableGapV2Response,
  ReplacePieceResponse,
} from "../types";

interface ControlledOutfitStudioProps {
  occasion: string;
  occasionLabel: string;
  categories: CategoryMeta[];
  initialOutfit?: RankedOutfitResponse | null;
  onWearLogged?: () => void;
  onNotify?: (msg: string) => void;
}

export function ControlledOutfitStudio({
  occasion,
  occasionLabel,
  categories,
  initialOutfit = null,
  onWearLogged,
  onNotify,
}: ControlledOutfitStudioProps) {
  const [open, setOpen] = useState(false);
  const [currentOutfit, setCurrentOutfit] = useState<RankedOutfitResponse | null>(initialOutfit);
  const [historyStack, setHistoryStack] = useState<RankedOutfitResponse[]>([]);
  const [lockedIds, setLockedIds] = useState<string[]>([]);
  const [excludedIds, setExcludedIds] = useState<string[]>([]);
  const [shownIds, setShownIds] = useState<string[]>([]);

  const [controlledMeta, setControlledMeta] = useState<ControlledOutfitResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const [replacingItemId, setReplacingItemId] = useState<string | null>(null);
  const [replaceResult, setReplaceResult] = useState<ReplacePieceResponse | null>(null);
  const [replaceLoading, setReplaceLoading] = useState(false);

  const [wearing, setWearing] = useState(false);

  // Reliable Gap Analysis v2 + Egyptian Brand Catalog panel
  const [gapOpen, setGapOpen] = useState(false);
  const [gapLoading, setGapLoading] = useState(false);
  const [gapV2, setGapV2] = useState<ReliableGapV2Response | null>(null);
  const [catalogMatches, setCatalogMatches] = useState<CatalogMatchesResponse | null>(null);
  const [gapError, setGapError] = useState<string | null>(null);

  const reqSeqRef = useRef(0);
  const categoryLabels = Object.fromEntries(categories.map((c) => [c.id, c.label]));

  // Reset controlled state cleanly when occasion changes
  useEffect(() => {
    reqSeqRef.current += 1;
    setCurrentOutfit(initialOutfit);
    setHistoryStack([]);
    setShownIds(initialOutfit ? [initialOutfit.outfit_id] : []);
    setControlledMeta(null);
    setReplaceResult(null);
    setReplacingItemId(null);
    setError(null);
    setGapV2(null);
    setCatalogMatches(null);
  }, [occasion, initialOutfit?.outfit_id]);

  const runControlledGenerate = async (overrides?: {
    locked?: string[];
    excluded?: string[];
    shown?: string[];
    previousId?: string | null;
    pushCurrentToHistory?: boolean;
  }) => {
    const seq = ++reqSeqRef.current;
    const useLocked = overrides?.locked ?? lockedIds;
    const useExcluded = overrides?.excluded ?? excludedIds;
    const useShown = overrides?.shown ?? shownIds;
    const usePrevId = overrides?.previousId !== undefined ? overrides.previousId : currentOutfit?.outfit_id ?? null;

    setLoading(true);
    setError(null);
    setReplaceResult(null);
    setReplacingItemId(null);
    try {
      const res = await api.generateControlledOutfit({
        occasion,
        locked_item_ids: useLocked,
        excluded_item_ids: useExcluded,
        shown_outfit_ids: useShown,
        previous_outfit_id: usePrevId,
        record_shown: true,
      });
      if (seq !== reqSeqRef.current) return;
      setControlledMeta(res);
      if (res.outfit) {
        if (overrides?.pushCurrentToHistory !== false && currentOutfit && currentOutfit.outfit_id !== res.outfit.outfit_id) {
          setHistoryStack((prev) => [...prev.slice(-14), currentOutfit]);
        }
        setCurrentOutfit(res.outfit);
        setShownIds((prev) => (prev.includes(res.outfit!.outfit_id) ? prev : [...prev, res.outfit!.outfit_id]));
      }
    } catch (err) {
      if (seq !== reqSeqRef.current) return;
      setError(err instanceof Error ? err.message : "Could not generate a controlled outfit.");
    } finally {
      if (seq === reqSeqRef.current) setLoading(false);
    }
  };

  const handleToggleLock = (itemId: string) => {
    setLockedIds((prev) => (prev.includes(itemId) ? prev.filter((id) => id !== itemId) : [...prev, itemId]));
  };

  const handleExcludePiece = (itemId: string, itemName: string) => {
    const nextExcluded = excludedIds.includes(itemId) ? excludedIds : [...excludedIds, itemId];
    const nextLocked = lockedIds.filter((id) => id !== itemId);
    setExcludedIds(nextExcluded);
    setLockedIds(nextLocked);
    onNotify?.(`Excluded "${itemName}" for this session.`);
    void runControlledGenerate({ locked: nextLocked, excluded: nextExcluded });
  };

  const handleClearExclusions = () => {
    setExcludedIds([]);
    void runControlledGenerate({ excluded: [] });
  };

  const handleClearLocks = () => {
    setLockedIds([]);
    void runControlledGenerate({ locked: [] });
  };

  const handleUndo = () => {
    if (historyStack.length === 0) return;
    const prevOutfit = historyStack[historyStack.length - 1];
    setHistoryStack((prev) => prev.slice(0, -1));
    setCurrentOutfit(prevOutfit);
    setReplaceResult(null);
    setReplacingItemId(null);
    onNotify?.("Restored previous outfit.");
  };

  const handleOpenReplace = async (itemId: string) => {
    if (!currentOutfit) return;
    if (replacingItemId === itemId) {
      setReplacingItemId(null);
      setReplaceResult(null);
      return;
    }
    setReplacingItemId(itemId);
    setReplaceLoading(true);
    setReplaceResult(null);
    setError(null);
    try {
      const res = await api.replaceOutfitPiece({
        occasion,
        current_outfit_item_ids: currentOutfit.pieces.map((p) => p.id),
        replace_item_id: itemId,
        locked_item_ids: lockedIds,
        excluded_item_ids: excludedIds,
        limit: 3,
      });
      setReplaceResult(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not find replacement pieces.");
    } finally {
      setReplaceLoading(false);
    }
  };

  const handleApplyReplacement = (nextOutfit: RankedOutfitResponse, replacementName: string) => {
    if (currentOutfit) {
      setHistoryStack((prev) => [...prev.slice(-14), currentOutfit]);
    }
    setCurrentOutfit(nextOutfit);
    setReplaceResult(null);
    setReplacingItemId(null);
    onNotify?.(`Swapped in "${replacementName}". Use Previous to undo.`);
  };

  const handleMarkWorn = async () => {
    if (!currentOutfit || wearing) return;
    setWearing(true);
    try {
      const rec = await api.logWornOutfit({
        outfit_id: currentOutfit.outfit_id,
        occasion,
      });
      if (rec.duplicate_prevented) {
        onNotify?.("This outfit was already logged as worn today (duplicate wear event prevented).");
      } else {
        onNotify?.("Logged outfit as worn today.");
      }
      onWearLogged?.();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not log worn outfit.");
    } finally {
      setWearing(false);
    }
  };

  const handleToggleReliableGaps = async () => {
    const nextOpen = !gapOpen;
    setGapOpen(nextOpen);
    if (!nextOpen || (gapV2 && catalogMatches)) return;
    setGapLoading(true);
    setGapError(null);
    try {
      const [gRes, cRes] = await Promise.all([
        api.getReliableGapsV2(occasion),
        api.getCatalogMatches(occasion, 3),
      ]);
      setGapV2(gRes);
      setCatalogMatches(cRes);
    } catch (err) {
      setGapError(err instanceof Error ? err.message : "Could not load reliable gap analysis.");
    } finally {
      setGapLoading(false);
    }
  };

  const displayOutfit = currentOutfit ?? initialOutfit;

  return (
    <div className="panel" style={{ padding: 18, marginBottom: 18 }}>
      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 12, flexWrap: "wrap" }}>
        <div>
          <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
            <Sparkles size={16} style={{ color: "var(--green-800)" }} />
            <h2 style={{ margin: 0, fontSize: 16 }}>
              Controlled Outfit Studio &amp; Reliable Additions
            </h2>
            <span className="badge badge-wardiq">Studio v2</span>
          </div>
          <p style={{ margin: "4px 0 0", fontSize: 12.5, color: "var(--ink-muted)" }}>
            Lock favorite pieces, replace one garment, exclude items for this session, or inspect exact wardrobe gaps for {occasionLabel}.
          </p>
        </div>
        <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
          <button
            type="button"
            className={`btn btn-sm ${open ? "btn-primary" : ""}`}
            aria-expanded={open}
            onClick={() => setOpen((v) => !v)}
          >
            <Lock size={13} />
            {open ? "Hide Outfit Controls" : "Lock & Customize Outfit"}
          </button>
          <button
            type="button"
            className={`btn btn-sm ${gapOpen ? "btn-primary" : ""}`}
            aria-expanded={gapOpen}
            onClick={handleToggleReliableGaps}
          >
            <ShoppingBag size={13} />
            {gapOpen ? "Hide Reliable Additions" : "Reliable Additions & Brands"}
          </button>
        </div>
      </div>

      {open && (
        <div style={{ marginTop: 14, paddingTop: 14, borderTop: "1px solid var(--border-subtle)" }}>
          {error && (
            <div className="alert-error" role="alert" style={{ marginBottom: 10 }}>
              {error}
            </div>
          )}

          {controlledMeta?.blocking_constraint && (
            <div className="alert-warning" role="alert" style={{ marginBottom: 10 }}>
              <div style={{ display: "flex", alignItems: "flex-start", gap: 8 }}>
                <AlertTriangle size={15} style={{ flexShrink: 0, marginTop: 2 }} />
                <div>
                  <strong>Constraint conflict:</strong> {controlledMeta.blocking_constraint}
                  {controlledMeta.relaxation_options.length > 0 && (
                    <div style={{ display: "flex", gap: 6, flexWrap: "wrap", marginTop: 8 }}>
                      {excludedIds.length > 0 && (
                        <button type="button" className="btn btn-sm" onClick={handleClearExclusions}>
                          Clear exclusions ({excludedIds.length})
                        </button>
                      )}
                      {lockedIds.length > 0 && (
                        <button type="button" className="btn btn-sm" onClick={handleClearLocks}>
                          Clear locks ({lockedIds.length})
                        </button>
                      )}
                    </div>
                  )}
                </div>
              </div>
            </div>
          )}

          {controlledMeta?.pool_exhausted && controlledMeta.exhaustion_message && (
            <div className="alert-info" role="status" style={{ marginBottom: 10 }}>
              {controlledMeta.exhaustion_message}
            </div>
          )}

          {/* Action toolbar */}
          <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap", marginBottom: 12 }}>
            <button
              type="button"
              className="btn btn-primary btn-sm"
              disabled={loading || !displayOutfit}
              onClick={() => void runControlledGenerate()}
            >
              <RefreshCw size={13} />
              {loading ? "Generating…" : "Generate another"}
            </button>
            <button
              type="button"
              className="btn btn-sm"
              disabled={historyStack.length === 0 || loading}
              onClick={handleUndo}
            >
              <Undo2 size={13} />
              Previous ({historyStack.length})
            </button>
            {displayOutfit && (
              <button
                type="button"
                className="btn btn-sm"
                disabled={wearing}
                onClick={handleMarkWorn}
              >
                <CheckCircle2 size={13} />
                {wearing ? "Logging…" : "Wear this"}
              </button>
            )}
            {lockedIds.length > 0 && (
              <button type="button" className="btn btn-sm" onClick={handleClearLocks}>
                <Unlock size={13} />
                Clear locks ({lockedIds.length})
              </button>
            )}
            {excludedIds.length > 0 && (
              <button type="button" className="btn btn-sm" onClick={handleClearExclusions}>
                <RotateCcw size={13} />
                Clear exclusions ({excludedIds.length})
              </button>
            )}
          </div>

          {controlledMeta?.why_this_outfit && (
            <div style={{ fontSize: 12.5, color: "var(--green-900)", marginBottom: 10 }}>
              <strong>Why this outfit:</strong> {controlledMeta.why_this_outfit}
            </div>
          )}

          {displayOutfit ? (
            <>
              <div style={{ display: "grid", gridTemplateColumns: "repeat(auto-fill, minmax(175px, 1fr))", gap: 10 }}>
                {displayOutfit.pieces.map((piece) => {
                  const isLocked = lockedIds.includes(piece.id);
                  const isReplacing = replacingItemId === piece.id;
                  return (
                    <div
                      key={piece.id}
                      style={{
                        border: isLocked ? "2px solid var(--green-700)" : "1px solid var(--border-subtle)",
                        borderRadius: 10,
                        padding: 10,
                        background: "var(--surface-1)",
                      }}
                    >
                      {piece.photo_url && (
                        <img
                          src={piece.photo_url}
                          alt={piece.name}
                          style={{ width: "100%", height: 110, objectFit: "cover", borderRadius: 6, marginBottom: 6 }}
                        />
                      )}
                      <div style={{ fontSize: 11, color: "var(--ink-muted)", textTransform: "uppercase" }}>
                        {categoryLabels[piece.category] ?? piece.category}
                      </div>
                      <div style={{ fontWeight: 600, fontSize: 13, marginBottom: 8 }}>{piece.name}</div>
                      <div style={{ display: "flex", gap: 4, flexWrap: "wrap" }}>
                        <button
                          type="button"
                          className={`btn btn-sm ${isLocked ? "btn-primary" : ""}`}
                          aria-pressed={isLocked}
                          onClick={() => handleToggleLock(piece.id)}
                          style={{ fontSize: 11, padding: "3px 7px" }}
                        >
                          {isLocked ? <Lock size={11} /> : <Unlock size={11} />}
                          {isLocked ? "Locked" : "Lock"}
                        </button>
                        <button
                          type="button"
                          className={`btn btn-sm ${isReplacing ? "btn-primary" : ""}`}
                          onClick={() => void handleOpenReplace(piece.id)}
                          style={{ fontSize: 11, padding: "3px 7px" }}
                        >
                          Replace
                        </button>
                        <button
                          type="button"
                          className="btn btn-ghost btn-sm"
                          onClick={() => handleExcludePiece(piece.id, piece.name)}
                          title="Exclude from this recommendation session (does not delete)"
                          style={{ fontSize: 11, padding: "3px 6px" }}
                        >
                          <Ban size={11} />
                          Exclude
                        </button>
                      </div>
                    </div>
                  );
                })}
              </div>

              {replacingItemId && (
                <div
                  style={{
                    marginTop: 12,
                    padding: 12,
                    borderRadius: 10,
                    background: "var(--surface-2, #f7f5f0)",
                    border: "1px solid var(--border-subtle)",
                  }}
                >
                  <div style={{ fontWeight: 600, fontSize: 13, marginBottom: 6 }}>
                    Same-role replacement options (all other pieces stay fixed)
                  </div>
                  {replaceLoading ? (
                    <div style={{ fontSize: 12.5, color: "var(--ink-muted)" }}>Ranking valid replacements…</div>
                  ) : replaceResult && replaceResult.alternatives.length > 0 ? (
                    <div style={{ display: "grid", gap: 8 }}>
                      {replaceResult.alternatives.map((alt) => (
                        <div
                          key={alt.replacement_item_id}
                          style={{
                            display: "flex",
                            justifyContent: "space-between",
                            alignItems: "center",
                            gap: 10,
                            padding: "8px 10px",
                            background: "var(--surface-1)",
                            borderRadius: 8,
                            border: "1px solid var(--border-subtle)",
                            flexWrap: "wrap",
                          }}
                        >
                          <div>
                            <strong>{alt.replacement_item_name}</strong>{" "}
                            <span style={{ fontSize: 12, color: "var(--ink-muted)" }}>
                              ({alt.replacement_color_name}) — {alt.reason}
                            </span>
                          </div>
                          <button
                            type="button"
                            className="btn btn-primary btn-sm"
                            onClick={() => handleApplyReplacement(alt.outfit, alt.replacement_item_name)}
                          >
                            Use piece
                          </button>
                        </div>
                      ))}
                    </div>
                  ) : (
                    <div style={{ fontSize: 12.5, color: "var(--ink-muted)" }}>
                      {replaceResult?.message || "No alternative piece available in this category."}
                    </div>
                  )}
                </div>
              )}
            </>
          ) : (
            <div style={{ fontSize: 13, color: "var(--ink-muted)" }}>
              No eligible outfit is available under the current availability, lock, and exclusion constraints.
            </div>
          )}
        </div>
      )}

      {gapOpen && (
        <div style={{ marginTop: 14, paddingTop: 14, borderTop: "1px solid var(--border-subtle)" }}>
          {gapLoading ? (
            <div style={{ fontSize: 13, color: "var(--ink-muted)" }}>
              Computing exact structural combinations &amp; checking Egyptian brand catalog…
            </div>
          ) : gapError ? (
            <div className="alert-error" role="alert">
              {gapError}
            </div>
          ) : (
            gapV2 && (
              <div style={{ display: "grid", gap: 12 }}>
                <div>
                  <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
                    <strong>{gapV2.headline}</strong>
                    <span className="badge badge-wardiq tabular">
                      Baseline: {gapV2.exact_structural_baseline.toLocaleString()} exact structural outfits
                    </span>
                    {gapV2.is_core_pool_truncated && (
                      <span className="badge badge-demo">
                        Core pool capped at {gapV2.evaluated_pool_cap}
                      </span>
                    )}
                  </div>
                  <p style={{ margin: "6px 0 0", fontSize: 13, color: "var(--ink-secondary)" }}>
                    {gapV2.summary}
                  </p>
                  {gapV2.coverage_disclosure && (
                    <p style={{ margin: "6px 0 0", fontSize: 12, color: "var(--ink-muted)" }}>
                      {gapV2.coverage_disclosure}
                    </p>
                  )}
                </div>

                {catalogMatches && (
                  <div
                    style={{
                      padding: 12,
                      borderRadius: 10,
                      background: "var(--surface-2, #f7f5f0)",
                      border: "1px solid var(--border-subtle)",
                    }}
                  >
                    <div style={{ fontWeight: 600, fontSize: 13, marginBottom: 4 }}>
                      Independent Egyptian Online-Brand Matches
                    </div>
                    <p style={{ margin: "0 0 8px", fontSize: 12.5, color: "var(--ink-muted)" }}>
                      {catalogMatches.message}
                    </p>
                    {catalogMatches.matches.length > 0 && (
                      <div style={{ display: "grid", gap: 8 }}>
                        {catalogMatches.matches.map((m) => (
                          <div
                            key={m.product_id}
                            style={{
                              padding: 10,
                              borderRadius: 8,
                              background: "var(--surface-1)",
                              border: "1px solid var(--border-subtle)",
                              display: "flex",
                              justifyContent: "space-between",
                              alignItems: "center",
                              gap: 10,
                              flexWrap: "wrap",
                            }}
                          >
                            <div>
                              <div style={{ fontWeight: 600, fontSize: 13 }}>
                                {m.brand_name} — {m.title}
                              </div>
                              <div style={{ fontSize: 12, color: "var(--ink-secondary)" }}>
                                {m.why_this_addition}
                              </div>
                              {m.supporting_owned_pieces.length > 0 && (
                                <div style={{ fontSize: 11.5, color: "var(--ink-muted)", marginTop: 2 }}>
                                  Pairs with: {m.supporting_owned_pieces.map((p) => p.name).join(", ")}
                                </div>
                              )}
                            </div>
                            <a
                              href={m.source_url}
                              target="_blank"
                              rel="noopener noreferrer"
                              className="btn btn-sm"
                            >
                              View at {m.brand_name}
                              <ExternalLink size={12} />
                            </a>
                          </div>
                        ))}
                      </div>
                    )}
                  </div>
                )}
              </div>
            )
          )}
        </div>
      )}
    </div>
  );
}
