import { useEffect, useState } from "react";
import { AlertTriangle, Bookmark, Pencil, Trash2, X } from "lucide-react";
import { api } from "../api";
import type { CategoryMeta, OccasionMeta, SavedOutfitRecord } from "../types";

interface SavedOutfitsViewProps {
  savedOutfits: SavedOutfitRecord[];
  categories: CategoryMeta[];
  occasions: OccasionMeta[];
  loading: boolean;
  onChanged: (toastMessage: string) => void;
  onGoRecommendations: () => void;
}

export function SavedOutfitsView({
  savedOutfits,
  categories,
  occasions,
  loading,
  onChanged,
  onGoRecommendations,
}: SavedOutfitsViewProps) {
  const [editing, setEditing] = useState<SavedOutfitRecord | null>(null);
  const [editName, setEditName] = useState("");
  const [editNotes, setEditNotes] = useState("");
  const [saving, setSaving] = useState(false);
  const [deletingId, setDeletingId] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);

  useEffect(() => {
    if (!editing) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape" && !saving) setEditing(null);
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [editing, saving]);

  const catLabels = Object.fromEntries(categories.map((c) => [c.id, c.label]));
  const occLabels = Object.fromEntries(occasions.map((o) => [o.id, o.label]));

  const startEdit = (record: SavedOutfitRecord) => {
    setActionError(null);
    setEditing(record);
    setEditName(record.name);
    setEditNotes(record.notes);
  };

  const handleSaveEdit = async (event: React.FormEvent) => {
    event.preventDefault();
    if (!editing || !editName.trim()) return;
    setSaving(true);
    setActionError(null);
    try {
      await api.updateSavedOutfit(editing.id, { name: editName.trim(), notes: editNotes.trim() });
      setEditing(null);
      onChanged(`Updated saved outfit "${editName.trim()}"`);
    } catch (err) {
      setActionError(err instanceof Error ? err.message : "Could not update saved outfit.");
    } finally {
      setSaving(false);
    }
  };

  const handleDelete = async (record: SavedOutfitRecord) => {
    setDeletingId(record.id);
    setActionError(null);
    try {
      await api.deleteSavedOutfit(record.id);
      onChanged(`Removed "${record.name}" from saved outfits`);
    } catch (err) {
      setActionError(err instanceof Error ? err.message : "Could not remove saved outfit.");
    } finally {
      setDeletingId(null);
    }
  };

  return (
    <section aria-label="Saved outfits">
      <div className="section-header">
        <div>
          <h1 className="editorial-title">Saved Outfits</h1>
          <p className="section-subtitle">
            Bookmark favorite combinations from Recommendations. If a garment is later removed from your wardrobe, missing items are flagged cleanly.
          </p>
        </div>
        <button type="button" className="btn" onClick={onGoRecommendations}>
          Browse recommendations
        </button>
      </div>

      {actionError && (
        <div className="alert-error" role="alert">
          {actionError}
        </div>
      )}

      {loading ? (
        <div className="state-card">Loading saved outfits…</div>
      ) : savedOutfits.length === 0 ? (
        <div className="state-card">
          <Bookmark size={28} style={{ color: "var(--green-800)", marginBottom: 8 }} />
          <h3 className="state-title">No saved outfits yet</h3>
          <p style={{ margin: "0 0 16px" }}>
            Click <strong>Save</strong> on any ranked outfit in Recommendations to keep it here with your notes.
          </p>
          <button type="button" className="btn btn-primary" onClick={onGoRecommendations}>
            Go to Recommendations
          </button>
        </div>
      ) : (
        <div className="outfit-stack">
          {savedOutfits.map((saved) => {
            const finalScore =
              typeof saved.score_snapshot?.final === "number"
                ? `${Math.round(saved.score_snapshot.final * 100)}%`
                : null;
            return (
              <article key={saved.id} className="outfit-card">
                <div className="outfit-card-head">
                  <div className="outfit-rank-group">
                    <strong style={{ fontSize: 17, color: "var(--green-900)" }}>{saved.name}</strong>
                    <span className="badge badge-wardiq">{occLabels[saved.occasion] ?? saved.occasion}</span>
                    <span className="outfit-id-code">{saved.outfit_id}</span>
                  </div>
                  <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
                    {finalScore && (
                      <span className="badge badge-demo tabular">Saved score: {finalScore}</span>
                    )}
                    <button type="button" className="btn btn-sm" onClick={() => startEdit(saved)}>
                      <Pencil size={13} />
                      Edit
                    </button>
                    <button
                      type="button"
                      className="btn btn-ghost btn-sm"
                      disabled={deletingId === saved.id}
                      onClick={() => handleDelete(saved)}
                    >
                      <Trash2 size={14} />
                      {deletingId === saved.id ? "Removing…" : "Remove"}
                    </button>
                  </div>
                </div>

                {saved.has_missing_items && (
                  <div className="alert-warning" style={{ display: "flex", alignItems: "center", gap: 8 }}>
                    <AlertTriangle size={15} style={{ flexShrink: 0 }} />
                    <span>
                      Referenced garment removed from wardrobe:{" "}
                      <strong>{saved.missing_item_names.join(", ")}</strong>. You can keep this record for
                      reference or remove it.
                    </span>
                  </div>
                )}

                <div className="outfit-pieces-grid">
                  {saved.pieces.map((piece) => (
                    <div key={`${saved.id}-${piece.id}`} className="piece-tile">
                      <div className="piece-photo-wrap">
                        {piece.photo_url && !piece.missing_from_wardrobe ? (
                          <img src={piece.photo_url} alt={piece.name} className="piece-photo" loading="lazy" />
                        ) : (
                          <span style={{ fontSize: 12, color: "var(--ink-muted)", padding: 12, textAlign: "center" }}>
                            Garment removed
                          </span>
                        )}
                      </div>
                      <div className="piece-meta">
                        <div className="piece-cat">
                          {catLabels[piece.category] ?? piece.category} · {piece.dominant_color_name}
                        </div>
                        <div className="piece-name">{piece.name}</div>
                      </div>
                    </div>
                  ))}
                </div>

                {saved.notes && (
                  <p style={{ margin: 0, fontSize: 13, color: "var(--ink-secondary)" }}>
                    <strong>Note:</strong> {saved.notes}
                  </p>
                )}
              </article>
            );
          })}
        </div>
      )}

      {editing && (
        <div className="modal-backdrop" role="dialog" aria-modal="true" aria-labelledby="edit-saved-title">
          <div className="modal-card" style={{ maxWidth: 460 }}>
            <div className="modal-header">
              <h2 id="edit-saved-title" className="modal-title">
                Edit Saved Outfit
              </h2>
              <button
                type="button"
                className="btn btn-ghost btn-sm"
                onClick={() => setEditing(null)}
                aria-label="Close"
              >
                <X size={18} />
              </button>
            </div>
            <form onSubmit={handleSaveEdit}>
              <div className="field-group">
                <label className="field-label" htmlFor="saved-outfit-name">
                  Outfit title
                </label>
                <input
                  id="saved-outfit-name"
                  type="text"
                  className="text-input"
                  maxLength={100}
                  value={editName}
                  onChange={(e) => setEditName(e.target.value)}
                  required
                />
              </div>
              <div className="field-group">
                <label className="field-label" htmlFor="saved-outfit-notes">
                  Notes
                </label>
                <textarea
                  id="saved-outfit-notes"
                  className="text-input"
                  rows={3}
                  maxLength={300}
                  placeholder="Optional styling notes (e.g. client presentation, autumn layering)…"
                  value={editNotes}
                  onChange={(e) => setEditNotes(e.target.value)}
                />
              </div>
              <div className="modal-footer">
                <button type="button" className="btn" onClick={() => setEditing(null)} disabled={saving}>
                  Cancel
                </button>
                <button type="submit" className="btn btn-primary" disabled={saving}>
                  {saving ? "Saving…" : "Save changes"}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </section>
  );
}
