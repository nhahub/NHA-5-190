import { useEffect, useRef, useState } from "react";
import {
  Bookmark,
  BookmarkCheck,
  CalendarCheck2,
  Check,
  CloudRain,
  History,
  Shuffle,
  Sparkles,
  Sun,
  Thermometer,
  Trash2,
  Wind,
} from "lucide-react";
import { api } from "../api";
import type {
  CategoryMeta,
  RankedOutfitResponse,
  TodayOutfitResponse,
  WearLogSummaryResponse,
  WeatherConditionMeta,
} from "../types";

interface TodayOutfitCardProps {
  occasion: string;
  occasionLabel: string;
  weatherConditions: WeatherConditionMeta[];
  categories: CategoryMeta[];
  wearSummary: WearLogSummaryResponse | null;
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

export function TodayOutfitCard({
  occasion,
  occasionLabel,
  weatherConditions,
  categories,
  wearSummary,
  savingOutfitId,
  onToggleSaveOutfit,
  onWearLogged,
  onNotify,
}: TodayOutfitCardProps) {
  const weatherOptions = weatherConditions.length > 0 ? weatherConditions : DEFAULT_WEATHER;
  const categoryLabels = Object.fromEntries(categories.map((c) => [c.id, c.label]));

  const [selectedWeather, setSelectedWeather] = useState<string>("");
  const [todayResult, setTodayResult] = useState<TodayOutfitResponse | null>(null);
  const [seenIds, setSeenIds] = useState<string[]>([]);
  const [generating, setGenerating] = useState(false);
  const [loggingWear, setLoggingWear] = useState(false);
  const [showHistory, setShowHistory] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const operationRef = useRef(0);
  useEffect(() => {
    operationRef.current += 1;
    setTodayResult(null);
    setSeenIds([]);
    setError(null);
    setGenerating(false);
    setLoggingWear(false);
    return () => { operationRef.current += 1; };
  }, [occasion, selectedWeather]);

  const handleGenerate = async (shuffle: boolean) => {
    const op = ++operationRef.current;
    setGenerating(true);
    setError(null);
    const exclude = shuffle && todayResult?.outfit ? [...seenIds, todayResult.outfit.outfit_id] : [];
    try {
      const res = await api.generateTodayOutfit({
        occasion,
        weather: selectedWeather || null,
        exclude_outfit_ids: exclude,
        avoid_recent_days: 3,
      });
      if (op !== operationRef.current) return;
      setTodayResult(res);
      if (res.outfit) {
        setSeenIds(res.pool_exhausted ? [res.outfit.outfit_id] : [...exclude, res.outfit.outfit_id]);
      }
    } catch (err) {
      if (op !== operationRef.current) return;
      setError(err instanceof Error ? err.message : "Could not generate today's outfit.");
    } finally {
      if (op === operationRef.current) setGenerating(false);
    }
  };

  const handleWearToday = async () => {
    const op = operationRef.current;
    if (!todayResult?.outfit || loggingWear) return;
    setLoggingWear(true);
    setError(null);
    try {
      await api.logWornOutfit({
        outfit_id: todayResult.outfit.outfit_id,
        occasion: todayResult.occasion,
        weather_condition: selectedWeather || null,
      });
      if (op !== operationRef.current) return;
      setTodayResult((prev) => (prev ? { ...prev, already_worn_today: true } : prev));
      onWearLogged();
      onNotify("Logged as today's outfit — tomorrow's generator will avoid repeating it.");
    } catch (err) {
      if (op !== operationRef.current) return;
      setError(err instanceof Error ? err.message : "Could not log today's outfit.");
    } finally {
      if (op === operationRef.current) setLoggingWear(false);
    }
  };

  const handleDeleteLog = async (logId: string) => {
    const op = operationRef.current;
    try {
      await api.deleteWearLog(logId);
      if (op !== operationRef.current) return;
      onWearLogged();
      onNotify("Removed wear log entry.");
    } catch (err) {
      if (op !== operationRef.current) return;
      setError(err instanceof Error ? err.message : "Could not remove wear log entry.");
    }
  };

  const picked = todayResult?.outfit ?? null;
  const isWornToday = Boolean(
    picked && (todayResult?.already_worn_today || wearSummary?.worn_today_outfit_id === picked.outfit_id)
  );

  return (
    <div className="today-card" role="region" aria-label="Generate today's outfit">
      <div className="today-card-top">
        <div>
          <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
            <span className="badge badge-wardiq">
              <Sparkles size={12} /> Daily Styling
            </span>
            <span className="badge badge-demo">{occasionLabel}</span>
            {wearSummary && wearSummary.total_logs > 0 && (
              <span className="badge badge-waiting tabular">
                {wearSummary.total_logs} logged · {wearSummary.never_worn_count} unworn items
              </span>
            )}
          </div>
          <h2 className="today-card-title">Today&apos;s Outfit Generator</h2>
          <p className="today-card-sub">
            Pick one fresh look for <strong>{occasionLabel}</strong> without repeating recently worn outfits.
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
              onClick={() => handleGenerate(false)}
            >
              <Sparkles size={15} />
              {generating ? "Picking look…" : "Generate Today's Outfit"}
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

      {todayResult && !picked && (
        <div className="alert-info" style={{ marginTop: 12 }}>
          {todayResult.reason}
        </div>
      )}

      {todayResult && picked && (
        <div className="today-result-box">
          <div className="today-result-meta">
            <div>
              <strong style={{ fontSize: 14, color: "var(--green-900)" }}>{todayResult.reason}</strong>
              {todayResult.weather_note && (
                <div style={{ fontSize: 12.5, color: "var(--ink-muted)", marginTop: 3 }}>
                  {todayResult.weather_note}
                </div>
              )}
            </div>
            <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
              <span className="badge badge-wardiq tabular">
                Compat {Math.round(picked.scores.compatibility * 100)}%
              </span>
              <span className="badge badge-demo tabular">
                Context {picked.scores.context != null ? `${Math.round(picked.scores.context * 100)}%` : "— No evidence"}
              </span>
              <span className="badge badge-waiting tabular">
                Pref {picked.scores.preference != null ? `${Math.round(picked.scores.preference * 100)}%` : "— No evidence"}
              </span>
            </div>
          </div>

          <div className="today-pieces-grid">
            {picked.pieces.map((piece) => (
              <div key={piece.id} className="today-piece-tile">
                {piece.photo_url && (
                  <img src={piece.photo_url} alt={piece.name} className="today-piece-img" />
                )}
                <div className="today-piece-meta">
                  <span className="piece-cat-label">
                    {categoryLabels[piece.category] ?? piece.category} · {piece.dominant_color_name}
                  </span>
                  <span className="piece-name-label">{piece.name}</span>
                </div>
              </div>
            ))}
          </div>

          <div className="today-result-actions">
            <button
              type="button"
              className={`btn ${isWornToday ? "" : "btn-primary"}`}
              disabled={loggingWear || isWornToday}
              onClick={handleWearToday}
            >
              {isWornToday ? <Check size={15} /> : <CalendarCheck2 size={15} />}
              {isWornToday ? "Worn today ✓" : loggingWear ? "Logging…" : "Wear this today"}
            </button>
            <button
              type="button"
              className="btn"
              disabled={generating || todayResult.total_candidates <= 1}
              onClick={() => handleGenerate(true)}
            >
              <Shuffle size={15} />
              Shuffle another
            </button>
            <button
              type="button"
              className="btn"
              disabled={savingOutfitId === picked.outfit_id}
              onClick={() => onToggleSaveOutfit(picked)}
            >
              {picked.is_saved ? <BookmarkCheck size={15} /> : <Bookmark size={15} />}
              {picked.is_saved ? "Saved" : "Save look"}
            </button>
          </div>
        </div>
      )}

      {showHistory && wearSummary && (
        <div className="wear-history-panel">
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap", gap: 8, marginBottom: 10 }}>
            <strong style={{ fontSize: 13.5, color: "var(--green-900)" }}>
              Recent Wear Log &amp; Closet Utilization
            </strong>
            <span style={{ fontSize: 12, color: "var(--ink-muted)" }}>
              {wearSummary.total_wardrobe_items - wearSummary.never_worn_count} of {wearSummary.total_wardrobe_items} items worn ·{" "}
              {wearSummary.never_worn_count} never worn
            </span>
          </div>

          {wearSummary.most_worn.length > 0 && (
            <div style={{ display: "flex", gap: 8, flexWrap: "wrap", marginBottom: 12 }}>
              <span style={{ fontSize: 12, fontWeight: 700, color: "var(--ink-secondary)" }}>Most worn:</span>
              {wearSummary.most_worn.map((st) => (
                <span key={st.item_id} className="badge badge-wardiq">
                  {st.name} ({st.wear_count}×)
                </span>
              ))}
            </div>
          )}

          <div className="wear-log-list">
            {wearSummary.logs.slice(0, 6).map((lg) => (
              <div key={lg.id} className="wear-log-row">
                <div>
                  <strong style={{ fontSize: 12.5 }}>{lg.worn_date}</strong>{" "}
                  <span className="badge badge-demo" style={{ marginLeft: 4 }}>
                    {lg.occasion.replace(/_/g, " ")}
                  </span>
                  {lg.weather_condition && (
                    <span className="badge badge-waiting" style={{ marginLeft: 4 }}>
                      {lg.weather_condition}
                    </span>
                  )}
                  <div style={{ fontSize: 12, color: "var(--ink-muted)", marginTop: 3 }}>
                    {lg.pieces.map((p) => p.name).join(" + ")}
                  </div>
                </div>
                <button
                  type="button"
                  className="btn btn-ghost btn-sm"
                  aria-label={`Remove wear log ${lg.worn_date}`}
                  onClick={() => handleDeleteLog(lg.id)}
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
