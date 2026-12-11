import { useEffect, useMemo, useRef, useState } from "react";
import { AlertTriangle, CheckSquare, Luggage, RefreshCw, Sparkles, Square } from "lucide-react";
import { api } from "../api";
import type {
  CategoryMeta,
  GarmentItem,
  OccasionMeta,
  TripPlanResponse,
  WeatherConditionMeta,
} from "../types";

interface TripPlannerViewProps {
  ownerName: string;
  items?: GarmentItem[];
  occasions: OccasionMeta[];
  categories: CategoryMeta[];
  weatherConditions: WeatherConditionMeta[];
  defaultOccasion: string;
}

const DEFAULT_WEATHER: WeatherConditionMeta[] = [
  { id: "warm", label: "Warm", description: "Hot or sunny weather" },
  { id: "mild", label: "Mild", description: "Comfortable spring/autumn" },
  { id: "cool", label: "Cool", description: "Crisp or cold weather" },
  { id: "rainy", label: "Rainy", description: "Wet weather" },
];

export function TripPlannerView({
  ownerName,
  items = [],
  occasions,
  categories,
  weatherConditions,
  defaultOccasion,
}: TripPlannerViewProps) {
  const weatherOptions = weatherConditions.length > 0 ? weatherConditions : DEFAULT_WEATHER;
  const categoryLabels = Object.fromEntries(categories.map((c) => [c.id, c.label]));

  const [days, setDays] = useState(3);
  const [selectedOccasions, setSelectedOccasions] = useState<string[]>([
    defaultOccasion || "smart_casual",
    "casual",
  ]);
  const [weather, setWeather] = useState<string>("");
  const [packingMode, setPackingMode] = useState<"balanced" | "light">("balanced");
  const [laundryAvailable, setLaundryAvailable] = useState(false);
  const [laundryAfterDay, setLaundryAfterDay] = useState<number>(2);
  const [allowTopReuse, setAllowTopReuse] = useState(false);
  const [mustPackIds, setMustPackIds] = useState<string[]>([]);
  const [excludedIds, setExcludedIds] = useState<string[]>([]);
  const [constraintsOpen, setConstraintsOpen] = useState(false);
  const [planSeed, setPlanSeed] = useState(0);

  const [plan, setPlan] = useState<TripPlanResponse | null>(null);
  const [packedChecks, setPackedChecks] = useState<Record<string, boolean>>({});
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const availableItems = useMemo(
    () => items.filter((it) => (it.availability || "available") === "available"),
    [items]
  );

  const effectiveLaundryDay = days >= 2 ? Math.max(1, Math.min(days - 1, laundryAfterDay)) : 1;

  const operationRef = useRef(0);
  useEffect(() => {
    operationRef.current += 1;
    setPlan(null);
    setPackedChecks({});
    setError(null);
    setLoading(false);
    setPlanSeed(0);
    return () => {
      operationRef.current += 1;
    };
  }, [
    days,
    selectedOccasions,
    weather,
    packingMode,
    laundryAvailable,
    effectiveLaundryDay,
    allowTopReuse,
    mustPackIds,
    excludedIds,
  ]);

  const toggleOccasion = (occId: string) => {
    setSelectedOccasions((prev) => {
      if (prev.includes(occId)) {
        return prev.length > 1 ? prev.filter((o) => o !== occId) : prev;
      }
      return [...prev, occId];
    });
  };

  const handleToggleMustPack = (itemId: string) => {
    setExcludedIds((prev) => prev.filter((id) => id !== itemId));
    setMustPackIds((prev) =>
      prev.includes(itemId) ? prev.filter((id) => id !== itemId) : [...prev, itemId]
    );
  };

  const handleToggleExcluded = (itemId: string) => {
    setMustPackIds((prev) => prev.filter((id) => id !== itemId));
    setExcludedIds((prev) =>
      prev.includes(itemId) ? prev.filter((id) => id !== itemId) : [...prev, itemId]
    );
  };

  const runPlan = async (overrides?: {
    packingMode?: "balanced" | "light";
    laundryAvailable?: boolean;
    laundryAfterDay?: number;
    allowTopReuse?: boolean;
    mustPackIds?: string[];
    excludedIds?: string[];
    nextSeed?: number;
    avoidSignature?: string | null;
  }) => {
    const op = ++operationRef.current;
    const useMode = overrides?.packingMode ?? packingMode;
    const useLaundry = overrides?.laundryAvailable ?? laundryAvailable;
    const useLaundryDay =
      useLaundry && days >= 2
        ? Math.max(1, Math.min(days - 1, overrides?.laundryAfterDay ?? effectiveLaundryDay))
        : null;
    const useAllowTop = overrides?.allowTopReuse ?? allowTopReuse;
    const useMustPack = overrides?.mustPackIds ?? mustPackIds;
    const useExcluded = overrides?.excludedIds ?? excludedIds;
    const useSeed = overrides?.nextSeed ?? 0;

    setLoading(true);
    setError(null);
    try {
      const res = await api.planTripCapsule({
        days,
        occasions: selectedOccasions,
        weather: weather || null,
        packing_mode: useMode,
        laundry_available: useLaundry,
        laundry_after_day: useLaundryDay,
        allow_top_reuse: useAllowTop,
        must_pack_item_ids: useMustPack,
        excluded_item_ids: useExcluded,
        plan_seed: useSeed,
        avoid_plan_signature: overrides?.avoidSignature ?? null,
      });
      if (op !== operationRef.current) return;
      setPlan(res);
      setPlanSeed(res.plan_seed ?? useSeed);
      setPackedChecks({});
    } catch (err) {
      if (op !== operationRef.current) return;
      setError(err instanceof Error ? err.message : "Could not generate trip packing capsule.");
    } finally {
      if (op === operationRef.current) setLoading(false);
    }
  };

  const handleApplyRelaxation = (action: string) => {
    if (action === "enable_laundry") {
      const midDay = Math.max(1, Math.floor(days / 2));
      setLaundryAvailable(true);
      setLaundryAfterDay(midDay);
      void runPlan({ laundryAvailable: true, laundryAfterDay: midDay });
    } else if (action === "allow_top_reuse") {
      setAllowTopReuse(true);
      void runPlan({ allowTopReuse: true });
    } else if (action === "switch_light") {
      setPackingMode("light");
      void runPlan({ packingMode: "light" });
    } else if (action === "clear_exclusions") {
      setExcludedIds([]);
      void runPlan({ excludedIds: [] });
    } else if (action === "clear_must_pack") {
      setMustPackIds([]);
      void runPlan({ mustPackIds: [] });
    }
  };

  const usageByItemId = useMemo(() => {
    const map: Record<string, { wear_count: number; days_worn: number[]; reused_after_laundry: boolean }> = {};
    for (const u of plan?.garment_usage ?? []) {
      map[u.item_id] = u;
    }
    return map;
  }, [plan]);

  const packedCount = Object.values(packedChecks).filter(Boolean).length;

  return (
    <section aria-label="Trip packing capsule planner">
      <div className="section-header">
        <div>
          <h1 className="editorial-title">Trip &amp; Capsule Planner for {ownerName}</h1>
          <p className="section-subtitle">
            Plan realistic day-by-day outfits and a deduplicated packing list from your available wardrobe using Studio reuse rules and untouched WARDIQ M3/M4 scores.
          </p>
        </div>
      </div>

      <div className="card" style={{ marginBottom: 20 }}>
        <div className="trip-controls-grid">
          <div className="field-group">
            <label className="field-label" htmlFor="trip-days-select">
              Trip length ({days} {days === 1 ? "day" : "days"})
            </label>
            <div style={{ display: "flex", gap: 6, flexWrap: "wrap", alignItems: "center" }}>
              {[2, 3, 5, 7, 10].map((d) => (
                <button
                  key={d}
                  type="button"
                  className={`btn btn-sm ${days === d ? "btn-primary" : ""}`}
                  onClick={() => {
                    setDays(d);
                    setLaundryAfterDay(Math.max(1, Math.floor(d / 2)));
                  }}
                >
                  {d} days
                </button>
              ))}
              <input
                id="trip-days-select"
                type="number"
                min={1}
                max={14}
                value={days}
                onChange={(e) => {
                  const next = Math.max(1, Math.min(14, Number(e.target.value) || 1));
                  setDays(next);
                  setLaundryAfterDay(Math.max(1, Math.floor(next / 2)));
                }}
                className="text-input"
                style={{ width: 72 }}
              />
            </div>
          </div>

          <div className="field-group">
            <span className="field-label">Packing style</span>
            <div className="tag-toggle-grid" role="group" aria-label="Packing style">
              <button
                type="button"
                className={`tag-toggle ${packingMode === "balanced" ? "selected" : ""}`}
                aria-pressed={packingMode === "balanced"}
                onClick={() => setPackingMode("balanced")}
              >
                Balanced (default)
              </button>
              <button
                type="button"
                className={`tag-toggle ${packingMode === "light" ? "selected" : ""}`}
                aria-pressed={packingMode === "light"}
                onClick={() => setPackingMode("light")}
              >
                Light packing
              </button>
            </div>
          </div>

          <div className="field-group">
            <span className="field-label">Occasions on this trip</span>
            <div className="tag-toggle-grid">
              {occasions.map((occ) => {
                const active = selectedOccasions.includes(occ.id);
                return (
                  <button
                    key={occ.id}
                    type="button"
                    className={`tag-toggle ${active ? "selected" : ""}`}
                    aria-pressed={active}
                    onClick={() => toggleOccasion(occ.id)}
                  >
                    {occ.label}
                  </button>
                );
              })}
            </div>
          </div>

          <div className="field-group">
            <span className="field-label">Expected weather (manual)</span>
            <div className="tag-toggle-grid">
              <button
                type="button"
                className={`tag-toggle ${weather === "" ? "selected" : ""}`}
                aria-pressed={weather === ""}
                onClick={() => setWeather("")}
              >
                Any
              </button>
              {weatherOptions.map((w) => (
                <button
                  key={w.id}
                  type="button"
                  className={`tag-toggle ${weather === w.id ? "selected" : ""}`}
                  aria-pressed={weather === w.id}
                  onClick={() => setWeather(w.id)}
                >
                  {w.label}
                </button>
              ))}
            </div>
          </div>
        </div>

        <div
          style={{
            marginTop: 12,
            paddingTop: 12,
            borderTop: "1px solid var(--border-subtle)",
            display: "flex",
            gap: 16,
            flexWrap: "wrap",
            alignItems: "center",
          }}
        >
          <label style={{ display: "inline-flex", alignItems: "center", gap: 6, fontSize: 13 }}>
            <input
              type="checkbox"
              checked={laundryAvailable}
              disabled={days < 2}
              onChange={(e) => setLaundryAvailable(e.target.checked)}
            />
            <span>Mid-trip laundry available</span>
          </label>

          {laundryAvailable && days >= 2 && (
            <label style={{ display: "inline-flex", alignItems: "center", gap: 6, fontSize: 13 }}>
              <span>Laundry after Day</span>
              <select
                aria-label="Laundry after day"
                className="select-input"
                style={{ width: "auto", padding: "3px 8px" }}
                value={effectiveLaundryDay}
                onChange={(e) => setLaundryAfterDay(Number(e.target.value))}
              >
                {Array.from({ length: days - 1 }, (_, i) => i + 1).map((d) => (
                  <option key={d} value={d}>
                    Day {d}
                  </option>
                ))}
              </select>
            </label>
          )}

          <label style={{ display: "inline-flex", alignItems: "center", gap: 6, fontSize: 13 }}>
            <input
              type="checkbox"
              checked={allowTopReuse}
              onChange={(e) => setAllowTopReuse(e.target.checked)}
            />
            <span>Allow reusing tops/dresses (up to 2× per cycle)</span>
          </label>

          {availableItems.length > 0 && (
            <button
              type="button"
              className="btn btn-sm"
              aria-expanded={constraintsOpen}
              onClick={() => setConstraintsOpen((v) => !v)}
            >
              {constraintsOpen
                ? "Hide Must-Pack / Exclude"
                : `Must-Pack (${mustPackIds.length}) / Exclude (${excludedIds.length})`}
            </button>
          )}
        </div>

        {constraintsOpen && availableItems.length > 0 && (
          <div
            style={{
              marginTop: 12,
              padding: 12,
              borderRadius: 10,
              background: "var(--surface-2, #f7f5f0)",
              border: "1px solid var(--border-subtle)",
            }}
          >
            <div style={{ fontSize: 12.5, color: "var(--ink-muted)", marginBottom: 8 }}>
              Choose garments you must bring or leave home for this trip (unavailable/laundry items are already excluded).
            </div>
            <div style={{ display: "grid", gap: 6, maxHeight: 200, overflowY: "auto" }}>
              {availableItems.map((it) => {
                const isMust = mustPackIds.includes(it.id);
                const isExcl = excludedIds.includes(it.id);
                return (
                  <div
                    key={it.id}
                    style={{
                      display: "flex",
                      justifyContent: "space-between",
                      alignItems: "center",
                      gap: 8,
                      fontSize: 12.5,
                      padding: "4px 6px",
                      borderRadius: 6,
                      background: "var(--surface-1)",
                    }}
                  >
                    <span>
                      <strong>{it.name}</strong>{" "}
                      <span style={{ color: "var(--ink-muted)" }}>
                        ({categoryLabels[it.category] ?? it.category})
                      </span>
                    </span>
                    <div style={{ display: "flex", gap: 6 }}>
                      <button
                        type="button"
                        className={`btn btn-sm ${isMust ? "btn-primary" : ""}`}
                        style={{ fontSize: 11, padding: "2px 8px" }}
                        onClick={() => handleToggleMustPack(it.id)}
                      >
                        {isMust ? "Must pack ✓" : "Must pack"}
                      </button>
                      <button
                        type="button"
                        className={`btn btn-sm ${isExcl ? "btn-primary" : ""}`}
                        style={{ fontSize: 11, padding: "2px 8px" }}
                        onClick={() => handleToggleExcluded(it.id)}
                      >
                        {isExcl ? "Excluded ✓" : "Exclude"}
                      </button>
                    </div>
                  </div>
                );
              })}
            </div>
          </div>
        )}

        <div style={{ marginTop: 14, display: "flex", alignItems: "center", gap: 10, flexWrap: "wrap" }}>
          <button
            type="button"
            className="btn btn-primary"
            disabled={loading}
            onClick={() => void runPlan({ nextSeed: 0, avoidSignature: null })}
          >
            <Luggage size={16} />
            {loading ? "Planning trip…" : "Build Packing Capsule"}
          </button>
          {plan && plan.daily_plan.length > 0 && (
            <button
              type="button"
              className="btn btn-sm"
              disabled={loading}
              onClick={() =>
                void runPlan({
                  nextSeed: planSeed + 1,
                  avoidSignature: plan.plan_signature || null,
                })
              }
            >
              <RefreshCw size={14} />
              Generate another plan
            </button>
          )}
          <span style={{ fontSize: 12, color: "var(--ink-muted)" }}>
            Without laundry, tops &amp; dresses are kept to 1 wear each by default (planning heuristic, not a hygiene rule).
          </span>
        </div>
      </div>

      {error && (
        <div className="alert-error" role="alert" style={{ marginBottom: 16 }}>
          {error}
        </div>
      )}

      {plan && (
        <>
          <div
            className={
              plan.status === "conflict" || plan.status === "empty"
                ? "alert-warning"
                : plan.status === "incomplete"
                ? "alert-warning"
                : "variety-banner"
            }
            role="status"
            style={{ marginBottom: 16 }}
          >
            <div>
              <strong style={{ display: "inline-flex", alignItems: "center", gap: 6 }}>
                {plan.status === "complete" || !plan.status ? (
                  <Sparkles size={14} />
                ) : (
                  <AlertTriangle size={14} />
                )}
                {plan.coverage_note}
              </strong>
              {plan.weather_note && (
                <div style={{ fontSize: 12.5, marginTop: 4 }}>{plan.weather_note}</div>
              )}
              {plan.missing_note && (
                <div style={{ fontSize: 12.5, marginTop: 4 }}>{plan.missing_note}</div>
              )}
              {plan.relaxation_options && plan.relaxation_options.length > 0 && (
                <div style={{ display: "flex", gap: 8, flexWrap: "wrap", marginTop: 8 }}>
                  {plan.relaxation_options.map((opt) => (
                    <button
                      key={opt.action}
                      type="button"
                      className="btn btn-sm"
                      disabled={loading}
                      onClick={() => handleApplyRelaxation(opt.action)}
                    >
                      {opt.label}
                    </button>
                  ))}
                </div>
              )}
            </div>
            {plan.total_packing_items > 0 && (
              <span className="badge badge-wardiq tabular" style={{ flexShrink: 0 }}>
                Packed: {packedCount}/{plan.total_packing_items}
              </span>
            )}
          </div>

          {plan.planning_assumptions && plan.planning_assumptions.length > 0 && (
            <details style={{ fontSize: 12, color: "var(--ink-muted)", marginBottom: 16 }}>
              <summary style={{ cursor: "pointer", fontWeight: 600 }}>
                Planning assumptions &amp; diversity metrics
              </summary>
              <ul style={{ margin: "6px 0 0 18px", padding: 0 }}>
                {plan.planning_assumptions.map((a, idx) => (
                  <li key={idx}>{a}</li>
                ))}
                {plan.diversity_metrics && (
                  <li>
                    Distinct core outfits: {plan.diversity_metrics.unique_core_outfits}/
                    {plan.total_outfits_planned} · Top/dress reuses:{" "}
                    {plan.diversity_metrics.top_dress_reuses} · Consecutive top repeats:{" "}
                    {plan.diversity_metrics.consecutive_top_repeats} · Bag-only swaps:{" "}
                    {plan.diversity_metrics.bag_only_swaps}
                  </li>
                )}
              </ul>
            </details>
          )}

          {plan.packing_items.length > 0 && (
            <div className="trip-results-grid">
              <div className="card">
                <h2 className="section-title" style={{ marginTop: 0 }}>
                  Packing Checklist ({plan.total_packing_items} pieces)
                </h2>
                <div className="packing-checklist">
                  {plan.packing_items.map((item) => {
                    const checked = Boolean(packedChecks[item.id]);
                    const usage = usageByItemId[item.id];
                    return (
                      <button
                        key={item.id}
                        type="button"
                        className={`packing-item-row ${checked ? "packed" : ""}`}
                        aria-pressed={checked}
                        onClick={() =>
                          setPackedChecks((prev) => ({ ...prev, [item.id]: !prev[item.id] }))
                        }
                      >
                        {checked ? (
                          <CheckSquare size={18} style={{ color: "var(--green-700)", flexShrink: 0 }} />
                        ) : (
                          <Square size={18} style={{ color: "var(--ink-muted)", flexShrink: 0 }} />
                        )}
                        <img src={item.photo_url} alt={item.name} className="packing-item-thumb" />
                        <div style={{ textAlign: "left" }}>
                          <div style={{ fontWeight: 600, fontSize: 13.5 }}>{item.name}</div>
                          <div style={{ fontSize: 12, color: "var(--ink-muted)" }}>
                            {categoryLabels[item.category] ?? item.category} · {item.dominant_color_name}
                            {usage && (
                              <>
                                {" "}
                                · Day{usage.days_worn.length === 1 ? "" : "s"}{" "}
                                {usage.days_worn.join(", ")} ({usage.wear_count}×)
                                {usage.reused_after_laundry ? " · post-laundry" : ""}
                              </>
                            )}
                          </div>
                        </div>
                      </button>
                    );
                  })}
                </div>
              </div>

              <div className="card">
                <h2 className="section-title" style={{ marginTop: 0 }}>
                  Day-by-Day Outfits ({plan.total_outfits_planned}/{plan.days} days)
                </h2>
                <div className="trip-day-list">
                  {plan.daily_plan.map((dayPlan) => (
                    <article key={dayPlan.day} className="trip-day-card">
                      <div
                        style={{
                          display: "flex",
                          justifyContent: "space-between",
                          alignItems: "center",
                          gap: 8,
                          marginBottom: 8,
                        }}
                      >
                        <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
                          <strong style={{ fontSize: 14, color: "var(--green-900)" }}>
                            Day {dayPlan.day}
                          </strong>
                          <span className="badge badge-demo">{dayPlan.occasion_label}</span>
                          {plan.laundry_after_day === dayPlan.day && (
                            <span className="badge badge-wardiq">Laundry after Day {dayPlan.day}</span>
                          )}
                        </div>
                        <span className="badge badge-wardiq tabular">
                          {Math.round(dayPlan.outfit.scores.final * 100)}% · Model #
                          {dayPlan.outfit.model_rank ?? dayPlan.outfit.rank}
                        </span>
                      </div>
                      <div className="trip-day-pieces">
                        {dayPlan.outfit.pieces.map((p) => (
                          <div key={p.id} className="trip-day-piece">
                            {p.photo_url && (
                              <img src={p.photo_url} alt={p.name} className="trip-day-thumb" />
                            )}
                            <span>{p.name}</span>
                          </div>
                        ))}
                      </div>
                    </article>
                  ))}
                  {(plan.uncovered_days ?? []).map((dayNum) => (
                    <article
                      key={`uncov-${dayNum}`}
                      className="trip-day-card"
                      style={{ borderStyle: "dashed", opacity: 0.85 }}
                    >
                      <strong style={{ fontSize: 13.5, color: "var(--rose-ink)" }}>
                        Day {dayNum} — Uncovered under current reuse rules
                      </strong>
                      <div style={{ fontSize: 12, color: "var(--ink-muted)", marginTop: 4 }}>
                        Add garments, enable mid-trip laundry, or explicitly allow top/dress reuse above.
                      </div>
                    </article>
                  ))}
                </div>
              </div>
            </div>
          )}
        </>
      )}
    </section>
  );
}
