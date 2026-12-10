import { useEffect, useMemo, useState } from "react";
import { Pencil, Plus, RotateCcw, Search, Sparkles, Trash2, X } from "lucide-react";
import { api } from "../api";
import type { CategoryMeta, ColorPreset, GarmentColorAnalysis, GarmentItem, SubcategoryMeta, WeatherConditionMeta } from "../types";

interface WardrobeViewProps {
  ownerName: string;
  items: GarmentItem[];
  categories: CategoryMeta[];
  subcategories?: SubcategoryMeta[];
  styleTags: string[];
  weatherConditions?: WeatherConditionMeta[];
  colorPresets?: ColorPreset[];
  loading: boolean;
  error: string | null;
  onOpenUpload: (hintCategory?: string) => void;
  onStylePiece?: (item: GarmentItem) => void;
  onChanged: (toastMessage: string) => void;
  onRetry?: () => void;
}

const DEFAULT_SEASONS: WeatherConditionMeta[] = [
  { id: "warm", label: "Warm", description: "Warm weather" },
  { id: "mild", label: "Mild", description: "Mild weather" },
  { id: "cool", label: "Cool", description: "Cool weather" },
  { id: "rainy", label: "Rainy", description: "Rainy weather" },
];

export function WardrobeView({
  ownerName,
  items,
  categories,
  subcategories = [],
  styleTags,
  weatherConditions = [],
  colorPresets = [],
  loading,
  error,
  onOpenUpload,
  onStylePiece,
  onChanged,
  onRetry,
}: WardrobeViewProps) {
  // Active filters and sort state stay preserved across edits and wardrobe refreshes
  const [selectedCategory, setSelectedCategory] = useState<string>("all");
  const [selectedColor, setSelectedColor] = useState<string>("all");
  const [selectedStyle, setSelectedStyle] = useState<string>("all");
  const [selectedAvailability, setSelectedAvailability] = useState<string>("all");
  const [searchQuery, setSearchQuery] = useState<string>("");
  const [sortBy, setSortBy] = useState<"newest" | "oldest" | "name">("newest");

  const [editingItem, setEditingItem] = useState<GarmentItem | null>(null);
  const [editName, setEditName] = useState("");
  const [editCategory, setEditCategory] = useState("");
  const [editSubcategory, setEditSubcategory] = useState("");
  const [editAvailability, setEditAvailability] = useState<"available" | "laundry" | "unavailable">("available");
  const [editTags, setEditTags] = useState<string[]>([]);
  const [editSeasonTags, setEditSeasonTags] = useState<string[]>([]);
  const [editColorName, setEditColorName] = useState<string>("");
  const [reanalyzingColor, setReanalyzingColor] = useState(false);
  const [reanalyzePreview, setReanalyzePreview] = useState<GarmentColorAnalysis | null>(null);
  const [savingEdit, setSavingEdit] = useState(false);
  const [editError, setEditError] = useState<string | null>(null);
  const [togglingAvailId, setTogglingAvailId] = useState<string | null>(null);

  const [confirmDeleteId, setConfirmDeleteId] = useState<string | null>(null);
  const [deletingId, setDeletingId] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);

  useEffect(() => {
    if (!editingItem) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape" && !savingEdit) setEditingItem(null);
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [editingItem, savingEdit]);

  const categoryLabels = useMemo(
    () => Object.fromEntries(categories.map((c) => [c.id, c.label])),
    [categories]
  );

  const subcategoryLabels = useMemo(
    () => Object.fromEntries(subcategories.map((s) => [s.id, s.label])),
    [subcategories]
  );

  const countsByCategory = useMemo(() => {
    const counts: Record<string, number> = {};
    for (const item of items) {
      counts[item.category] = (counts[item.category] || 0) + 1;
    }
    return counts;
  }, [items]);

  const availableColors = useMemo(() => {
    const set = new Set<string>();
    for (const item of items) {
      if (item.dominant_color_name) set.add(item.dominant_color_name);
    }
    return Array.from(set).sort((a, b) => a.localeCompare(b));
  }, [items]);

  const availableStyles = useMemo(() => {
    const set = new Set<string>();
    for (const item of items) {
      for (const tag of item.style_tags) set.add(tag);
    }
    return Array.from(set).sort((a, b) => a.localeCompare(b));
  }, [items]);

  const presentCategories = useMemo(
    () => categories.filter((c) => (countsByCategory[c.id] || 0) > 0),
    [categories, countsByCategory]
  );

  const hasActiveFilters =
    selectedCategory !== "all" ||
    selectedColor !== "all" ||
    selectedStyle !== "all" ||
    selectedAvailability !== "all" ||
    searchQuery.trim() !== "" ||
    sortBy !== "newest";

  const clearFilters = () => {
    setSelectedCategory("all");
    setSelectedColor("all");
    setSelectedStyle("all");
    setSelectedAvailability("all");
    setSearchQuery("");
    setSortBy("newest");
  };

  const filteredItems = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    const matched = items.filter((item) => {
      if (selectedCategory !== "all" && item.category !== selectedCategory) return false;
      if (selectedColor !== "all" && item.dominant_color_name !== selectedColor) return false;
      if (selectedStyle !== "all" && !item.style_tags.includes(selectedStyle)) return false;
      if (selectedAvailability !== "all" && (item.availability || "available") !== selectedAvailability) return false;
      if (q && !item.name.toLowerCase().includes(q)) return false;
      return true;
    });

    const sorted = [...matched];
    if (sortBy === "oldest") {
      sorted.sort((a, b) => a.created_at.localeCompare(b.created_at) || a.id.localeCompare(b.id));
    } else if (sortBy === "name") {
      sorted.sort((a, b) => a.name.localeCompare(b.name) || a.id.localeCompare(b.id));
    } else {
      sorted.sort((a, b) => b.created_at.localeCompare(a.created_at) || a.id.localeCompare(b.id));
    }
    return sorted;
  }, [items, selectedCategory, selectedColor, selectedStyle, selectedAvailability, searchQuery, sortBy]);

  const startEdit = (item: GarmentItem) => {
    setEditingItem(item);
    setEditName(item.name);
    setEditCategory(item.category);
    setEditSubcategory(item.subcategory || "");
    setEditAvailability(item.availability || "available");
    setEditTags(item.style_tags);
    setEditSeasonTags(item.season_tags ?? []);
    setEditColorName(item.dominant_color_name);
    setReanalyzePreview(null);
    setEditError(null);
  };

  const handleCycleAvailability = async (item: GarmentItem) => {
    const current = item.availability || "available";
    const next: "available" | "laundry" | "unavailable" =
      current === "available" ? "laundry" : current === "laundry" ? "unavailable" : "available";
    setTogglingAvailId(item.id);
    setActionError(null);
    try {
      await api.updateItem(item.id, { availability: next });
      const label = next === "available" ? "Available" : next === "laundry" ? "In Laundry" : "Unavailable";
      onChanged(`Marked "${item.name}" as ${label}`);
    } catch (err) {
      setActionError(err instanceof Error ? err.message : "Could not update availability.");
    } finally {
      setTogglingAvailId(null);
    }
  };

  const handleSaveEdit = async (event: React.FormEvent) => {
    event.preventDefault();
    if (!editingItem) return;
    if (!editName.trim()) {
      setEditError("Item name cannot be blank.");
      return;
    }
    setSavingEdit(true);
    setEditError(null);
    try {
      const colorChanged = editColorName && editColorName !== editingItem.dominant_color_name;
      const preset = colorPresets.find((p) => p.name === editColorName);
      await api.updateItem(editingItem.id, {
        name: editName.trim(),
        category: editCategory,
        subcategory: editSubcategory || null,
        availability: editAvailability,
        style_tags: editTags,
        season_tags: editSeasonTags,
        ...(colorChanged
          ? {
              dominant_color_name: editColorName,
              dominant_color_hex: preset?.hex,
            }
          : {}),
      });
      setEditingItem(null);
      onChanged(`Updated "${editName.trim()}" (active filters preserved)`);
    } catch (err) {
      setEditError(err instanceof Error ? err.message : "Could not update item.");
    } finally {
      setSavingEdit(false);
    }
  };

  const handleDelete = async (item: GarmentItem) => {
    setDeletingId(item.id);
    setActionError(null);
    try {
      await api.deleteItem(item.id);
      setConfirmDeleteId(null);
      onChanged(`Removed "${item.name}" from your wardrobe`);
    } catch (err) {
      setActionError(err instanceof Error ? err.message : "Could not delete item.");
    } finally {
      setDeletingId(null);
    }
  };

  return (
    <section aria-label="Private wardrobe catalog">
      <div className="section-header">
        <div>
          <h1 className="editorial-title">{ownerName}&apos;s Wardrobe</h1>
          <p className="section-subtitle">
            Private garment catalog with WARDIQ taxonomy categories, CIE LAB color palettes, search, filters, and sorting.
          </p>
        </div>
        <button type="button" className="btn btn-primary" onClick={() => onOpenUpload()}>
          <Plus size={16} />
          Add garment photo
        </button>
      </div>

      {(error || actionError) && (
        <div
          className="alert-error"
          role="alert"
          style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: 12, flexWrap: "wrap" }}
        >
          <span>{actionError ?? error}</span>
          {onRetry && error && (
            <button type="button" className="btn btn-sm" onClick={onRetry} disabled={loading}>
              Retry
            </button>
          )}
        </div>
      )}

      {/* Search, Color, Style, Sort & Clear Filters Toolbar */}
      <div className="wardrobe-toolbar" role="search" aria-label="Filter and sort wardrobe">
        <div style={{ position: "relative" }}>
          <Search
            size={15}
            style={{
              position: "absolute",
              left: 11,
              top: "50%",
              transform: "translateY(-50%)",
              color: "var(--ink-muted)",
              pointerEvents: "none",
            }}
          />
          <input
            type="search"
            className="text-input"
            style={{ paddingLeft: 34 }}
            placeholder="Search by item name…"
            aria-label="Search wardrobe by item name"
            value={searchQuery}
            onChange={(e) => setSearchQuery(e.target.value)}
          />
        </div>

        <select
          className="select-input"
          aria-label="Filter by category"
          value={selectedCategory}
          onChange={(e) => setSelectedCategory(e.target.value)}
        >
          <option value="all">All categories ({items.length})</option>
          {presentCategories.map((c) => (
            <option key={c.id} value={c.id}>
              {c.label} ({countsByCategory[c.id]})
            </option>
          ))}
        </select>

        <select
          className="select-input"
          aria-label="Filter by color"
          value={selectedColor}
          onChange={(e) => setSelectedColor(e.target.value)}
        >
          <option value="all">All colors</option>
          {availableColors.map((col) => (
            <option key={col} value={col}>
              {col}
            </option>
          ))}
        </select>

        {availableStyles.length > 0 ? (
          <select
            className="select-input"
            aria-label="Filter by style tag"
            value={selectedStyle}
            onChange={(e) => setSelectedStyle(e.target.value)}
          >
            <option value="all">All styles</option>
            {availableStyles.map((st) => (
              <option key={st} value={st}>
                {st.replace("_", " ")}
              </option>
            ))}
          </select>
        ) : (
          <div style={{ fontSize: 12, color: "var(--ink-muted)", padding: "0 4px" }}>No style tags yet</div>
        )}

        <select
          className="select-input"
          aria-label="Filter by availability"
          value={selectedAvailability}
          onChange={(e) => setSelectedAvailability(e.target.value)}
        >
          <option value="all">All availability</option>
          <option value="available">Available</option>
          <option value="laundry">In Laundry</option>
          <option value="unavailable">Unavailable</option>
        </select>

        <select
          className="select-input"
          aria-label="Sort wardrobe"
          value={sortBy}
          onChange={(e) => setSortBy(e.target.value as "newest" | "oldest" | "name")}
        >
          <option value="newest">Sort: Newest</option>
          <option value="oldest">Sort: Oldest</option>
          <option value="name">Sort: Name (A–Z)</option>
        </select>

        <button
          type="button"
          className="btn btn-sm"
          onClick={clearFilters}
          disabled={!hasActiveFilters}
        >
          <RotateCcw size={13} />
          Clear filters
        </button>
      </div>

      {/* Quick Category Pills */}
      {presentCategories.length > 0 && (
        <div className="filter-bar" role="group" aria-label="Quick category filter pills">
          <button
            type="button"
            className={`filter-pill ${selectedCategory === "all" ? "active" : ""}`}
            onClick={() => setSelectedCategory("all")}
          >
            All <span className="tabular">({items.length})</span>
          </button>
          {presentCategories.map((cat) => (
            <button
              key={cat.id}
              type="button"
              className={`filter-pill ${selectedCategory === cat.id ? "active" : ""}`}
              onClick={() => setSelectedCategory(cat.id)}
            >
              {cat.label} <span className="tabular">({countsByCategory[cat.id]})</span>
            </button>
          ))}
          <span style={{ marginLeft: "auto", fontSize: 12, color: "var(--ink-muted)" }} className="tabular">
            Showing {filteredItems.length} of {items.length} garments
          </span>
        </div>
      )}

      {loading ? (
        <div className="state-card">Loading your wardrobe…</div>
      ) : filteredItems.length === 0 ? (
        <div className="state-card">
          <h3 className="state-title">
            {items.length === 0 ? "Your wardrobe is empty" : "No garments match these filters"}
          </h3>
          <p style={{ margin: "0 0 16px" }}>
            {items.length === 0
              ? "Upload a clothing photo to extract its CIE LAB palette and start generating outfit recommendations."
              : "Try clearing one or more filters to view all of your garments."}
          </p>
          {items.length === 0 ? (
            <button type="button" className="btn btn-primary" onClick={() => onOpenUpload()}>
              <Plus size={16} />
              Upload garment photo
            </button>
          ) : (
            <button type="button" className="btn" onClick={clearFilters}>
              Clear filters
            </button>
          )}
        </div>
      ) : (
        <div className="wardrobe-grid">
          {filteredItems.map((item) => (
            <article key={item.id} className="garment-card">
              <div className="garment-thumb-box">
                <img src={item.photo_url} alt={item.name} className="garment-thumb" loading="lazy" />
                <span className="garment-cat-pill">
                  {categoryLabels[item.category] ?? item.category}
                  {item.subcategory ? ` · ${subcategoryLabels[item.subcategory] ?? item.subcategory}` : ""}
                </span>
              </div>

              <div className="garment-body">
                <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start", gap: 6 }}>
                  <h3 className="garment-title" style={{ margin: 0 }}>{item.name}</h3>
                  <button
                    type="button"
                    className={`badge ${
                      (item.availability || "available") === "available"
                        ? "badge-wardiq"
                        : "badge-demo"
                    }`}
                    style={{ cursor: "pointer", border: "none", fontSize: 10.5, flexShrink: 0 }}
                    disabled={togglingAvailId === item.id}
                    onClick={() => handleCycleAvailability(item)}
                    title="Click to cycle garment availability (Available / In Laundry / Unavailable). Laundry & Unavailable items are excluded from outfits and trip packing."
                  >
                    {(item.availability || "available") === "available"
                      ? "Available"
                      : item.availability === "laundry"
                      ? "In Laundry"
                      : "Unavailable"}
                  </button>
                </div>

                <div className="palette-strip">
                  <span className="swatch-dots" aria-label="Extracted CIE LAB palette">
                    {item.color_palette.slice(0, 5).map((sw, idx) => (
                      <span
                        key={idx}
                        className="swatch-dot"
                        style={{ backgroundColor: sw.hex }}
                        title={`${sw.name} · L=${sw.L} a=${sw.a} b=${sw.b} (${Math.round(sw.proportion * 100)}%)`}
                      />
                    ))}
                  </span>
                  <span className="color-label-text">{item.dominant_color_name}</span>
                </div>

                {((item.style_tags && item.style_tags.length > 0) ||
                  (item.season_tags && item.season_tags.length > 0)) && (
                  <div className="tag-row">
                    {item.style_tags.map((tag) => (
                      <span key={tag} className="mini-tag">
                        {tag.replace("_", " ")}
                      </span>
                    ))}
                    {(item.season_tags ?? []).map((st) => (
                      <span key={`season_${st}`} className="mini-tag mini-tag-season">
                        {st}
                      </span>
                    ))}
                  </div>
                )}

                <div className="garment-actions">
                  {onStylePiece && (
                    <button
                      type="button"
                      className="btn btn-sm btn-primary"
                      onClick={() => onStylePiece(item)}
                      title={`See outfits built around ${item.name}`}
                    >
                      <Sparkles size={13} />
                      Style this piece
                    </button>
                  )}
                  <button type="button" className="btn btn-sm" onClick={() => startEdit(item)}>
                    <Pencil size={13} />
                    Edit
                  </button>

                  {confirmDeleteId === item.id ? (
                    <div style={{ display: "flex", gap: 6 }}>
                      <button
                        type="button"
                        className="btn btn-sm"
                        onClick={() => setConfirmDeleteId(null)}
                        disabled={deletingId === item.id}
                      >
                        Cancel
                      </button>
                      <button
                        type="button"
                        className="btn btn-danger btn-sm"
                        onClick={() => handleDelete(item)}
                        disabled={deletingId === item.id}
                      >
                        {deletingId === item.id ? "Removing…" : "Confirm"}
                      </button>
                    </div>
                  ) : (
                    <button
                      type="button"
                      className="btn btn-ghost btn-sm"
                      onClick={() => setConfirmDeleteId(item.id)}
                      aria-label={`Remove ${item.name}`}
                    >
                      <Trash2 size={14} />
                      Remove
                    </button>
                  )}
                </div>
              </div>
            </article>
          ))}
        </div>
      )}

      {editingItem && (
        <div className="modal-backdrop" role="dialog" aria-modal="true" aria-labelledby="edit-item-title">
          <div className="modal-card" style={{ maxWidth: 480 }}>
            <div className="modal-header">
              <h2 id="edit-item-title" className="modal-title">
                Edit Garment
              </h2>
              <button
                type="button"
                className="btn btn-ghost btn-sm"
                onClick={() => setEditingItem(null)}
                aria-label="Close"
              >
                <X size={18} />
              </button>
            </div>

            {editError && (
              <div className="alert-error" role="alert">
                {editError}
              </div>
            )}

            <form onSubmit={handleSaveEdit}>
              <div className="field-group">
                <label className="field-label" htmlFor="edit-garment-name">
                  Item name
                </label>
                <input
                  id="edit-garment-name"
                  type="text"
                  className="text-input"
                  maxLength={80}
                  value={editName}
                  onChange={(e) => setEditName(e.target.value)}
                />
              </div>

              <div className="field-group">
                <label className="field-label" htmlFor="edit-garment-category">
                  Category
                </label>
                <select
                  id="edit-garment-category"
                  className="select-input"
                  value={editCategory}
                  onChange={(e) => {
                    const nextCat = e.target.value;
                    setEditCategory(nextCat);
                    if (editSubcategory) {
                      const match = subcategories.find((s) => s.id === editSubcategory);
                      if (match && match.category !== nextCat) setEditSubcategory("");
                    }
                  }}
                >
                  {categories.map((c) => (
                    <option key={c.id} value={c.id}>
                      {c.label}
                    </option>
                  ))}
                </select>
              </div>

              {subcategories.some((s) => s.category === editCategory) && (
                <div className="field-group">
                  <label className="field-label" htmlFor="edit-garment-subcategory">
                    Subcategory (optional)
                  </label>
                  <select
                    id="edit-garment-subcategory"
                    className="select-input"
                    value={editSubcategory}
                    onChange={(e) => setEditSubcategory(e.target.value)}
                  >
                    <option value="">Unspecified</option>
                    {subcategories
                      .filter((s) => s.category === editCategory)
                      .map((s) => (
                        <option key={s.id} value={s.id}>
                          {s.label}
                        </option>
                      ))}
                  </select>
                </div>
              )}

              <div className="field-group">
                <label className="field-label" htmlFor="edit-garment-availability">
                  Availability (Laundry / Unavailable items are excluded from outfits &amp; trips)
                </label>
                <select
                  id="edit-garment-availability"
                  className="select-input"
                  value={editAvailability}
                  onChange={(e) =>
                    setEditAvailability(e.target.value as "available" | "laundry" | "unavailable")
                  }
                >
                  <option value="available">Available</option>
                  <option value="laundry">In Laundry</option>
                  <option value="unavailable">Unavailable</option>
                </select>
              </div>

              <div className="field-group">
                <label className="field-label" htmlFor="edit-garment-color">
                  Dominant colour (manual correction or explicit re-analysis)
                </label>
                <div style={{ display: "flex", gap: 8, flexWrap: "wrap", alignItems: "center" }}>
                  <select
                    id="edit-garment-color"
                    className="select-input"
                    style={{ flex: 1, minWidth: 180 }}
                    value={editColorName}
                    onChange={(e) => setEditColorName(e.target.value)}
                  >
                    {!colorPresets.some((p) => p.name === editColorName) && editColorName && (
                      <option value={editColorName}>{editColorName}</option>
                    )}
                    {(colorPresets.length > 0
                      ? colorPresets
                      : [
                          { name: "Black", hex: "#181818" },
                          { name: "White", hex: "#f8f8f7" },
                          { name: "Ivory", hex: "#f1ece1" },
                          { name: "Beige", hex: "#d6c5ad" },
                          { name: "Navy", hex: "#1e2e4a" },
                          { name: "Multicolour", hex: "#7c6b8f" },
                        ]
                    ).map((preset) => (
                      <option key={preset.name} value={preset.name}>
                        {preset.name}
                      </option>
                    ))}
                  </select>
                  <button
                    type="button"
                    className="btn btn-sm"
                    disabled={reanalyzingColor || savingEdit}
                    onClick={async () => {
                      if (!editingItem) return;
                      setReanalyzingColor(true);
                      setEditError(null);
                      try {
                        const res = await api.reanalyzeItemColor(editingItem.id, { apply: false });
                        setReanalyzePreview(res.color_analysis);
                      } catch (err) {
                        setEditError(err instanceof Error ? err.message : "Could not re-analyze colour.");
                      } finally {
                        setReanalyzingColor(false);
                      }
                    }}
                  >
                    {reanalyzingColor ? "Analyzing…" : "Re-analyze colour"}
                  </button>
                </div>
                {reanalyzePreview && (
                  <div className="alert-info" role="status" style={{ marginTop: 8, fontSize: 12 }}>
                    <div>
                      <strong>Preview:</strong> {reanalyzePreview.dominant_color_name} (method:{" "}
                      {reanalyzePreview.region_method}).{" "}
                      {reanalyzePreview.warnings.join(" ")}
                    </div>
                    <button
                      type="button"
                      className="btn btn-primary btn-sm"
                      style={{ marginTop: 6 }}
                      disabled={reanalyzingColor || savingEdit}
                      onClick={async () => {
                        if (!editingItem) return;
                        setReanalyzingColor(true);
                        try {
                          const applied = await api.reanalyzeItemColor(editingItem.id, { apply: true });
                          if (applied.item) {
                            setEditColorName(applied.item.dominant_color_name);
                            setReanalyzePreview(null);
                            onChanged(`Applied garment-focused colour (${applied.item.dominant_color_name}) to "${editingItem.name}"`);
                          }
                        } catch (err) {
                          setEditError(err instanceof Error ? err.message : "Could not apply re-analyzed colour.");
                        } finally {
                          setReanalyzingColor(false);
                        }
                      }}
                    >
                      Apply re-analyzed colour
                    </button>
                  </div>
                )}
              </div>

              <div className="field-group">
                <span className="field-label">Style tags</span>
                <div className="tag-toggle-grid">
                  {styleTags.map((tag) => {
                    const selected = editTags.includes(tag);
                    return (
                      <button
                        key={tag}
                        type="button"
                        className={`tag-toggle ${selected ? "selected" : ""}`}
                        aria-pressed={selected}
                        onClick={() =>
                          setEditTags((prev) =>
                            prev.includes(tag) ? prev.filter((t) => t !== tag) : [...prev, tag]
                          )
                        }
                      >
                        {tag.replace("_", " ")}
                      </button>
                    );
                  })}
                </div>
              </div>

              <div className="field-group">
                <span className="field-label">Season / weather tags (for Today&apos;s Outfit &amp; Trip Planner)</span>
                <div className="tag-toggle-grid">
                  {(weatherConditions.length > 0 ? weatherConditions : DEFAULT_SEASONS).map((w) => {
                    const selected = editSeasonTags.includes(w.id);
                    return (
                      <button
                        key={w.id}
                        type="button"
                        className={`tag-toggle ${selected ? "selected" : ""}`}
                        aria-pressed={selected}
                        onClick={() =>
                          setEditSeasonTags((prev) =>
                            prev.includes(w.id) ? prev.filter((t) => t !== w.id) : [...prev, w.id]
                          )
                        }
                      >
                        {w.label}
                      </button>
                    );
                  })}
                </div>
              </div>

              <div className="modal-footer">
                <button
                  type="button"
                  className="btn"
                  onClick={() => setEditingItem(null)}
                  disabled={savingEdit}
                >
                  Cancel
                </button>
                <button type="submit" className="btn btn-primary" disabled={savingEdit}>
                  {savingEdit ? "Saving…" : "Save changes"}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </section>
  );
}
