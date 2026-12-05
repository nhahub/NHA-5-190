import { useEffect, useRef } from "react";
import { RotateCcw, X } from "lucide-react";

interface ResetDemoModalProps {
  open: boolean;
  templateName: string;
  busy: boolean;
  onCancel: () => void;
  onConfirm: () => void;
}

export function ResetDemoModal({
  open,
  templateName,
  busy,
  onCancel,
  onConfirm,
}: ResetDemoModalProps) {
  const closeBtnRef = useRef<HTMLButtonElement | null>(null);

  useEffect(() => {
    if (!open) return;
    const prev = document.activeElement as HTMLElement | null;
    closeBtnRef.current?.focus();
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape" && !busy) onCancel();
    };
    window.addEventListener("keydown", onKeyDown);
    return () => {
      window.removeEventListener("keydown", onKeyDown);
      prev?.focus();
    };
  }, [open, busy, onCancel]);

  if (!open) return null;

  return (
    <div className="modal-backdrop" role="dialog" aria-modal="true" aria-labelledby="reset-modal-title">
      <div className="modal-card" style={{ maxWidth: 460 }}>
        <div className="modal-header">
          <div>
            <h2 id="reset-modal-title" className="modal-title">
              Reset this demo session?
            </h2>
          </div>
          <button
            ref={closeBtnRef}
            type="button"
            className="btn btn-ghost btn-sm"
            onClick={onCancel}
            disabled={busy}
            aria-label="Close"
          >
            <X size={18} />
          </button>
        </div>

        <p style={{ margin: "0 0 12px", color: "var(--ink-secondary)" }}>
          This restores your temporary <strong>{templateName}</strong> demo copy back to its seeded sample
          wardrobe, photos, and baseline feedback.
        </p>
        <p style={{ margin: 0, fontSize: 12.5, color: "var(--ink-muted)" }}>
          Registered user accounts and other visitors&apos; demo sessions are completely unaffected.
        </p>

        <div className="modal-footer">
          <button type="button" className="btn" onClick={onCancel} disabled={busy}>
            Cancel
          </button>
          <button type="button" className="btn btn-danger" onClick={onConfirm} disabled={busy}>
            <RotateCcw size={15} />
            {busy ? "Resetting…" : "Reset my demo"}
          </button>
        </div>
      </div>
    </div>
  );
}
