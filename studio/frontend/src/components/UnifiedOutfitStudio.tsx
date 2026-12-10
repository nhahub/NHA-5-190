import { useEffect, useMemo, useRef, useState } from "react";
import {
  AlertTriangle,
  Ban,
  Bookmark,
  BookmarkCheck,
  CalendarCheck2,
  Check,
  CloudRain,
  ExternalLink,
  History,
  Lock,
  RefreshCw,
  RotateCcw,
  ShoppingBag,
  Shuffle,
  Sparkles,
  Sun,
  Thermometer,
  Trash2,
  Undo2,
  Unlock,
  Wind,
} from "lucide-react";
import { api } from "../api";
import type {
  CatalogMatchesResponse,
  CategoryMeta,
  ControlledOutfitResponse,
  RankedOutfitResponse,
  ReliableGapV2Response,
  ReplacePieceResponse,
  TodayOutfitResponse,
  WearLogSummaryResponse,
  WeatherConditionMeta,
} from "../types";

interface UnifiedOutfitStudioProps {
  occasion: string;
  occasionLabel: string;
  weatherConditions: WeatherConditionMeta[];
  categories: CategoryMeta[];
  wearSummary: WearLogSummaryResponse | null;
  initialOutfit?: RankedOutfitResponse | null;
  savingOutfitId: string | null;
  onToggleSaveOutfit: (outfit: RankedOutfitResponse) => void;
  onWearLogged: () => void;
  onNotify: (msg: string) => void;
}

const DEFAULT_WEATHER: WeatherConditionMeta[] = [
  { id: "warm", label: "Warm", description: "Hot or sunny weather" },
  { id: "mild", label: "Mild", description: "Comfortable spring/autumn" },
  { id: "cool", label: "Cool", description: "Crisp or cold weather" },
  { id: "rainy", label: "Rainy", description: "Wet weather" },
];

function weatherIcon(id: string) {
  if (id === "warm") return <Sun size={13} />;
  if (id === "cool") return <Wind size={13} />;
  if (id === "rainy") return <CloudRain size={13} />;
  return <Thermometer size={13} />;
}

