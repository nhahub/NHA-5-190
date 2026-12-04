import { useCallback, useEffect, useRef, useState } from "react";
import {
  Activity,
  Bookmark,
  Layers,
  LogOut,
  Plus,
  RotateCcw,
  Settings,
  Shield,
  Shirt,
  Sparkles,
} from "lucide-react";
import { ApiError, api, setAuthInvalidHandler, setCsrfToken } from "./api";
import { AccountSettingsView } from "./components/AccountSettingsView";
import { AdminView } from "./components/AdminView";
import { AuthView } from "./components/AuthView";
import { ProjectStatusView } from "./components/ProjectStatusView";
import {
  RecommendationsView,
  type RankMovementSummary,
} from "./components/RecommendationsView";
import { ResetDemoModal } from "./components/ResetDemoModal";
import { SavedOutfitsView } from "./components/SavedOutfitsView";
import { UploadGarmentModal } from "./components/UploadGarmentModal";
import { WardrobeView } from "./components/WardrobeView";
import type {
  ActiveTab,
  AuthSessionResponse,
  GarmentItem,
  MetadataResponse,
  ProjectStatusResponse,
  RankedOutfitResponse,
  RecommendationResponse,
  SavedOutfitRecord,
  UserPublic,
} from "./types";

export function App() {
  const [metadata, setMetadata] = useState<MetadataResponse | null>(null);
  const [user, setUser] = useState<UserPublic | null>(null);
  const [activeTab, setActiveTab] = useState<ActiveTab>("recommendations");
  const [occasion, setOccasion] = useState<string>("smart_casual");

  const [items, setItems] = useState<GarmentItem[]>([]);
  const [recommendations, setRecommendations] = useState<RecommendationResponse | null>(null);
  const [savedOutfits, setSavedOutfits] = useState<SavedOutfitRecord[]>([]);
  const [projectStatus, setProjectStatus] = useState<ProjectStatusResponse | null>(null);

  const [bootLoading, setBootLoading] = useState(true);
  const [bootError, setBootError] = useState<string | null>(null);
  const [authBanner, setAuthBanner] = useState<{ kind: "warning" | "error" | "info"; text: string } | null>(
    null
  );

  const [workspaceLoading, setWorkspaceLoading] = useState(false);
  const [workspaceError, setWorkspaceError] = useState<string | null>(null);
  const [submittingOutfitId, setSubmittingOutfitId] = useState<string | null>(null);
  const [savingOutfitId, setSavingOutfitId] = useState<string | null>(null);
  const [movement, setMovement] = useState<RankMovementSummary | null>(null);

  const [uploadOpen, setUploadOpen] = useState(false);
  const [uploadHintCategory, setUploadHintCategory] = useState<string | null>(null);
  const [resetOpen, setResetOpen] = useState(false);
  const [resetting, setResetting] = useState(false);
  const [switchingDemo, setSwitchingDemo] = useState(false);

  const [toast, setToast] = useState<string | null>(null);
  const toastTimerRef = useRef<number | null>(null);

  const showToast = useCallback((message: string) => {
    setToast(message);
    if (toastTimerRef.current) window.clearTimeout(toastTimerRef.current);
    toastTimerRef.current = window.setTimeout(() => setToast(null), 3800);
  }, []);

  const clearSignedInState = useCallback(() => {
    setCsrfToken(null);
    setUser(null);
    setItems([]);
    setRecommendations(null);
    setSavedOutfits([]);
    setProjectStatus(null);
    setMovement(null);
    setActiveTab("recommendations");
  }, []);

  useEffect(() => {
    setAuthInvalidHandler((reason, authCode) => {
      clearSignedInState();
      setAuthBanner({
        kind: authCode === "account_disabled" ? "error" : "warning",
        text: reason,
      });
    });
    return () => setAuthInvalidHandler(null);
  }, [clearSignedInState]);

  const refreshWorkspace = useCallback(async (selectedOccasion: string) => {
    setWorkspaceLoading(true);
    setWorkspaceError(null);
    try {
      const [meRes, nextItems, nextRecs, nextSaved, nextStatus] = await Promise.all([
        api.getMe(),
        api.getItems(),
        api.getRecommendations(selectedOccasion),
        api.getSavedOutfits(),
        api.getProjectStatus(),
      ]);
      setCsrfToken(meRes.csrf_token);
      setUser(meRes.user);
      setItems(nextItems);
      setRecommendations(nextRecs);
      setSavedOutfits(nextSaved);
      setProjectStatus(nextStatus);
    } catch (err) {
      setWorkspaceError(
        err instanceof Error ? err.message : "Could not load workspace data from the local server."
      );
    } finally {
      setWorkspaceLoading(false);
    }
  }, []);

  // Bootstrap metadata and check existing HttpOnly session
  useEffect(() => {
    let cancelled = false;
    async function boot() {
      setBootLoading(true);
      setBootError(null);
      try {
        const meta = await api.getMetadata();
        if (cancelled) return;
        setMetadata(meta);

        try {
          const session = await api.getMe();
          if (cancelled) return;
          setCsrfToken(session.csrf_token);
          setUser(session.user);
          setOccasion(session.user.default_occasion);
          await refreshWorkspace(session.user.default_occasion);
        } catch (err) {
          if (cancelled) return;
          if (err instanceof ApiError && err.authCode === "account_disabled") {
            setAuthBanner({ kind: "error", text: err.message });
          } else if (err instanceof ApiError && err.authCode === "session_expired") {
            setAuthBanner({ kind: "warning", text: err.message });
          }
          clearSignedInState();
        }
      } catch (err) {
        if (!cancelled) {
          setBootError(
            err instanceof Error
              ? err.message
              : "Could not reach the WARDIQ Studio FastAPI backend on localhost:8000."
          );
        }
      } finally {
        if (!cancelled) setBootLoading(false);
      }
    }
    boot();
    return () => {
      cancelled = true;
    };
  }, [clearSignedInState, refreshWorkspace]);

  const handleAuthenticated = async (session: AuthSessionResponse, toastMessage: string) => {
    setAuthBanner(null);
    setCsrfToken(session.csrf_token);
    setUser(session.user);
    setOccasion(session.user.default_occasion);
    setActiveTab("recommendations");
    await refreshWorkspace(session.user.default_occasion);
    showToast(toastMessage);
  };

  const handleLogout = async () => {
    try {
      await api.logout();
    } catch {
      // Clear client state regardless
    }
    clearSignedInState();
    setAuthBanner({ kind: "info", text: "You have signed out cleanly." });
  };

  const handleChangeOccasion = async (nextOccasion: string) => {
    setOccasion(nextOccasion);
    setMovement(null);
    await refreshWorkspace(nextOccasion);
  };

  const handleFeedback = async (outfitId: string, action: "like" | "dislike" | "clear") => {
    if (!recommendations) return;
    const previousRanks: Record<string, number> = {};
    for (const outfit of recommendations.outfits) {
      previousRanks[outfit.outfit_id] = outfit.rank;
    }
    const oldRank = previousRanks[outfitId];

    setSubmittingOutfitId(outfitId);
    setWorkspaceError(null);
    try {
      await api.submitFeedback(outfitId, action);
      const [meRes, nextRecs] = await Promise.all([
        api.getMe(),
        api.getRecommendations(occasion),
      ]);
      setUser(meRes.user);
      setRecommendations(nextRecs);

      const updatedOutfit = nextRecs.outfits.find((o) => o.outfit_id === outfitId);
      const newRank = updatedOutfit?.rank;
      let headline = "Rankings refreshed after your feedback.";
      if (oldRank !== undefined && newRank !== undefined) {
        const verb = action === "like" ? "Liking" : action === "dislike" ? "Disliking" : "Clearing feedback on";
        if (newRank < oldRank) {
          headline = `${verb} Outfit #${oldRank} moved it UP ${oldRank - newRank} spot${
            oldRank - newRank === 1 ? "" : "s"
          } to #${newRank}.`;
        } else if (newRank > oldRank) {
          headline = `${verb} Outfit #${oldRank} moved it DOWN ${newRank - oldRank} spot${
            newRank - oldRank === 1 ? "" : "s"
          } to #${newRank}.`;
        } else {
          headline = `${verb} Outfit #${oldRank} updated its preference score (rank stayed at #${newRank}).`;
        }
      } else if (oldRank !== undefined && newRank === undefined) {
        headline = `Disliking Outfit #${oldRank} pushed it outside the top ${nextRecs.returned_count} outfits.`;
      }

      setMovement({
        triggeredOutfitId: outfitId,
        action,
        previousRanks,
        headline,
      });
    } catch (err) {
      setWorkspaceError(err instanceof Error ? err.message : "Could not record feedback.");
    } finally {
      setSubmittingOutfitId(null);
    }
  };

  const handleToggleSaveOutfit = async (outfit: RankedOutfitResponse) => {
    setSavingOutfitId(outfit.outfit_id);
    setWorkspaceError(null);
    try {
      if (outfit.is_saved && outfit.saved_outfit_record_id) {
        await api.deleteSavedOutfit(outfit.saved_outfit_record_id);
        await refreshWorkspace(occasion);
        showToast("Removed outfit from Saved Outfits.");
      } else {
        await api.saveOutfit({ outfit_id: outfit.outfit_id, occasion });
        await refreshWorkspace(occasion);
        showToast("Saved outfit to your collection.");
      }
    } catch (err) {
      setWorkspaceError(err instanceof Error ? err.message : "Could not update saved outfit.");
    } finally {
      setSavingOutfitId(null);
    }
  };

  const handleSwitchDemoTemplate = async (templateId: string) => {
    setSwitchingDemo(true);
    setMovement(null);
    try {
      const updated = await api.switchDemoTemplate(templateId);
      setUser(updated);
      setOccasion(updated.default_occasion);
      await refreshWorkspace(updated.default_occasion);
      showToast(`Switched temporary demo copy to ${updated.name}.`);
    } catch (err) {
      setWorkspaceError(err instanceof Error ? err.message : "Could not switch demo template.");
    } finally {
      setSwitchingDemo(false);
    }
  };

  const handleResetDemo = async () => {
    setResetting(true);
    try {
      const updated = await api.resetMyDemo();
      setUser(updated);
      setOccasion(updated.default_occasion);
      setMovement(null);
      await refreshWorkspace(updated.default_occasion);
      setResetOpen(false);
      showToast("Your temporary demo session has been restored.");
    } catch (err) {
      setWorkspaceError(err instanceof Error ? err.message : "Could not reset demo session.");
    } finally {
      setResetting(false);
    }
  };

  const handleOpenUpload = (hintCategory?: string | null) => {
    setUploadHintCategory(hintCategory ?? null);
    setUploadOpen(true);
  };

  const handleItemSaved = async (saved: GarmentItem) => {
    setMovement(null);
    await refreshWorkspace(occasion);
    showToast(`Added "${saved.name}" (${saved.dominant_color_name}) to your wardrobe`);
  };

  const handleWardrobeChanged = async (message: string) => {
    setMovement(null);
    await refreshWorkspace(occasion);
    showToast(message);
  };

  if (bootLoading) {
    return (
      <div className="auth-shell">
        <div className="state-card" style={{ maxWidth: 420, width: "100%" }}>
          Starting WARDIQ Studio…
        </div>
      </div>
    );
  }

  if (bootError || !metadata) {
    return (
      <div className="auth-shell">
        <div className="state-card" style={{ maxWidth: 480, width: "100%" }}>
          <h2 className="state-title">Backend connection unavailable</h2>
          <p style={{ margin: "0 0 16px" }}>{bootError}</p>
          <button type="button" className="btn btn-primary" onClick={() => window.location.reload()}>
            Retry connection
          </button>
        </div>
      </div>
    );
  }

  if (!user) {
    return (
      <AuthView
        metadata={metadata}
        bannerNotice={authBanner}
        onAuthenticated={handleAuthenticated}
      />
    );
  }

  const isDemo = user.account_kind === "demo";
  const isAdmin = user.role === "admin" && user.account_kind === "registered";
  const currentTemplate = metadata.demo_templates.find((t) => t.id === user.demo_template_id);

  return (
    <div>
      <header className="studio-header">
        <div className="header-inner">
          <div className="brand-block">
            <span className="brand-mark">WARDIQ</span>
            <span className="brand-sub">Studio</span>
          </div>

          <nav className="nav-tabs" aria-label="Studio navigation">
            <button
              type="button"
              className={`nav-tab ${activeTab === "recommendations" ? "active" : ""}`}
              onClick={() => setActiveTab("recommendations")}
            >
              <Layers size={14} />
              Recommendations
            </button>
            <button
              type="button"
              className={`nav-tab ${activeTab === "wardrobe" ? "active" : ""}`}
              onClick={() => setActiveTab("wardrobe")}
            >
              <Shirt size={14} />
              Wardrobe <span className="tabular">({user.wardrobe_count})</span>
            </button>
            <button
              type="button"
              className={`nav-tab ${activeTab === "saved" ? "active" : ""}`}
              onClick={() => setActiveTab("saved")}
            >
              <Bookmark size={14} />
              Saved <span className="tabular">({user.saved_outfit_count})</span>
            </button>
            <button
              type="button"
              className={`nav-tab ${activeTab === "settings" ? "active" : ""}`}
              onClick={() => setActiveTab("settings")}
            >
              <Settings size={14} />
              Settings
            </button>
            {!isAdmin && (
              <button
                type="button"
                className={`nav-tab ${activeTab === "status" ? "active" : ""}`}
                onClick={() => setActiveTab("status")}
              >
                <Activity size={14} />
                Pipeline
              </button>
            )}
            {isAdmin && (
              <button
                type="button"
                className={`nav-tab ${activeTab === "admin" ? "active" : ""}`}
                onClick={() => setActiveTab("admin")}
              >
                <Shield size={14} />
                Admin
              </button>
            )}
          </nav>

          <div className="header-actions">
            <button
              type="button"
              className="btn btn-primary btn-sm"
              onClick={() => handleOpenUpload(null)}
            >
              <Plus size={14} />
              Upload photo
            </button>

            <div className="user-pill" title={user.email}>
              <span>{user.name}</span>
              <span className={`badge ${isAdmin ? "badge-demo" : isDemo ? "badge-waiting" : "badge-wardiq"}`}>
                {isAdmin ? "Admin" : isDemo ? "Demo" : "Member"}
              </span>
            </div>

            <button
              type="button"
              className="btn btn-sm"
              onClick={handleLogout}
              title="Sign out"
            >
              <LogOut size={14} />
              Sign out
            </button>
          </div>
        </div>
      </header>

      {/* Isolated Temporary Demo Ribbon */}
      {isDemo && (
        <div className="demo-banner" role="region" aria-label="Temporary demo session controls">
          <div className="demo-banner-inner">
            <div style={{ display: "flex", alignItems: "center", gap: 8, flexWrap: "wrap" }}>
              <Sparkles size={15} />
              <strong>Isolated Demo Session</strong>
              <span>— edits &amp; uploads stay private to this temporary copy.</span>
              <div style={{ display: "inline-flex", gap: 6, marginLeft: 4 }}>
                {metadata.demo_templates.map((tpl) => (
                  <button
                    key={tpl.id}
                    type="button"
                    className={`btn btn-sm ${user.demo_template_id === tpl.id ? "btn-primary" : ""}`}
                    disabled={switchingDemo}
                    onClick={() => handleSwitchDemoTemplate(tpl.id)}
                  >
                    {tpl.name}
                  </button>
                ))}
              </div>
            </div>

            <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
              <button type="button" className="btn btn-sm" onClick={() => setResetOpen(true)}>
                <RotateCcw size={13} />
                Reset demo
              </button>
              <button type="button" className="btn btn-primary btn-sm" onClick={handleLogout}>
                Create free account
              </button>
            </div>
          </div>
        </div>
      )}

      <main className="studio-main">
        {activeTab === "recommendations" && (
          <RecommendationsView
            ownerName={user.name}
            occasion={occasion}
            occasions={metadata.occasions}
            categories={metadata.categories}
            data={recommendations}
            loading={workspaceLoading}
            error={workspaceError}
            submittingOutfitId={submittingOutfitId}
            savingOutfitId={savingOutfitId}
            movement={movement}
            onChangeOccasion={handleChangeOccasion}
            onFeedback={handleFeedback}
            onToggleSaveOutfit={handleToggleSaveOutfit}
            onOpenUpload={handleOpenUpload}
          />
        )}

        {activeTab === "wardrobe" && (
          <WardrobeView
            ownerName={user.name}
            items={items}
            categories={metadata.categories}
            styleTags={metadata.style_tags}
            loading={workspaceLoading}
            error={workspaceError}
            onOpenUpload={handleOpenUpload}
            onChanged={handleWardrobeChanged}
          />
        )}

        {activeTab === "saved" && (
          <SavedOutfitsView
            savedOutfits={savedOutfits}
            categories={metadata.categories}
            occasions={metadata.occasions}
            loading={workspaceLoading}
            onChanged={handleWardrobeChanged}
            onGoRecommendations={() => setActiveTab("recommendations")}
          />
        )}

        {activeTab === "settings" && (
          <AccountSettingsView
            user={user}
            metadata={metadata}
            onUserUpdated={(updated, msg) => {
              setUser(updated);
              setOccasion(updated.default_occasion);
              showToast(msg);
            }}
            onAccountDeleted={() => {
              clearSignedInState();
              setAuthBanner({
                kind: "info",
                text: "Your account, wardrobe items, and uploaded photos have been permanently deleted.",
              });
            }}
            onExitDemoToRegister={handleLogout}
          />
        )}

        {activeTab === "status" && !isAdmin && (
          <ProjectStatusView
            status={projectStatus}
            loading={workspaceLoading}
            error={workspaceError}
          />
        )}

        {activeTab === "admin" && isAdmin && (
          <AdminView currentAdminId={user.id} categories={metadata.categories} />
        )}
      </main>

      <UploadGarmentModal
        open={uploadOpen}
        ownerName={user.name}
        categories={metadata.categories}
        styleTags={metadata.style_tags}
        suggestedHintCategory={uploadHintCategory}
        onClose={() => setUploadOpen(false)}
        onSaved={handleItemSaved}
      />

      <ResetDemoModal
        open={resetOpen}
        templateName={currentTemplate?.name ?? "Demo"}
        busy={resetting}
        onCancel={() => setResetOpen(false)}
        onConfirm={handleResetDemo}
      />

      {toast && (
        <div className="toast" role="status" aria-live="polite">
          {toast}
        </div>
      )}
    </div>
  );
}
