import { useCallback, useEffect, useRef, useState } from "react";
import { CheckCircle2, ImagePlus, Sparkles, X } from "lucide-react";
import { api } from "../api";
import type { CategoryMeta, ColorPreset, GarmentItem, PhotoInspectionResponse, SampleGarmentOption, SubcategoryMeta, WeatherConditionMeta } from "../types";

interface UploadGarmentModalProps {
  open: boolean;
  ownerName: string;
  categories: CategoryMeta[];
  subcategories?: SubcategoryMeta[];
  styleTags: string[];
  weatherConditions?: WeatherConditionMeta[];
  colorPresets?: ColorPreset[];
  suggestedHintCategory?: string | null;
  onClose: () => void;
  onSaved: (item: GarmentItem) => void;
}

const DEFAULT_COLOR_PRESETS: ColorPreset[] = [
  { name: "Black", hex: "#181818" },
  { name: "Charcoal", hex: "#3f4145" },
  { name: "Slate Grey", hex: "#7c8087" },
  { name: "Stone", hex: "#b5b2a8" },
  { name: "Ivory", hex: "#f1ece1" },
  { name: "White", hex: "#f8f8f7" },
  { name: "Beige", hex: "#d6c5ad" },
  { name: "Sand", hex: "#d4bc96" },
  { name: "Camel", hex: "#b68854" },
  { name: "Espresso", hex: "#4a3324" },
  { name: "Navy", hex: "#1e2e4a" },
  { name: "Indigo", hex: "#3c5482" },
  { name: "Forest Green", hex: "#264e36" },
  { name: "Olive", hex: "#5f683a" },
  { name: "Burgundy", hex: "#6b1f2e" },
  { name: "Crimson", hex: "#b3242b" },
  { name: "Rust", hex: "#9d4628" },
  { name: "Multicolour", hex: "#7c6b8f" },
];

const DEFAULT_SEASONS: WeatherConditionMeta[] = [
  { id: "warm", label: "Warm", description: "Warm weather" },
  { id: "mild", label: "Mild", description: "Mild weather" },
  { id: "cool", label: "Cool", description: "Cool weather" },
  { id: "rainy", label: "Rainy", description: "Rainy weather" },
];

function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(0)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

function stemName(filename: string): string {
  const withoutExt = filename.replace(/\.[^/.]+$/, "");
  return withoutExt
    .replace(/[_-]+/g, " ")
    .replace(/\s+/g, " ")
    .trim()
    .replace(/\b\w/g, (c) => c.toUpperCase())
    .slice(0, 60);
}

