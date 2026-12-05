import { useEffect, useRef, useState } from "react";
import { CheckSquare, Luggage, Sparkles, Square } from "lucide-react";
import { api } from "../api";
import type { CategoryMeta, OccasionMeta, TripPlanResponse, WeatherConditionMeta } from "../types";

interface TripPlannerViewProps {
  ownerName: string;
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
  const [plan, setPlan] = useState<TripPlanResponse | null>(null);
  const [packedChecks, setPackedChecks] = useState<Record<string, boolean>>({});
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const operationRef = useRef(0);
  useEffect(() => {
    operationRef.current += 1;
    setPlan(null);
    setPackedChecks({});
    setError(null);
    setLoading(false);
    return () => { operationRef.current += 1; };
  }, [days, selectedOccasions, weather]);

  const toggleOccasion = (occId: string) => {
    setSelectedOccasions((prev) => {
      if (prev.includes(occId)) {
        return prev.length > 1 ? prev.filter((o) => o !== occId) : prev;
      }
      return [...prev, occId];
    });
  };

  const handleBuild = async () => {
    const op = ++operationRef.current;
    setLoading(true);
    setError(null);
    try {
      const res = await api.planTripCapsule({
        days,
        occasions: selectedOccasions,
        weather: weather || null,
      });
      if (op !== operationRef.current) return;
      setPlan(res);
      setPackedChecks({});
    } catch (err) {
      if (op !== operationRef.current) return;
      setError(err instanceof Error ? err.message : "Could not generate trip packing capsule.");
    } finally {
      if (op === operationRef.current) setLoading(false);
    }
  };

  const packedCount = Object.values(packedChecks).filter(Boolean).length;

  return (
    <section aria-label="Trip packing capsule planner">
      <div className="section-header">
        <div>
          <h1 className="editorial-title">Trip &amp; Capsule Planner for {ownerName}</h1>
          <p className="section-subtitle">
            Build a compact, mix-and-match packing list from your own wardrobe using real WARDIQ M3/M4 outfit combinations.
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
              {[2, 3, 5, 7].map((d) => (
                <button
                  key={d}
                  type="button"
                  className={`btn btn-sm ${days === d ? "btn-primary" : ""}`}
                  onClick={() => setDays(d)}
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
                onChange={(e) => setDays(Math.max(1, Math.min(14, Number(e.target.value) || 1)))}
                className="text-input"
                style={{ width: 72 }}
              />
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
            <span className="field-label">Expected weather (optional)</span>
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

        <div style={{ marginTop: 14, display: "flex", alignItems: "center", gap: 12, flexWrap: "wrap" }}>
          <button type="button" className="btn btn-primary" disabled={loading} onClick={handleBuild}>
            <Luggage size={16} />
            {loading ? "Building capsule…" : "Build Packing Capsule"}
          </button>
          <span style={{ fontSize: 12.5, color: "var(--ink-muted)" }}>
            Minimizes extra luggage while keeping WARDIQ M3/M4 compatibility scores untouched.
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
          <div className="variety-banner" role="status" style={{ marginBottom: 18 }}>
            <div>
              <strong style={{ display: "inline-flex", alignItems: "center", gap: 6 }}>
                <Sparkles size={14} /> {plan.coverage_note}
              </strong>
              {plan.missing_note && (
                <div style={{ fontSize: 12.5, marginTop: 4 }}>{plan.missing_note}</div>
              )}
            </div>
            <span className="badge badge-wardiq tabular">
              Packed: {packedCount}/{plan.total_packing_items}
            </span>
          </div>

          {plan.packing_items.length > 0 && (
            <div className="trip-results-grid">
              <div className="card">
                <h2 className="section-title" style={{ marginTop: 0 }}>
                  Packing Checklist ({plan.total_packing_items} pieces)
                </h2>
                <div className="packing-checklist">
                  {plan.packing_items.map((item) => {
                    const checked = Boolean(packedChecks[item.id]);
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
                          </div>
                        </div>
                      </button>
                    );
                  })}
                </div>
              </div>

              <div className="card">
                <h2 className="section-title" style={{ marginTop: 0 }}>
                  Day-by-Day Outfits ({plan.total_outfits_planned} days)
                </h2>
                <div className="trip-day-list">
                  {plan.daily_plan.map((dayPlan) => (
                    <article key={dayPlan.day} className="trip-day-card">
                      <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 8, marginBottom: 8 }}>
                        <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
                          <strong style={{ fontSize: 14, color: "var(--green-900)" }}>Day {dayPlan.day}</strong>
                          <span className="badge badge-demo">{dayPlan.occasion_label}</span>
                        </div>
                        <span className="badge badge-wardiq tabular">
                          {Math.round(dayPlan.outfit.scores.final * 100)}% · Model #{dayPlan.outfit.model_rank ?? dayPlan.outfit.rank}
                        </span>
                      </div>
                      <div className="trip-day-pieces">
                        {dayPlan.outfit.pieces.map((p) => (
                          <div key={p.id} className="trip-day-piece">
                            {p.photo_url && <img src={p.photo_url} alt={p.name} className="trip-day-thumb" />}
                            <span>{p.name}</span>
                          </div>
                        ))}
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