export function UnifiedOutfitStudio({
  occasion,
  occasionLabel,
  weatherConditions,
  categories,
  wearSummary,
  initialOutfit = null,
  savingOutfitId,
  onToggleSaveOutfit,
  onWearLogged,
  onNotify,
}: UnifiedOutfitStudioProps) {
  const weatherOptions = weatherConditions.length > 0 ? weatherConditions : DEFAULT_WEATHER;
  const categoryLabels = useMemo(
    () => Object.fromEntries(categories.map((c) => [c.id, c.label])),
    [categories]
  );

  // Unified generator state (no duplicate Today vs Controlled generators)
  const [selectedWeather, setSelectedWeather] = useState<string>("");
  const [activeOutfit, setActiveOutfit] = useState<RankedOutfitResponse | null>(null);
  const [historyStack, setHistoryStack] = useState<RankedOutfitResponse[]>([]);
  const [todayMeta, setTodayMeta] = useState<TodayOutfitResponse | null>(null);
  const [controlledMeta, setControlledMeta] = useState<ControlledOutfitResponse | null>(null);
  const [builderOpen, setBuilderOpen] = useState(false);

  const [lockedIds, setLockedIds] = useState<string[]>([]);
  const [excludedIds, setExcludedIds] = useState<string[]>([]);
  const [seenIds, setSeenIds] = useState<string[]>([]);

  const [generating, setGenerating] = useState(false);
  const [loggingWear, setLoggingWear] = useState(false);
  const [wornOutfitIdsToday, setWornOutfitIdsToday] = useState<string[]>([]);
  const [showHistory, setShowHistory] = useState(false);
  const [error, setError] = useState<string | null>(null);

  // Piece replacement state with strict request-generation & state-snapshot guards (Defect E fix)
  const [replacingItemId, setReplacingItemId] = useState<string | null>(null);
  const [replaceResult, setReplaceResult] = useState<ReplacePieceResponse | null>(null);
  const [replaceStateKey, setReplaceStateKey] = useState<string | null>(null);
  const [replaceLoading, setReplaceLoading] = useState(false);

  // Connected Wardrobe Additions (Reliable Gap v2 + Egyptian Brand Catalog)
  const [gapOpen, setGapOpen] = useState(false);
  const [gapLoading, setGapLoading] = useState(false);
  const [gapV2, setGapV2] = useState<ReliableGapV2Response | null>(null);
  const [catalogMatches, setCatalogMatches] = useState<CatalogMatchesResponse | null>(null);
  const [gapError, setGapError] = useState<string | null>(null);

  // Separate monotonic generation tokens for generator vs piece-replacement vs gap lookups
  const genOpRef = useRef(0);
  const replaceOpRef = useRef(0);
  const gapOpRef = useRef(0);

  const currentOutfit = activeOutfit ?? (builderOpen ? initialOutfit : null);

  // Compute canonical state key for validating replacement responses and applications
  const computeReplaceStateKey = (
    occ: string,
    weather: string,
    outfit: RankedOutfitResponse | null,
    targetId: string | null,
    locked: string[],
    excluded: string[]
  ): string =>
    JSON.stringify({
      occ,
      weather,
      oid: outfit?.outfit_id ?? "",
      pids: outfit ? outfit.pieces.map((p) => p.id) : [],
      target: targetId ?? "",
      locked: [...locked].sort(),
      excluded: [...excluded].sort(),
    });

  const liveStateKeyRef = useRef("");
  liveStateKeyRef.current = computeReplaceStateKey(
    occasion,
    selectedWeather,
    currentOutfit,
    replacingItemId,
    lockedIds,
    excludedIds
  );

  const invalidateReplacements = () => {
    replaceOpRef.current += 1;
    setReplacingItemId(null);
    setReplaceResult(null);
    setReplaceStateKey(null);
    setReplaceLoading(false);
  };

  // Reset generator & invalidate ALL in-flight async work when occasion or manual weather changes
  useEffect(() => {
    genOpRef.current += 1;
    replaceOpRef.current += 1;
    gapOpRef.current += 1;
    setActiveOutfit(null);
    setHistoryStack([]);
    setTodayMeta(null);
    setControlledMeta(null);
    setSeenIds([]);
    setReplacingItemId(null);
    setReplaceResult(null);
    setReplaceStateKey(null);
    setReplaceLoading(false);
    setError(null);
    setGenerating(false);
    setLoggingWear(false);
    setGapV2(null);
    setCatalogMatches(null);
    return () => {
      genOpRef.current += 1;
      replaceOpRef.current += 1;
      gapOpRef.current += 1;
    };
  }, [occasion, selectedWeather]);

  // Invalidate any pending replacement whenever locks, exclusions, or active outfit change
  useEffect(() => {
    replaceOpRef.current += 1;
    setReplacingItemId(null);
    setReplaceResult(null);
    setReplaceStateKey(null);
    setReplaceLoading(false);
  }, [currentOutfit?.outfit_id, lockedIds.join(","), excludedIds.join(",")]);

  const hasConstraints = lockedIds.length > 0 || excludedIds.length > 0;

  // Unified Daily Generate (used when no locks/exclusions are active)
  const handleGenerateDaily = async (shuffle: boolean) => {
    const op = ++genOpRef.current;
    invalidateReplacements();
    setGenerating(true);
    setError(null);
    setControlledMeta(null);
    const exclude = shuffle && currentOutfit ? [...seenIds, currentOutfit.outfit_id] : [];
    try {
      const res = await api.generateTodayOutfit({
        occasion,
        weather: selectedWeather || null,
        exclude_outfit_ids: exclude,
        avoid_recent_days: 3,
      });
      if (op !== genOpRef.current) return;
      setTodayMeta(res);
      if (res.outfit) {
        if (shuffle && currentOutfit && currentOutfit.outfit_id !== res.outfit.outfit_id) {
          setHistoryStack((prev) => [...prev.slice(-14), currentOutfit]);
        }
        setActiveOutfit(res.outfit);
        setSeenIds(res.pool_exhausted ? [res.outfit.outfit_id] : [...exclude, res.outfit.outfit_id]);
      }
    } catch (err) {
      if (op !== genOpRef.current) return;
      setError(err instanceof Error ? err.message : "Could not generate an outfit.");
    } finally {
      if (op === genOpRef.current) setGenerating(false);
    }
  };

  // Unified Controlled Regenerate (respects locks, exclusions, quality floor & meaningful core changes)
  const handleControlledGenerate = async (overrides?: {
    locked?: string[];
    excluded?: string[];
    shown?: string[];
    previousId?: string | null;
    pushHistory?: boolean;
  }) => {
    const op = ++genOpRef.current;
    invalidateReplacements();
    const useLocked = overrides?.locked ?? lockedIds;
    const useExcluded = overrides?.excluded ?? excludedIds;
    const useShown = overrides?.shown ?? seenIds;
    const usePrevId =
      overrides?.previousId !== undefined ? overrides.previousId : currentOutfit?.outfit_id ?? null;

    setGenerating(true);
    setError(null);
    setTodayMeta(null);
    setBuilderOpen(true);
    try {
      const res = await api.generateControlledOutfit({
        occasion,
        weather: selectedWeather || null,
        locked_item_ids: useLocked,
        excluded_item_ids: useExcluded,
        shown_outfit_ids: useShown,
        previous_outfit_id: usePrevId,
        record_shown: true,
      });
      if (op !== genOpRef.current) return;
      setControlledMeta(res);
      if (res.outfit) {
        if (
          overrides?.pushHistory !== false &&
          currentOutfit &&
          currentOutfit.outfit_id !== res.outfit.outfit_id
        ) {
          setHistoryStack((prev) => [...prev.slice(-14), currentOutfit]);
        }
        setActiveOutfit(res.outfit);
        setSeenIds((prev) =>
          prev.includes(res.outfit!.outfit_id) ? prev : [...prev, res.outfit!.outfit_id]
        );
      }
    } catch (err) {
      if (op !== genOpRef.current) return;
      setError(err instanceof Error ? err.message : "Could not generate a controlled outfit.");
    } finally {
      if (op === genOpRef.current) setGenerating(false);
    }
  };

  const handleToggleLock = (itemId: string) => {
    invalidateReplacements();
    setBuilderOpen(true);
    if (!activeOutfit && initialOutfit) {
      setActiveOutfit(initialOutfit);
    }
    setLockedIds((prev) => (prev.includes(itemId) ? prev.filter((id) => id !== itemId) : [...prev, itemId]));
  };

  const handleExcludePiece = (itemId: string, itemName: string) => {
    const nextExcluded = excludedIds.includes(itemId) ? excludedIds : [...excludedIds, itemId];
    const nextLocked = lockedIds.filter((id) => id !== itemId);
    setExcludedIds(nextExcluded);
    setLockedIds(nextLocked);
    onNotify(`Excluded "${itemName}" for this session.`);
    void handleControlledGenerate({ locked: nextLocked, excluded: nextExcluded });
  };

  const handleClearExclusions = () => {
    setExcludedIds([]);
    void handleControlledGenerate({ excluded: [] });
  };

  const handleClearLocks = () => {
    setLockedIds([]);
    void handleControlledGenerate({ locked: [] });
  };

  const handleResetViewedHistory = async () => {
    const op = genOpRef.current;
    try {
      await api.clearShownHistory(occasion);
    } catch {
      // Non-fatal if mocked endpoint is absent
    }
    if (op !== genOpRef.current) return;
    setSeenIds([]);
    void handleControlledGenerate({ shown: [], previousId: null, pushHistory: false });
  };

  const handleUndo = () => {
    if (historyStack.length === 0) return;
    invalidateReplacements();
    const prevOutfit = historyStack[historyStack.length - 1];
    setHistoryStack((prev) => prev.slice(0, -1));
    setActiveOutfit(prevOutfit);
    setControlledMeta(null);
    onNotify("Restored previous outfit.");
  };

  const handleOpenReplace = async (itemId: string) => {
    if (!currentOutfit) return;
    if (replacingItemId === itemId) {
      invalidateReplacements();
      return;
    }
    if (lockedIds.includes(itemId)) {
      setError("Unlock this garment first before choosing a replacement.");
      return;
    }

    const reqSeq = ++replaceOpRef.current;
    const expectedKey = computeReplaceStateKey(
      occasion,
      selectedWeather,
      currentOutfit,
      itemId,
      lockedIds,
      excludedIds
    );
    liveStateKeyRef.current = expectedKey;

    setReplacingItemId(itemId);
    setReplaceResult(null);
    setReplaceStateKey(null);
    setReplaceLoading(true);
    setError(null);

    try {
      const res = await api.replaceOutfitPiece({
        occasion,
        weather: selectedWeather || null,
        current_outfit_item_ids: currentOutfit.pieces.map((p) => p.id),
        replace_item_id: itemId,
        locked_item_ids: lockedIds,
        excluded_item_ids: excludedIds,
        limit: 3,
      });
      // Strict stale-response guard: ignore if another replace target, outfit, occasion, or constraint changed!
      if (reqSeq !== replaceOpRef.current || expectedKey !== liveStateKeyRef.current) return;
      setReplaceResult(res);
      setReplaceStateKey(expectedKey);
    } catch (err) {
      if (reqSeq !== replaceOpRef.current || expectedKey !== liveStateKeyRef.current) return;
      setError(err instanceof Error ? err.message : "Could not find replacement pieces.");
    } finally {
      if (reqSeq === replaceOpRef.current) setReplaceLoading(false);
    }
  };

  const handleApplyReplacement = (
    nextOutfit: RankedOutfitResponse,
    replacementName: string,
    forStateKey: string | null
  ) => {
    // Revalidate that the replacement was generated for the EXACT current outfit/target/constraint state!
    if (!forStateKey || forStateKey !== liveStateKeyRef.current) {
      setError("Outfit or constraints changed before this replacement was applied. Please pick again.");
      invalidateReplacements();
      return;
    }
    if (replacingItemId && lockedIds.includes(replacingItemId)) {
      setError("Cannot replace a locked garment. Unlock it first.");
      invalidateReplacements();
      return;
    }
    if (currentOutfit) {
      setHistoryStack((prev) => [...prev.slice(-14), currentOutfit]);
    }
    setActiveOutfit(nextOutfit);
    invalidateReplacements();
    onNotify(`Swapped in "${replacementName}". Use Previous to undo.`);
  };

  const handleWearToday = async () => {
    const op = genOpRef.current;
    if (!currentOutfit || loggingWear) return;
    setLoggingWear(true);
    setError(null);
    try {
      const rec = await api.logWornOutfit({
        outfit_id: currentOutfit.outfit_id,
        occasion,
        weather_condition: selectedWeather || null,
      });
      if (op !== genOpRef.current) return;
      setWornOutfitIdsToday((prev) =>
        prev.includes(currentOutfit.outfit_id) ? prev : [...prev, currentOutfit.outfit_id]
      );
      setTodayMeta((prev) => (prev ? { ...prev, already_worn_today: true } : prev));
      onWearLogged();
      if (rec.duplicate_prevented) {
        onNotify("This outfit was already logged as worn today (duplicate prevented).");
      } else {
        onNotify("Logged as today's outfit — tomorrow's generator will avoid repeating it.");
      }
    } catch (err) {
      if (op !== genOpRef.current) return;
      setError(err instanceof Error ? err.message : "Could not log today's outfit.");
    } finally {
      if (op === genOpRef.current) setLoggingWear(false);
    }
  };

  const handleDeleteLog = async (logId: string) => {
    const op = genOpRef.current;
    try {
      await api.deleteWearLog(logId);
      if (op !== genOpRef.current) return;
      onWearLogged();
      onNotify("Removed wear log entry.");
    } catch (err) {
      if (op !== genOpRef.current) return;
      setError(err instanceof Error ? err.message : "Could not remove wear log entry.");
    }
  };

  const handleToggleReliableGaps = async () => {
    const nextOpen = !gapOpen;
    setGapOpen(nextOpen);
    if (!nextOpen || (gapV2 && catalogMatches)) return;
    const seq = ++gapOpRef.current;
    setGapLoading(true);
    setGapError(null);
    try {
      const [gRes, cRes] = await Promise.all([
        api.getReliableGapsV2(occasion),
        api.getCatalogMatches(occasion, 3),
      ]);
      if (seq !== gapOpRef.current) return;
      setGapV2(gRes);
      setCatalogMatches(cRes);
    } catch (err) {
      if (seq !== gapOpRef.current) return;
      setGapError(err instanceof Error ? err.message : "Could not load wardrobe additions.");
    } finally {
      if (seq === gapOpRef.current) setGapLoading(false);
    }
  };

  const isWornToday = Boolean(
    currentOutfit &&
      (todayMeta?.already_worn_today ||
        wornOutfitIdsToday.includes(currentOutfit.outfit_id) ||
        wearSummary?.worn_today_outfit_id === currentOutfit.outfit_id)
  );

  return (
    <div className="today-card" role="region" aria-label="Generate today's outfit">
      <div className="today-card-top">
        <div>
          <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
            <span className="badge badge-wardiq">
              <Sparkles size={12} /> Outfit Studio
            </span>
            <span className="badge badge-demo">{occasionLabel}</span>
            {selectedWeather && (
              <span className="badge badge-wardiq">
                {weatherIcon(selectedWeather)}
                {weatherOptions.find((w) => w.id === selectedWeather)?.label ?? selectedWeather} weather
              </span>
            )}
            {wearSummary && wearSummary.total_logs > 0 && (
              <span className="badge badge-waiting tabular">
                {wearSummary.total_logs} logged · {wearSummary.never_worn_count} unworn items
              </span>
            )}
          </div>
          <h2 className="today-card-title">Today&apos;s Outfit &amp; Builder</h2>
          <p className="today-card-sub">
            Generate a fresh look for <strong>{occasionLabel}</strong>, lock favorites, replace single pieces, or exclude items for this session.
          </p>
        </div>

        <div className="today-card-controls">
          <div className="weather-pill-row" role="group" aria-label="Weather filter">
            <button
              type="button"
              className={`weather-pill ${selectedWeather === "" ? "active" : ""}`}
              aria-pressed={selectedWeather === ""}
              onClick={() => setSelectedWeather("")}
            >
              Any weather
            </button>
            {weatherOptions.map((w) => (
              <button
                key={w.id}
                type="button"
                className={`weather-pill ${selectedWeather === w.id ? "active" : ""}`}
                aria-pressed={selectedWeather === w.id}
                onClick={() => setSelectedWeather(w.id)}
                title={w.description}
              >
                {weatherIcon(w.id)}
                {w.label}
              </button>
            ))}
          </div>

          <div style={{ display: "flex", gap: 8, flexWrap: "wrap" }}>
            <button
              type="button"
              className="btn btn-primary"
              disabled={generating}
              onClick={() =>
                hasConstraints ? void handleControlledGenerate() : void handleGenerateDaily(false)
              }
            >
              <Sparkles size={15} />
              {generating ? "Picking look…" : "Generate Today's Outfit"}
            </button>
            {initialOutfit && (
              <button
                type="button"
                className={`btn btn-sm ${builderOpen ? "btn-primary" : ""}`}
                aria-expanded={builderOpen}
                onClick={() => {
                  const next = !builderOpen;
                  setBuilderOpen(next);
                  if (next && !activeOutfit && initialOutfit) {
                    setActiveOutfit(initialOutfit);
                    setSeenIds((prev) =>
                      prev.includes(initialOutfit.outfit_id)
                        ? prev
                        : [...prev, initialOutfit.outfit_id]
                    );
                  }
                }}
              >
                <Lock size={13} />
                {builderOpen ? "Hide Piece Controls" : "Lock & Customize Outfit"}
              </button>
            )}
            <button
              type="button"
              className={`btn btn-sm ${gapOpen ? "btn-primary" : ""}`}
              aria-expanded={gapOpen}
              onClick={handleToggleReliableGaps}
            >
              <ShoppingBag size={13} />
              {gapOpen ? "Hide Additions" : "Explore Additions"}
            </button>
            {wearSummary && wearSummary.total_logs > 0 && (
              <button
                type="button"
                className="btn btn-sm"
                onClick={() => setShowHistory((v) => !v)}
              >
                <History size={14} />
                {showHistory ? "Hide Wear Log" : `Wear Log (${wearSummary.total_logs})`}
              </button>
            )}
          </div>
        </div>
      </div>

      {error && (
        <div className="alert-error" role="alert" style={{ marginTop: 12 }}>
          {error}
        </div>
      )}

      {controlledMeta?.blocking_constraint && (
        <div className="alert-warning" role="alert" style={{ marginTop: 12 }}>
          <div style={{ display: "flex", alignItems: "flex-start", gap: 8 }}>
            <AlertTriangle size={15} style={{ flexShrink: 0, marginTop: 2 }} />
            <div>
              <strong>Constraint conflict:</strong> {controlledMeta.blocking_constraint}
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
            </div>
          </div>
        </div>
      )}

      {controlledMeta?.pool_exhausted && controlledMeta.exhaustion_message && (
        <div className="alert-info" role="status" style={{ marginTop: 12 }}>
          <div>{controlledMeta.exhaustion_message}</div>
          <div style={{ display: "flex", gap: 8, flexWrap: "wrap", marginTop: 8 }}>
            <button type="button" className="btn btn-sm" onClick={handleResetViewedHistory}>
              <RotateCcw size={13} /> Reset viewed history
            </button>
            {lockedIds.length > 0 && (
              <button type="button" className="btn btn-sm" onClick={handleClearLocks}>
                <Unlock size={13} /> Clear locks ({lockedIds.length})
              </button>
            )}
          </div>
        </div>
      )}

      {todayMeta && !todayMeta.outfit && !currentOutfit && (
        <div className="alert-info" style={{ marginTop: 12 }}>
          {todayMeta.reason}
        </div>
      )}

      {currentOutfit && (
        <div className="today-result-box">
          <div className="today-result-meta">
            <div>
              <strong style={{ fontSize: 14, color: "var(--green-900)" }}>
                {controlledMeta?.why_this_outfit ||
                  todayMeta?.reason ||
                  `Selected outfit for ${occasionLabel}`}
              </strong>
              {(controlledMeta?.weather_note || todayMeta?.weather_note) && (
                <div style={{ fontSize: 12.5, color: "var(--ink-muted)", marginTop: 3 }}>
                  {controlledMeta?.weather_note || todayMeta?.weather_note}
                </div>
              )}
            </div>
            <details style={{ fontSize: 12, color: "var(--ink-muted)" }}>
              <summary style={{ cursor: "pointer", fontWeight: 600 }}>Score details</summary>
              <div style={{ display: "flex", alignItems: "center", gap: 6, flexWrap: "wrap", marginTop: 6 }}>
                <span className="badge badge-wardiq tabular">
                  Compat {Math.round(currentOutfit.scores.compatibility * 100)}%
                </span>
                <span className="badge badge-demo tabular">
                  Context{" "}
                  {currentOutfit.scores.context != null
                    ? `${Math.round(currentOutfit.scores.context * 100)}%`
                    : "— No evidence"}
                </span>
                <span className="badge badge-waiting tabular">
                  Pref{" "}
                  {currentOutfit.scores.preference != null
                    ? `${Math.round(currentOutfit.scores.preference * 100)}%`
                    : "— No evidence"}
                </span>
              </div>
            </details>
          </div>

          <div className="today-pieces-grid">
            {currentOutfit.pieces.map((piece) => {
              const isLocked = lockedIds.includes(piece.id);
              const isReplacing = replacingItemId === piece.id;
              return (
                <div
                  key={piece.id}
                  className="today-piece-tile"
                  style={isLocked ? { outline: "2px solid var(--green-700)", borderRadius: 10 } : undefined}
                >
                  {piece.photo_url && (
                    <img src={piece.photo_url} alt={piece.name} className="today-piece-img" />
                  )}
                  <div className="today-piece-meta">
                    <span className="today-piece-cat">
                      {categoryLabels[piece.category] ?? piece.category}
                    </span>
                    <span className="today-piece-name">{piece.name}</span>
                    <div style={{ display: "flex", gap: 4, flexWrap: "wrap", marginTop: 6 }}>
                      <button
                        type="button"
                        className={`btn btn-sm ${isLocked ? "btn-primary" : ""}`}
                        aria-pressed={isLocked}
                        onClick={() => handleToggleLock(piece.id)}
                        style={{ fontSize: 11, padding: "2px 7px" }}
                      >
                        {isLocked ? <Lock size={11} /> : <Unlock size={11} />}
                        {isLocked ? "Locked" : "Lock"}
                      </button>
                      <button
                        type="button"
                        className={`btn btn-sm ${isReplacing ? "btn-primary" : ""}`}
                        disabled={isLocked}
                        title={
                          isLocked
                            ? "Unlock this piece first to replace it"
                            : `Replace ${piece.name} keeping all other pieces fixed`
                        }
                        onClick={() => void handleOpenReplace(piece.id)}
                        style={{ fontSize: 11, padding: "2px 7px" }}
                      >
                        Replace
                      </button>
                      <button
                        type="button"
                        className="btn btn-ghost btn-sm"
                        onClick={() => handleExcludePiece(piece.id, piece.name)}
                        title="Exclude from this recommendation session (does not delete)"
                        style={{ fontSize: 11, padding: "2px 6px" }}
                      >
                        <Ban size={11} />
                        Exclude
                      </button>
                    </div>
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
              {replaceResult?.weather_note && (
                <div style={{ fontSize: 12, color: "var(--ink-muted)", marginBottom: 8 }}>
                  {replaceResult.weather_note}
                </div>
              )}
              {replaceLoading ? (
                <div style={{ fontSize: 12.5, color: "var(--ink-muted)" }}>
                  Ranking valid replacements…
                </div>
              ) : replaceResult?.blocking_constraint ? (
                <div className="alert-warning" role="alert" style={{ margin: 0 }}>
                  {replaceResult.blocking_constraint}
                </div>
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
                        onClick={() =>
                          handleApplyReplacement(alt.outfit, alt.replacement_item_name, replaceStateKey)
                        }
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

          <div className="today-result-actions">
            <button
              type="button"
              className="btn btn-primary btn-sm"
              disabled={loggingWear || isWornToday}
              onClick={handleWearToday}
            >
              {isWornToday ? <Check size={14} /> : <CalendarCheck2 size={14} />}
              {isWornToday ? "Worn today" : loggingWear ? "Logging…" : "Wear this today"}
            </button>
            <button
              type="button"
              className="btn btn-sm"
              disabled={generating}
              onClick={() =>
                hasConstraints || builderOpen
                  ? void handleControlledGenerate()
                  : void handleGenerateDaily(true)
              }
            >
              {hasConstraints || builderOpen ? <RefreshCw size={14} /> : <Shuffle size={14} />}
              {hasConstraints || builderOpen ? "Generate another" : "Shuffle another"}
            </button>
            <button
              type="button"
              className="btn btn-sm"
              disabled={historyStack.length === 0 || generating}
              onClick={handleUndo}
            >
              <Undo2 size={14} />
              Previous ({historyStack.length})
            </button>
            <button
              type="button"
              className="btn btn-sm"
              disabled={savingOutfitId === currentOutfit.outfit_id}
              onClick={() => onToggleSaveOutfit(currentOutfit)}
            >
              {currentOutfit.is_saved ? <BookmarkCheck size={14} /> : <Bookmark size={14} />}
              {currentOutfit.is_saved ? "Saved" : "Save outfit"}
            </button>
            {lockedIds.length > 0 && (
              <button type="button" className="btn btn-sm" onClick={handleClearLocks}>
                <Unlock size={13} /> Clear locks ({lockedIds.length})
              </button>
            )}
            {excludedIds.length > 0 && (
              <button type="button" className="btn btn-sm" onClick={handleClearExclusions}>
                <RotateCcw size={13} /> Clear exclusions ({excludedIds.length})
              </button>
            )}
          </div>
        </div>
      )}

      {gapOpen && (
        <div
          style={{
            marginTop: 14,
            paddingTop: 14,
            borderTop: "1px solid var(--border-subtle)",
          }}
        >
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
                    data-testid="egyptian-brand-catalog-panel"
                    style={{
                      padding: 12,
                      borderRadius: 10,
                      background: "var(--surface-2, #f7f5f0)",
                      border: "1px solid var(--border-subtle)",
                    }}
                  >
                    <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap", marginBottom: 4 }}>
                      <span style={{ fontWeight: 600, fontSize: 13 }}>
                        Independent Egyptian Local-Brand Links (Text-Only)
                      </span>
                      <span className="badge badge-demo">
                        Text-only · No external photos
                      </span>
                    </div>
                    <p style={{ margin: "0 0 8px", fontSize: 12.5, color: "var(--ink-muted)" }}>
                      {catalogMatches.message}
                    </p>
                    {catalogMatches.matches.length > 0 && (
                      <div style={{ display: "grid", gap: 8 }}>
                        {catalogMatches.matches.map((m) => (
                          <article
                            key={m.product_id}
                            data-testid="catalog-link-card"
                            style={{
                              padding: 12,
                              borderRadius: 8,
                              background: "var(--surface-1)",
                              border: "1px solid var(--border-subtle)",
                              display: "grid",
                              gap: 6,
                            }}
                          >
                            <div
                              style={{
                                display: "flex",
                                justifyContent: "space-between",
                                alignItems: "flex-start",
                                gap: 10,
                                flexWrap: "wrap",
                              }}
                            >
                              <div style={{ minWidth: 0 }}>
                                <div style={{ fontWeight: 600, fontSize: 13.5 }}>
                                  {m.brand_name} — {m.title}
                                </div>
                                <div style={{ display: "flex", gap: 6, flexWrap: "wrap", marginTop: 4 }}>
                                  <span className="badge badge-wardiq">
                                    {m.mapped_subcategory
                                      ? `${m.mapped_category} · ${m.mapped_subcategory.replace("_", " ")}`
                                      : m.mapped_category}
                                  </span>
                                  <span className="badge badge-demo">{m.color_name}</span>
                                  {typeof m.category_structural_gain === "number" &&
                                    m.category_structural_gain > 0 && (
                                      <span className="badge badge-demo">
                                        Category gap: +{m.category_structural_gain.toLocaleString()} structural combos
                                      </span>
                                    )}
                                  {m.matched_variant.price_amount != null &&
                                    m.matched_variant.currency && (
                                      <span className="badge badge-demo tabular">
                                        {m.matched_variant.price_amount.toLocaleString()}{" "}
                                        {m.matched_variant.currency}
                                        {m.matched_variant.price_excludes_delivery
                                          ? " · excl. delivery"
                                          : ""}
                                      </span>
                                    )}
                                </div>
                              </div>
                              <a
                                href={m.source_url}
                                target="_blank"
                                rel="noopener noreferrer"
                                className="btn btn-sm"
                              >
                                View on brand website
                                <ExternalLink size={12} />
                              </a>
                            </div>
                            <div style={{ fontSize: 12.5, color: "var(--ink-secondary)" }}>
                              {m.why_this_addition}
                            </div>
                            <div style={{ fontSize: 11.5, color: "var(--ink-muted)" }}>
                              {m.website_confirmation_notice ||
                                "Price, sizes and availability are confirmed on the brand's website."}{" "}
                              · Checked on {m.checked_on || String(m.verified_at).slice(0, 10)} (
                              {m.brand_domain})
                            </div>
                            {m.evaluation_note && (
                              <div style={{ fontSize: 11.5, color: "var(--ink-muted)" }}>
                                {m.evaluation_note}
                              </div>
                            )}
                          </article>
                        ))}
                      </div>
                    )}
                    <p style={{ margin: "8px 0 0", fontSize: 11.5, color: "var(--ink-muted)" }}>
                      Full partner feeds and product photos remain <code>pending_review</code> (
                      {catalogMatches.catalog_stats.pending_review_brands} candidate brands). Links
                      are matched by verified category and colour attributes only, without visual
                      compatibility scoring.
                    </p>
                  </div>
                )}
              </div>
            )
          )}
        </div>
      )}

      {showHistory && wearSummary && wearSummary.logs.length > 0 && (
        <div className="wear-history-panel">
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", marginBottom: 8 }}>
            <strong style={{ fontSize: 13 }}>Recent Wear History ({wearSummary.total_logs} total)</strong>
            {wearSummary.most_worn.length > 0 && (
              <span style={{ fontSize: 12, color: "var(--ink-muted)" }}>
                Most worn: {wearSummary.most_worn[0].name} ({wearSummary.most_worn[0].wear_count}×)
              </span>
            )}
          </div>
          <div className="wear-history-list">
            {wearSummary.logs.slice(0, 6).map((lg) => (
              <div key={lg.id} className="wear-history-row">
                <div>
                  <strong>{lg.worn_date}</strong> · {lg.occasion.replace("_", " ")}
                  {lg.weather_condition ? ` · ${lg.weather_condition}` : ""}
                  <div style={{ fontSize: 12, color: "var(--ink-muted)" }}>
                    {lg.pieces.map((p) => p.name).join(" + ")}
                  </div>
                </div>
                <button
                  type="button"
                  className="btn btn-ghost btn-sm"
                  onClick={() => handleDeleteLog(lg.id)}
                  aria-label={`Delete wear log from ${lg.worn_date}`}
                >
                  <Trash2 size={13} />
                </button>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