export function UploadGarmentModal({
  open,
  ownerName,
  categories,
  subcategories = [],
  styleTags,
  weatherConditions = [],
  colorPresets = [],
  suggestedHintCategory,
  onClose,
  onSaved,
}: UploadGarmentModalProps) {
  const effectiveColorPresets = colorPresets.length > 0 ? colorPresets : DEFAULT_COLOR_PRESETS;
  const [file, setFile] = useState<File | null>(null);
  const [bulkQueue, setBulkQueue] = useState<File[]>([]);
  const [bulkIndex, setBulkIndex] = useState(0);
  const [bulkSavedCount, setBulkSavedCount] = useState(0);
  const [previewUrl, setPreviewUrl] = useState<string | null>(null);
  const [inspection, setInspection] = useState<PhotoInspectionResponse | null>(null);
  const [inspecting, setInspecting] = useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const [itemName, setItemName] = useState("");
  const [category, setCategory] = useState("");
  const [subcategory, setSubcategory] = useState("");
  const [categoryConfirmed, setCategoryConfirmed] = useState(false);
  const [selectedTags, setSelectedTags] = useState<string[]>([]);
  const [selectedSeasonTags, setSelectedSeasonTags] = useState<string[]>([]);
  const [samples, setSamples] = useState<SampleGarmentOption[]>([]);
  const [samplesLoading, setSamplesLoading] = useState(false);
  const [activeSampleId, setActiveSampleId] = useState<string | null>(null);
  const [selectedRegionId, setSelectedRegionId] = useState<string | null>(null);
  const [cropEditorOpen, setCropEditorOpen] = useState(false);
  const [draftCrop, setDraftCrop] = useState<[number, number, number, number]>([0.15, 0.15, 0.7, 0.7]);
  const [appliedCropBox, setAppliedCropBox] = useState<[number, number, number, number] | null>(null);
  const [colorOverrideName, setColorOverrideName] = useState<string>("");

  // Unified operation token covering sample download, preview URL lifecycle, inspection, errors, and modal close.
  const operationSeqRef = useRef(0);
  const previewUrlRef = useRef<string | null>(null);
  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const submittingRef = useRef(false);
  const closeBtnRef = useRef<HTMLButtonElement | null>(null);
  const onCloseRef = useRef(onClose);
  onCloseRef.current = onClose;

  const replacePreviewUrl = useCallback((nextUrl: string | null) => {
    if (previewUrlRef.current) {
      URL.revokeObjectURL(previewUrlRef.current);
    }
    previewUrlRef.current = nextUrl;
    setPreviewUrl(nextUrl);
  }, []);

  useEffect(() => {
    if (!open) {
      operationSeqRef.current += 1;
      submittingRef.current = false;
      replacePreviewUrl(null);
      if (fileInputRef.current) {
        fileInputRef.current.value = "";
      }
      setFile(null);
      setBulkQueue([]);
      setBulkIndex(0);
      setBulkSavedCount(0);
      setInspection(null);
      setInspecting(false);
      setSaving(false);
      setError(null);
      setItemName("");
      setCategory("");
      setSubcategory("");
      setCategoryConfirmed(false);
      setSelectedTags([]);
      setSelectedSeasonTags([]);
      setActiveSampleId(null);
      setSelectedRegionId(null);
      setCropEditorOpen(false);
      setDraftCrop([0.15, 0.15, 0.7, 0.7]);
      setAppliedCropBox(null);
      setColorOverrideName("");
      return;
    }
    let cancelled = false;
    setSamplesLoading(true);
    api
      .getUploadSamples()
      .then((list) => {
        if (!cancelled) setSamples(list);
      })
      .catch(() => {
        if (!cancelled) setSamples([]);
      })
      .finally(() => {
        if (!cancelled) setSamplesLoading(false);
      });

    const prevActive = document.activeElement as HTMLElement | null;
    closeBtnRef.current?.focus();
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape" && !submittingRef.current) {
        onCloseRef.current();
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => {
      cancelled = true;
      operationSeqRef.current += 1;
      window.removeEventListener("keydown", onKeyDown);
      prevActive?.focus();
    };
  }, [open, replacePreviewUrl]);

  useEffect(() => {
    return () => {
      operationSeqRef.current += 1;
      if (previewUrlRef.current) {
        URL.revokeObjectURL(previewUrlRef.current);
        previewUrlRef.current = null;
      }
    };
  }, []);

  if (!open) return null;

  const runInspection = async (
    opSeq: number,
    picked: File | null,
    presetName?: string,
    sampleId?: string | null,
    regionOpts?: {
      selectedRegionId?: string | null;
      cropBox?: [number, number, number, number] | null;
      preserveForm?: boolean;
    }
  ) => {
    if (opSeq !== operationSeqRef.current) return;
    setError(null);
    if (!regionOpts?.preserveForm) {
      setInspection(null);
      setCategory("");
      setSubcategory("");
      setCategoryConfirmed(false);
      setActiveSampleId(sampleId ?? null);
      setFile(picked);
      setSelectedRegionId(null);
      setCropEditorOpen(false);
      setAppliedCropBox(null);
      setColorOverrideName("");
    }

    if (!picked) {
      replacePreviewUrl(null);
      setInspecting(false);
      return;
    }

    if (!regionOpts?.preserveForm) {
      const nextPreview = URL.createObjectURL(picked);
      if (opSeq !== operationSeqRef.current) {
        URL.revokeObjectURL(nextPreview);
        return;
      }
      replacePreviewUrl(nextPreview);
      setItemName(presetName || stemName(picked.name));
    }
    setInspecting(true);

    try {
      const result = await api.inspectPhoto(picked, {
        selectedRegionId: regionOpts?.selectedRegionId ?? null,
        cropBox: regionOpts?.cropBox ?? null,
        categoryHint: regionOpts?.preserveForm ? category || null : suggestedHintCategory ?? null,
      });
      if (opSeq !== operationSeqRef.current) return;
      setInspection(result);
      setSelectedRegionId(result.color_analysis?.selected_region_id ?? regionOpts?.selectedRegionId ?? null);
      if (result.color_analysis?.applied_bbox_norm && !regionOpts?.cropBox) {
        setDraftCrop(result.color_analysis.applied_bbox_norm);
      }
      if (!regionOpts?.preserveForm) {
        if (result.suggested_category) {
          setCategory(result.suggested_category);
          setCategoryConfirmed(false);
        }
        if (result.recognition_v2?.suggested_subcategory) {
          setSubcategory(result.recognition_v2.suggested_subcategory);
        } else {
          setSubcategory("");
        }
      }
    } catch (err) {
      if (opSeq !== operationSeqRef.current) return;
      if (!regionOpts?.preserveForm) setInspection(null);
      setError(err instanceof Error ? err.message : "Could not process the selected photo.");
    } finally {
      if (opSeq === operationSeqRef.current) {
        setInspecting(false);
      }
    }
  };

  const handleFileChange = async (event: React.ChangeEvent<HTMLInputElement>) => {
    if (saving || submittingRef.current) return;
    const pickedFiles = Array.from(event.target.files || []).slice(0, 10);
    const opSeq = ++operationSeqRef.current;
    if (pickedFiles.length > 1) {
      setBulkQueue(pickedFiles);
      setBulkIndex(0);
      setBulkSavedCount(0);
      await runInspection(opSeq, pickedFiles[0], undefined, null);
    } else {
      setBulkQueue([]);
      setBulkIndex(0);
      setBulkSavedCount(0);
      await runInspection(opSeq, pickedFiles[0] || null, undefined, null);
    }
  };

  const handleSelectSample = async (sample: SampleGarmentOption) => {
    if (saving || submittingRef.current) return;
    const opSeq = ++operationSeqRef.current;
    if (fileInputRef.current) {
      fileInputRef.current.value = "";
    }
    setBulkQueue([]);
    setBulkIndex(0);
    setBulkSavedCount(0);
    setError(null);
    setInspection(null);
    setFile(null);
    setCategory("");
    setSubcategory("");
    setCategoryConfirmed(false);
    setItemName(sample.name);
    setActiveSampleId(sample.id);
    replacePreviewUrl(null);
    setInspecting(true);
    try {
      const sampleFile = await api.fetchSampleImageFile(sample);
      if (opSeq !== operationSeqRef.current) return;
      await runInspection(opSeq, sampleFile, sample.name, sample.id);
    } catch (err) {
      if (opSeq !== operationSeqRef.current) return;
      setInspection(null);
      setFile(null);
      setActiveSampleId(null);
      setError(err instanceof Error ? err.message : "Could not load sample garment image.");
    } finally {
      if (opSeq === operationSeqRef.current) {
        setInspecting(false);
      }
    }
  };

  const toggleTag = (tag: string) => {
    setSelectedTags((prev) =>
      prev.includes(tag) ? prev.filter((t) => t !== tag) : [...prev, tag]
    );
  };

  const handleSubmit = async (event: React.FormEvent) => {
    event.preventDefault();
    if (submittingRef.current || saving) return;
    if (!file || !inspection) {
      setError("Please choose a valid JPEG, PNG, or WebP clothing photo first.");
      return;
    }
    if (!itemName.trim()) {
      setError("Please enter a name for this garment.");
      return;
    }
    if (!category || !categoryConfirmed) {
      setError("Please select and confirm the editable Category before saving.");
      return;
    }

    submittingRef.current = true;
    setSaving(true);
    setError(null);
    try {
      const overridePreset = colorOverrideName
        ? effectiveColorPresets.find((p) => p.name === colorOverrideName)
        : null;
      const saved = await api.uploadItem({
        file,
        name: itemName.trim(),
        category,
        subcategory: subcategory || null,
        styleTags: selectedTags,
        seasonTags: selectedSeasonTags,
        recognitionModelVersion: inspection.recognition_v2?.model_version ?? null,
        recognitionSuggestedCategory: inspection.recognition_v2?.suggested_category ?? null,
        recognitionSuggestedSubcategory: inspection.recognition_v2?.suggested_subcategory ?? null,
        recognitionConfidenceBand: inspection.recognition_v2?.confidence_band ?? null,
        selectedRegionId: appliedCropBox ? null : selectedRegionId,
        cropBox: appliedCropBox,
        dominantColorNameOverride: colorOverrideName || null,
        dominantColorHexOverride: overridePreset?.hex ?? null,
      });
      onSaved(saved);
      if (bulkQueue.length > 1 && bulkIndex + 1 < bulkQueue.length) {
        const nextIdx = bulkIndex + 1;
        setBulkIndex(nextIdx);
        setBulkSavedCount((c) => c + 1);
        setSelectedTags([]);
        setSelectedSeasonTags([]);
        const opSeq = ++operationSeqRef.current;
        void runInspection(opSeq, bulkQueue[nextIdx], undefined, null);
      } else {
        onClose();
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to save garment.");
    } finally {
      submittingRef.current = false;
      setSaving(false);
    }
  };

  const canSave = Boolean(
    file && inspection && itemName.trim() && category && categoryConfirmed && !saving && !inspecting
  );

  const step1Done = Boolean(inspection);
  const step2Done = Boolean(inspection && category && categoryConfirmed);

  return (
    <div className="modal-backdrop" role="dialog" aria-modal="true" aria-labelledby="upload-modal-title">
      <div className="modal-card">
        <div className="modal-header">
          <div>
            <h2 id="upload-modal-title" className="modal-title">
              Add Garment for {ownerName}
            </h2>
            <p className="section-subtitle" style={{ marginTop: 4 }}>
              Upload one clothing photo (JPEG, PNG, or WebP). Stored privately with WARDIQ CIE LAB color extraction and CLIP garment screening.
            </p>
          </div>
          <button
            ref={closeBtnRef}
            type="button"
            className="btn btn-ghost btn-sm"
            onClick={onClose}
            disabled={saving}
            aria-label="Close"
          >
            <X size={18} />
          </button>
        </div>

        <div className="upload-steps" aria-label="Upload progress">
          <span className={`upload-step-pill ${step1Done ? "done" : "active"}`}>
            1. {inspecting ? "Checking photo…" : step1Done ? "Photo verified" : "Select & check photo"}
          </span>
          <span className={`upload-step-pill ${step2Done ? "done" : step1Done ? "active" : ""}`}>
            2. {step2Done ? "Category confirmed" : "Confirm category"}
          </span>
          <span className={`upload-step-pill ${saving ? "active" : ""}`}>
            3. {saving ? "Saving garment…" : "Save to wardrobe"}
          </span>
        </div>

        {suggestedHintCategory && (
          <div className="alert-info">
            <strong>Wardrobe gap tip:</strong> Uploading{" "}
            <strong>{categories.find((c) => c.id === suggestedHintCategory)?.label ?? suggestedHintCategory}</strong>{" "}
            will unlock new valid outfit combinations.
          </div>
        )}

        {error && (
          <div className="alert-error" role="alert">
            {error}
          </div>
        )}

        <form onSubmit={handleSubmit}>
          {(samples.length > 0 || samplesLoading) && (
            <div className="field-group">
              <span className="field-label">
                Sample-garment gallery (runs through the normal server-side CLIP check &amp; category confirmation)
              </span>
              {samplesLoading ? (
                <div style={{ fontSize: 12.5, color: "var(--ink-muted)" }}>Loading sample garments…</div>
              ) : (
                <div className="sample-gallery-grid" role="group" aria-label="Curated sample garments">
                  {samples.map((sample) => {
                    const isSelected = activeSampleId === sample.id;
                    const matchesHint = suggestedHintCategory === sample.suggested_category;
                    return (
                      <button
                        key={sample.id}
                        type="button"
                        className={`sample-card-btn ${isSelected ? "selected" : ""} ${
                          matchesHint ? "recommended-gap" : ""
                        }`}
                        disabled={saving}
                        aria-pressed={isSelected}
                        onClick={() => handleSelectSample(sample)}
                        title={sample.source_note}
                      >
                        <img src={sample.image_url} alt={sample.name} className="sample-card-thumb" />
                        <div className="sample-card-meta">
                          <div style={{ display: "flex", alignItems: "center", gap: 4, flexWrap: "wrap" }}>
                            <span className="badge badge-demo" style={{ fontSize: 10, padding: "1px 6px" }}>
                              Sample
                            </span>
                            {matchesHint && (
                              <span className="badge badge-wardiq" style={{ fontSize: 10, padding: "1px 6px" }}>
                                Fills gap
                              </span>
                            )}
                          </div>
                          <span className="sample-card-name">{sample.name}</span>
                          <span className="sample-card-hint">{sample.hint}</span>
                        </div>
                      </button>
                    );
                  })}
                </div>
              )}
            </div>
          )}

          <div className="field-group">
            <label className="field-label" htmlFor="garment-photo-input">
              Or upload your own clothing photo(s) — select multiple for a fast queue (up to 10)
            </label>
            <div className="upload-dropzone">
              <ImagePlus size={22} style={{ color: "var(--green-800)", marginBottom: 6 }} />
              <div style={{ fontWeight: 600, marginBottom: 6 }}>
                {bulkQueue.length > 1
                  ? `Queue: photo ${bulkIndex + 1} of ${bulkQueue.length} (${bulkSavedCount} saved) · ${file?.name ?? ""}`
                  : file
                  ? file.name
                  : "Select one or more garment photos (JPEG, PNG, or WebP · max 8 MB each)"}
              </div>
              <input
                ref={fileInputRef}
                id="garment-photo-input"
                type="file"
                multiple
                accept="image/jpeg,image/png,image/webp,.jpg,.jpeg,.png,.webp"
                onChange={handleFileChange}
                disabled={saving}
              />
            </div>
            {bulkQueue.length > 1 && (
              <div className="alert-info" style={{ marginTop: 8, display: "flex", justifyContent: "space-between", alignItems: "center", gap: 8 }}>
                <span>
                  <strong>Bulk Upload Queue:</strong> Confirming photo {bulkIndex + 1} of {bulkQueue.length} ({bulkSavedCount} saved).
                </span>
                {bulkIndex + 1 < bulkQueue.length && (
                  <button
                    type="button"
                    className="btn btn-sm"
                    disabled={saving}
                    onClick={() => {
                      const nextIdx = bulkIndex + 1;
                      setBulkIndex(nextIdx);
                      setSelectedTags([]);
                      setSelectedSeasonTags([]);
                      const opSeq = ++operationSeqRef.current;
                      void runInspection(opSeq, bulkQueue[nextIdx], undefined, null);
                    }}
                  >
                    Skip photo
                  </button>
                )}
              </div>
            )}
          </div>

          {previewUrl && (
            <div className="upload-preview-row">
              <div style={{ position: "relative", display: "inline-block", flexShrink: 0, lineHeight: 0 }}>
                <img src={previewUrl} alt="Selected garment preview" className="upload-preview-img" />
                {(() => {
                  const box = cropEditorOpen
                    ? draftCrop
                    : appliedCropBox ?? inspection?.color_analysis?.applied_bbox_norm ?? null;
                  if (!box) return null;
                  return (
                    <div
                      aria-label="Isolated garment colour region"
                      style={{
                        position: "absolute",
                        left: `${Math.round(box[0] * 100)}%`,
                        top: `${Math.round(box[1] * 100)}%`,
                        width: `${Math.round(box[2] * 100)}%`,
                        height: `${Math.round(box[3] * 100)}%`,
                        border: "2px solid var(--green-700, #1f6b47)",
                        borderRadius: 4,
                        boxShadow: "0 0 0 1px rgba(255,255,255,0.85)",
                        pointerEvents: "none",
                      }}
                    />
                  );
                })()}
              </div>
              <div>
                {inspecting ? (
                  <div style={{ fontWeight: 600, color: "var(--green-800)" }}>
                    Validating photo, isolating garment region, &amp; extracting CIE LAB palette…
                  </div>
                ) : inspection ? (
                  <>
                    <div style={{ display: "flex", alignItems: "center", gap: 6, marginBottom: 6 }}>
                      <CheckCircle2 size={16} style={{ color: "var(--green-700)" }} />
                      <strong style={{ fontSize: 13 }}>
                        Verified {inspection.format} · {inspection.width}×{inspection.height}px ·{" "}
                        {formatBytes(inspection.size_bytes)}
                      </strong>
                    </div>
                    <div className="palette-strip" style={{ marginBottom: 6 }}>
                      <span className="swatch-dots">
                        {inspection.color_palette.map((sw, idx) => (
                          <span
                            key={idx}
                            className="swatch-dot"
                            style={{ backgroundColor: sw.hex }}
                            title={`${sw.name} (${Math.round(sw.proportion * 100)}%)`}
                          />
                        ))}
                      </span>
                      <span className="color-label-text">
                        Dominant:{" "}
                        <strong>{colorOverrideName || inspection.dominant_color_name}</strong>
                        {colorOverrideName && " (manual override)"}
                        {!colorOverrideName &&
                          inspection.color_analysis?.secondary_colors &&
                          inspection.color_analysis.secondary_colors.length > 0 && (
                            <span style={{ color: "var(--ink-muted)", fontSize: 12 }}>
                              {" "}
                              · Accent:{" "}
                              {inspection.color_analysis.secondary_colors
                                .slice(0, 2)
                                .map((s) => s.name)
                                .join(", ")}
                            </span>
                          )}
                      </span>
                    </div>
                    <div style={{ display: "flex", flexWrap: "wrap", gap: 6 }}>
                      <span className="badge badge-wardiq">
                        {inspection.color_analysis?.region_method
                          ? `Region: ${inspection.color_analysis.region_method}`
                          : `Connected: ${inspection.color_extractor_version}`}
                      </span>
                      {inspection.garment_confidence != null && (
                        <span className="badge badge-wardiq">
                          Garment presence ({Math.round(inspection.garment_confidence * 100)}%)
                        </span>
                      )}
                    </div>
                    {inspection.color_analysis &&
                      inspection.color_analysis.detected_regions.length >= 2 && (
                        <div style={{ marginTop: 8 }}>
                          <div style={{ fontSize: 12, fontWeight: 600, marginBottom: 4 }}>
                            Multiple garments detected — choose which garment to colour-sample:
                          </div>
                          <div style={{ display: "flex", gap: 6, flexWrap: "wrap" }}>
                            {inspection.color_analysis.detected_regions.map((reg) => {
                              const active = !appliedCropBox && selectedRegionId === reg.id;
                              return (
                                <button
                                  key={reg.id}
                                  type="button"
                                  className={`tag-toggle ${active ? "selected" : ""}`}
                                  style={{ fontSize: 11.5, padding: "2px 8px" }}
                                  onClick={() => {
                                    setAppliedCropBox(null);
                                    setCropEditorOpen(false);
                                    setSelectedRegionId(reg.id);
                                    const opSeq = ++operationSeqRef.current;
                                    void runInspection(opSeq, file, itemName, activeSampleId, {
                                      selectedRegionId: reg.id,
                                      cropBox: null,
                                      preserveForm: true,
                                    });
                                  }}
                                >
                                  {reg.label}
                                </button>
                              );
                            })}
                          </div>
                        </div>
                      )}
                    <div style={{ display: "flex", gap: 8, flexWrap: "wrap", alignItems: "center", marginTop: 8 }}>
                      <button
                        type="button"
                        className="btn btn-sm"
                        style={{ fontSize: 11.5 }}
                        onClick={() => setCropEditorOpen((v) => !v)}
                      >
                        {cropEditorOpen ? "Hide crop region" : "Adjust colour region"}
                      </button>
                      <label style={{ display: "inline-flex", alignItems: "center", gap: 6, fontSize: 12 }}>
                        <span>Correct colour:</span>
                        <select
                          aria-label="Correct colour manually"
                          className="select-input"
                          style={{ padding: "3px 8px", fontSize: 12, width: "auto" }}
                          value={colorOverrideName}
                          onChange={(e) => setColorOverrideName(e.target.value)}
                        >
                          <option value="">Use extracted ({inspection.dominant_color_name})</option>
                          {effectiveColorPresets.map((preset) => (
                            <option key={preset.name} value={preset.name}>
                              {preset.name}
                            </option>
                          ))}
                        </select>
                      </label>
                    </div>
                    {cropEditorOpen && (
                      <div
                        style={{
                          marginTop: 8,
                          padding: 10,
                          borderRadius: 8,
                          background: "var(--surface-2, #f7f5f0)",
                          border: "1px solid var(--border-subtle)",
                          fontSize: 12,
                        }}
                      >
                        <div style={{ marginBottom: 6, color: "var(--ink-muted)" }}>
                          Adjust the rectangular region over the garment. Note: a rectangular crop can still include background in its corners.
                        </div>
                        <div style={{ display: "grid", gridTemplateColumns: "1fr 1fr", gap: 8 }}>
                          <label>
                            Left ({Math.round(draftCrop[0] * 100)}%)
                            <input
                              type="range"
                              min={0}
                              max={80}
                              value={Math.round(draftCrop[0] * 100)}
                              onChange={(e) => {
                                const x = Number(e.target.value) / 100;
                                setDraftCrop([x, draftCrop[1], Math.min(draftCrop[2], 1 - x), draftCrop[3]]);
                              }}
                              style={{ width: "100%" }}
                            />
                          </label>
                          <label>
                            Top ({Math.round(draftCrop[1] * 100)}%)
                            <input
                              type="range"
                              min={0}
                              max={80}
                              value={Math.round(draftCrop[1] * 100)}
                              onChange={(e) => {
                                const y = Number(e.target.value) / 100;
                                setDraftCrop([draftCrop[0], y, draftCrop[2], Math.min(draftCrop[3], 1 - y)]);
                              }}
                              style={{ width: "100%" }}
                            />
                          </label>
                          <label>
                            Width ({Math.round(draftCrop[2] * 100)}%)
                            <input
                              type="range"
                              min={10}
                              max={Math.round((1 - draftCrop[0]) * 100)}
                              value={Math.round(draftCrop[2] * 100)}
                              onChange={(e) =>
                                setDraftCrop([draftCrop[0], draftCrop[1], Number(e.target.value) / 100, draftCrop[3]])
                              }
                              style={{ width: "100%" }}
                            />
                          </label>
                          <label>
                            Height ({Math.round(draftCrop[3] * 100)}%)
                            <input
                              type="range"
                              min={10}
                              max={Math.round((1 - draftCrop[1]) * 100)}
                              value={Math.round(draftCrop[3] * 100)}
                              onChange={(e) =>
                                setDraftCrop([draftCrop[0], draftCrop[1], draftCrop[2], Number(e.target.value) / 100])
                              }
                              style={{ width: "100%" }}
                            />
                          </label>
                        </div>
                        <div style={{ display: "flex", gap: 6, marginTop: 8 }}>
                          <button
                            type="button"
                            className="btn btn-primary btn-sm"
                            onClick={() => {
                              setAppliedCropBox(draftCrop);
                              const opSeq = ++operationSeqRef.current;
                              void runInspection(opSeq, file, itemName, activeSampleId, {
                                selectedRegionId: null,
                                cropBox: draftCrop,
                                preserveForm: true,
                              });
                            }}
                          >
                            Apply crop region
                          </button>
                          <button
                            type="button"
                            className="btn btn-sm"
                            onClick={() => {
                              setAppliedCropBox(null);
                              setCropEditorOpen(false);
                              const opSeq = ++operationSeqRef.current;
                              void runInspection(opSeq, file, itemName, activeSampleId, {
                                selectedRegionId: null,
                                cropBox: null,
                                preserveForm: true,
                              });
                            }}
                          >
                            Reset to auto
                          </button>
                        </div>
                      </div>
                    )}
                    {inspection.color_analysis?.warnings &&
                      inspection.color_analysis.warnings.length > 0 && (
                        <div className="alert-info" role="status" style={{ marginTop: 8, padding: "6px 10px", fontSize: 12 }}>
                          {inspection.color_analysis.warnings.join(" ")}
                        </div>
                      )}
                    {inspection.duplicate_matches && inspection.duplicate_matches.length > 0 && (
                      <div className="alert-warning" role="status" style={{ marginTop: 8, padding: "8px 10px", fontSize: 12 }}>
                        <strong>Duplicate photo notice:</strong> Matches existing wardrobe item{" "}
                        <strong>{inspection.duplicate_matches[0].name}</strong>. You can still save this copy if intentional.
                      </div>
                    )}
                    {inspection.recognition_v2?.multi_garment_warning && (
                      <div className="alert-warning" role="status" style={{ marginTop: 8, padding: "8px 10px", fontSize: 12 }}>
                        <strong>Multiple garments possible:</strong> {inspection.recognition_v2.note}
                      </div>
                    )}
                    {inspection.recognition_v2 && inspection.recognition_v2.suggested_category ? (
                      <div style={{ marginTop: 8, fontSize: 12, color: "var(--green-900)" }}>
                        <Sparkles size={13} style={{ verticalAlign: "text-bottom" }} />{" "}
                        <strong>Identity suggestion ({inspection.recognition_v2.confidence_band} band):</strong>{" "}
                        {inspection.recognition_v2.suggested_subcategory_label ?? inspection.recognition_v2.suggested_category}{" "}
                        <span style={{ color: "var(--ink-muted)" }}>
                          ({categories.find((c) => c.id === inspection.recognition_v2?.suggested_category)?.label ?? inspection.recognition_v2.suggested_category} · {inspection.recognition_v2.model_version})
                        </span>
                        {inspection.recognition_v2.alternatives.length > 0 && (
                          <div style={{ display: "flex", gap: 6, flexWrap: "wrap", marginTop: 6 }}>
                            {inspection.recognition_v2.alternatives.map((alt) => (
                              <button
                                key={alt.subcategory}
                                type="button"
                                className={`tag-toggle ${subcategory === alt.subcategory && category === alt.category ? "selected" : ""}`}
                                style={{ fontSize: 11, padding: "2px 8px" }}
                                onClick={() => {
                                  setCategory(alt.category);
                                  setSubcategory(alt.subcategory);
                                  setCategoryConfirmed(true);
                                }}
                              >
                                {alt.subcategory_label}
                              </button>
                            ))}
                          </div>
                        )}
                      </div>
                    ) : inspection.suggested_category ? (
                      <div style={{ marginTop: 8, fontSize: 12, color: "var(--green-800)" }}>
                        <Sparkles size={13} style={{ verticalAlign: "text-bottom" }} /> Model suggestion:{" "}
                        <strong>{inspection.suggested_category}</strong> — confirm or override below.
                      </div>
                    ) : (
                      <div style={{ marginTop: 8, fontSize: 12, color: "var(--ink-muted)" }}>
                        Manual categorization active — confirm the editable Category below before saving.
                      </div>
                    )}
                  </>
                ) : (
                  <div style={{ fontSize: 12.5, color: "var(--rose-ink)", fontWeight: 600 }}>
                    {error || "Photo check failed. Choose a clear photo of one clothing item."}
                  </div>
                )}
              </div>
            </div>
          )}

          <div className="field-group">
            <label className="field-label" htmlFor="garment-name-input">
              Item name
            </label>
            <input
              id="garment-name-input"
              type="text"
              className="text-input"
              maxLength={80}
              placeholder="e.g. Camel Tailored Wool Coat"
              value={itemName}
              onChange={(e) => setItemName(e.target.value)}
            />
          </div>

          <div className="field-group">
            <label className="field-label" htmlFor="garment-category">
              Category
            </label>
            <select
              id="garment-category"
              className="select-input"
              value={category}
              onChange={(e) => {
                const nextCat = e.target.value;
                setCategory(nextCat);
                setCategoryConfirmed(Boolean(nextCat));
                if (subcategory && subcategories.length > 0) {
                  const match = subcategories.find((s) => s.id === subcategory);
                  if (match && match.category !== nextCat) {
                    setSubcategory("");
                  }
                }
              }}
              required
            >
              <option value="">Select category to confirm…</option>
              <optgroup label="Core outfit template categories">
                {categories
                  .filter((c) => c.template_active)
                  .map((c) => (
                    <option key={c.id} value={c.id}>
                      {c.label} — {c.description}
                    </option>
                  ))}
              </optgroup>
              <optgroup label="Additional WARDIQ taxonomy categories">
                {categories
                  .filter((c) => !c.template_active)
                  .map((c) => (
                    <option key={c.id} value={c.id}>
                      {c.label} — {c.description}
                    </option>
                  ))}
              </optgroup>
            </select>

            {category && (
              <label
                style={{
                  display: "flex",
                  alignItems: "center",
                  gap: 8,
                  marginTop: 4,
                  fontSize: 12.5,
                  color: "var(--green-900)",
                  fontWeight: 600,
                }}
              >
                <input
                  type="checkbox"
                  checked={categoryConfirmed}
                  onChange={(e) => setCategoryConfirmed(e.target.checked)}
                />
                Confirm category &quot;{categories.find((c) => c.id === category)?.label ?? category}&quot; before saving
              </label>
            )}
          </div>

          {category && subcategories.some((s) => s.category === category) && (
            <div className="field-group">
              <label className="field-label" htmlFor="garment-subcategory">
                Garment type / subcategory (optional — distinguishes hoodie, shirt, T-shirt, etc.)
              </label>
              <select
                id="garment-subcategory"
                className="select-input"
                value={subcategory}
                onChange={(e) => setSubcategory(e.target.value)}
              >
                <option value="">Unspecified subcategory</option>
                {subcategories
                  .filter((s) => s.category === category)
                  .map((s) => (
                    <option key={s.id} value={s.id}>
                      {s.label}
                    </option>
                  ))}
              </select>
            </div>
          )}

          <div className="field-group">
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
              <span className="field-label">
                Optional context tags (used by WARDIQ M4 ContextScorer; leave unselected for null / no evidence)
              </span>
              {inspection &&
                ((inspection.suggested_style_tags && inspection.suggested_style_tags.length > 0) ||
                  (inspection.suggested_season_tags && inspection.suggested_season_tags.length > 0)) && (
                  <button
                    type="button"
                    className="btn btn-sm"
                    onClick={() => {
                      if (inspection.suggested_style_tags) {
                        setSelectedTags(inspection.suggested_style_tags.filter((t) => styleTags.includes(t)));
                      }
                      if (inspection.suggested_season_tags) {
                        setSelectedSeasonTags(inspection.suggested_season_tags);
                      }
                      if (inspection.suggested_name && !activeSampleId) {
                        setItemName(inspection.suggested_name);
                      }
                    }}
                  >
                    <Sparkles size={12} /> Apply suggested tags
                  </button>
                )}
            </div>
            <div className="tag-toggle-grid">
              {styleTags.map((tag) => {
                const selected = selectedTags.includes(tag);
                return (
                  <button
                    key={tag}
                    type="button"
                    className={`tag-toggle ${selected ? "selected" : ""}`}
                    aria-pressed={selected}
                    onClick={() => toggleTag(tag)}
                  >
                    {tag.replace("_", " ")}
                  </button>
                );
              })}
            </div>
          </div>

          <div className="field-group">
            <span className="field-label">
              Optional season / weather tags (used by Today&apos;s Outfit &amp; Trip Planner)
            </span>
            <div className="tag-toggle-grid">
              {(weatherConditions.length > 0 ? weatherConditions : DEFAULT_SEASONS).map((w) => {
                const selected = selectedSeasonTags.includes(w.id);
                return (
                  <button
                    key={w.id}
                    type="button"
                    className={`tag-toggle ${selected ? "selected" : ""}`}
                    aria-pressed={selected}
                    onClick={() =>
                      setSelectedSeasonTags((prev) =>
                        prev.includes(w.id) ? prev.filter((x) => x !== w.id) : [...prev, w.id]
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
            <button type="button" className="btn" onClick={onClose} disabled={saving}>
              Cancel
            </button>
            <button type="submit" className="btn btn-primary" disabled={!canSave}>
              {saving ? "Saving garment…" : "Save to wardrobe"}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
