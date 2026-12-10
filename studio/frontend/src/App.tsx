import { useCallback, useEffect, useRef, useState } from "react";
import {
  Activity,
  Bookmark,
  Layers,
  LogOut,
  Luggage,
  Plus,
  Presentation,
  RotateCcw,
  Settings,
  Shield,
  Shirt,
  Sparkles,
} from "lucide-react";
import { ApiError, api, setAuthInvalidHandler, setCsrfToken, setSessionGeneration } from "./api";
import { AccountSettingsView } from "./components/AccountSettingsView";
import { AdminView } from "./components/AdminView";
import { AuthView } from "./components/AuthView";
import { PresentationModeOverlay } from "./components/PresentationModeOverlay";
import { ProjectStatusView } from "./components/ProjectStatusView";
import {
  RecommendationsView,
  type RankMovementSummary,
} from "./components/RecommendationsView";
import { ResetDemoModal } from "./components/ResetDemoModal";
import { SavedOutfitsView } from "./components/SavedOutfitsView";
import { StyleQuizBanner } from "./components/StyleQuizBanner";
import { TripPlannerView } from "./components/TripPlannerView";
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
  RecommendationViewMode,
  SavedOutfitRecord,
  UserPublic,
  WearLogSummaryResponse,
} from "./types";

const TAB_TO_PATH: Record<ActiveTab, string> = {
  recommendations: "/",
  wardrobe: "/wardrobe",
  planner: "/planner",
  saved: "/saved",
  settings: "/settings",
  status: "/pipeline",
  admin: "/admin",
};

function pathToTab(pathname: string): ActiveTab {
  const clean = pathname.replace(/\/+$/, "") || "/";
  if (clean === "/wardrobe") return "wardrobe";
  if (clean === "/planner") return "planner";
  if (clean === "/saved") return "saved";
  if (clean === "/settings") return "settings";
  if (clean === "/pipeline" || clean === "/status") return "status";
  if (clean === "/admin") return "admin";
  return "recommendations";
}

export function App() {
  const [metadata, setMetadata] = useState<MetadataResponse | null>(null);
  const [user, setUser] = useState<UserPublic | null>(null);
  const [activeTab, setActiveTab] = useState<ActiveTab>(() => pathToTab(window.location.pathname));
  const [occasion, setOccasion] = useState<string>("smart_casual");
  const [viewMode, setViewMode] = useState<RecommendationViewMode>("model_rank");
  const [anchorItem, setAnchorItem] = useState<{ id: string; name: string } | null>(null);
  const [presentationOpen, setPresentationOpen] = useState(false);
  const [forceQuizOpen, setForceQuizOpen] = useState(false);

  const [items, setItems] = useState<GarmentItem[]>([]);
  const [recommendations, setRecommendations] = useState<RecommendationResponse | null>(null);
  const [savedOutfits, setSavedOutfits] = useState<SavedOutfitRecord[]>([]);
  const [projectStatus, setProjectStatus] = useState<ProjectStatusResponse | null>(null);
  const [wearSummary, setWearSummary] = useState<WearLogSummaryResponse | null>(null);

  const [bootLoading, setBootLoading] = useState(true);
  const [bootError, setBootError] = useState<string | null>(null);
  const [authBanner, setAuthBanner] = useState<{ kind: "warning" | "error" | "info"; text: string } | null>(
    null
  );
  const [permissionNotice, setPermissionNotice] = useState<string | null>(null);

  const [workspaceLoading, setWorkspaceLoading] = useState(false);
  const [workspaceError, setWorkspaceError] = useState<string | null>(null);
  const [recommendationsError, setRecommendationsError] = useState<string | null>(null);
  const [statusError, setStatusError] = useState<string | null>(null);
  const [submittingOutfitId, setSubmittingOutfitId] = useState<string | null>(null);
  const [savingOutfitId, setSavingOutfitId] = useState<string | null>(null);
  const [movement, setMovement] = useState<RankMovementSummary | null>(null);

  const [uploadOpen, setUploadOpen] = useState(false);
  const [uploadHintCategory, setUploadHintCategory] = useState<string | null>(null);
  const [lastUploadedItem, setLastUploadedItem] = useState<GarmentItem | null>(null);
  const [loadingMoreOutfits, setLoadingMoreOutfits] = useState(false);
  const [resetOpen, setResetOpen] = useState(false);
  const [resetting, setResetting] = useState(false);
  const [switchingDemo, setSwitchingDemo] = useState(false);

  const [toast, setToast] = useState<string | null>(null);
  const toastTimerRef = useRef<number | null>(null);
  // Session generation invalidates ALL async callbacks across logout, expiry, deletion, and account switches.
  const sessionGenRef = useRef(0);
  // Workspace refresh sequence deduplicates overlapping full refreshes within the same active session.
  const workspaceReqSeqRef = useRef(0);
  // Recommendation view sequence coordinates occasion/viewMode switches and feedback refreshes within a session.
  const recViewSeqRef = useRef(0);
  // Feedback operation sequence ensures stale feedback finally handlers never clear a newer submission's busy state.
  const feedbackOpSeqRef = useRef(0);

  const advanceSessionGeneration = useCallback(() => {
    const nextGen = sessionGenRef.current + 1;
    sessionGenRef.current = nextGen;
    setSessionGeneration(nextGen);
    workspaceReqSeqRef.current += 1;
    recViewSeqRef.current += 1;
    feedbackOpSeqRef.current += 1;
    return nextGen;
  }, []);

  const navigateTab = useCallback(
    (nextTab: ActiveTab, currentUser: UserPublic | null, replace = false) => {
      const userIsAdmin = currentUser?.role === "admin" && currentUser?.account_kind === "registered";
      if (nextTab === "admin" && !userIsAdmin) {
        setActiveTab("recommendations");
        setPermissionNotice("Administrator privileges are required to access the Admin area.");
        window.history.replaceState(null, "", "/");
        return;
      }
      if (nextTab === "status" && userIsAdmin) {
        setActiveTab("admin");
        window.history.replaceState(null, "", "/admin");
        return;
      }
      setPermissionNotice(null);
      setActiveTab(nextTab);
      const targetPath = TAB_TO_PATH[nextTab];
      if (window.location.pathname !== targetPath) {
        if (replace) {
          window.history.replaceState(null, "", targetPath);
        } else {
          window.history.pushState(null, "", targetPath);
        }
      }
    },
    []
  );

  const clearToast = useCallback(() => {
    if (toastTimerRef.current) {
      window.clearTimeout(toastTimerRef.current);
      toastTimerRef.current = null;
    }
    setToast(null);
  }, []);

  const showToast = useCallback((message: string) => {
    setToast(message);
    if (toastTimerRef.current) window.clearTimeout(toastTimerRef.current);
    toastTimerRef.current = window.setTimeout(() => {
      toastTimerRef.current = null;
      setToast(null);
    }, 3800);
  }, []);

  const clearSignedInState = useCallback(() => {
    advanceSessionGeneration();
    clearToast();
    setCsrfToken(null);
    setUser(null);
    setItems([]);
    setRecommendations(null);
    setSavedOutfits([]);
    setProjectStatus(null);
    setWearSummary(null);
    setMovement(null);
    setAnchorItem(null);
    setLastUploadedItem(null);
    setLoadingMoreOutfits(false);
    setForceQuizOpen(false);
    setWorkspaceLoading(false);
    setWorkspaceError(null);
    setRecommendationsError(null);
    setStatusError(null);
    setPermissionNotice(null);
    setSubmittingOutfitId(null);
    setSavingOutfitId(null);
    setSwitchingDemo(false);
    setResetting(false);
    setUploadOpen(false);
    setResetOpen(false);
    setPresentationOpen(false);
    setViewMode("model_rank");
    setActiveTab("recommendations");
  }, [advanceSessionGeneration, clearToast]);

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

  useEffect(() => {
    const onPopState = () => {
      if (!user) return;
      navigateTab(pathToTab(window.location.pathname), user, true);
    };
    window.addEventListener("popstate", onPopState);
    return () => window.removeEventListener("popstate", onPopState);
  }, [user, navigateTab]);

  const refreshWorkspace = useCallback(
    async (
      selectedOccasion: string,
      expectedSessionGen?: number,
      targetViewMode: RecommendationViewMode = "model_rank",
      targetAnchorItemId: string | null = null
    ) => {
      const sessionGen = expectedSessionGen ?? sessionGenRef.current;
      const seq = ++workspaceReqSeqRef.current;
      const recSeq = ++recViewSeqRef.current;
      setWorkspaceLoading(true);
      setWorkspaceError(null);
      setRecommendationsError(null);
      setStatusError(null);
      try {
        const [meRes, itemsRes, recsRes, savedRes, statusRes, wearRes] = await Promise.allSettled([
          api.getMe(),
          api.getItems(),
          api.getRecommendations(selectedOccasion, 12, targetViewMode, targetAnchorItemId),
          api.getSavedOutfits(),
          api.getProjectStatus(),
          api.getWearLogs(),
        ]);

        // Ignore stale responses if the session changed or a newer refresh started
        if (sessionGen !== sessionGenRef.current || seq !== workspaceReqSeqRef.current) return;

        if (meRes.status === "fulfilled") {
          setCsrfToken(meRes.value.csrf_token);
          setUser(meRes.value.user);
        } else {
          const err = meRes.reason;
          if (err instanceof ApiError && (err.status === 401 || err.authCode === "account_disabled")) {
            clearSignedInState();
            setAuthBanner({
              kind: err.authCode === "account_disabled" ? "error" : "warning",
              text: err.message,
            });
            return;
          }
          setWorkspaceError(
            err instanceof Error ? err.message : "Could not load account data from the server."
          );
        }

        if (itemsRes.status === "fulfilled") {
          setItems(itemsRes.value);
        } else {
          setWorkspaceError(
            itemsRes.reason instanceof Error
              ? itemsRes.reason.message
              : "Could not load wardrobe items from the server."
          );
        }

        if (recSeq === recViewSeqRef.current) {
          if (recsRes.status === "fulfilled") {
            setRecommendations(recsRes.value);
          } else {
            setRecommendationsError(
              recsRes.reason instanceof Error
                ? recsRes.reason.message
                : "Recommendations are temporarily unavailable."
            );
          }
        }

        if (savedRes.status === "fulfilled") {
          setSavedOutfits(savedRes.value);
        }

        if (statusRes.status === "fulfilled") {
          setProjectStatus(statusRes.value);
        } else {
          setStatusError(
            statusRes.reason instanceof Error
              ? statusRes.reason.message
              : "Could not load pipeline status."
          );
        }

        if (wearRes.status === "fulfilled") {
          setWearSummary(wearRes.value);
        }
      } finally {
        if (sessionGen === sessionGenRef.current && seq === workspaceReqSeqRef.current) {
          setWorkspaceLoading(false);
        }
      }
    },
    [clearSignedInState]
  );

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

        const bootGen = sessionGenRef.current;
        try {
          const session = await api.getMe();
          if (cancelled || bootGen !== sessionGenRef.current) return;
          const activeGen = advanceSessionGeneration();
          setCsrfToken(session.csrf_token);
          setUser(session.user);
          setOccasion(session.user.default_occasion);
          navigateTab(pathToTab(window.location.pathname), session.user, true);
          setBootLoading(false);
          await refreshWorkspace(session.user.default_occasion, activeGen);
        } catch (err) {
          if (cancelled || bootGen !== sessionGenRef.current) return;
          if (err instanceof ApiError && err.authCode === "account_disabled") {
            setAuthBanner({ kind: "error", text: err.message });
          } else if (err instanceof ApiError && err.authCode === "session_expired") {
            setAuthBanner({ kind: "warning", text: err.message });
          } else if (pathToTab(window.location.pathname) === "admin") {
            setAuthBanner({
              kind: "warning",
              text: "Please sign in with an administrator account to access the Admin area.",
            });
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
  }, [advanceSessionGeneration, clearSignedInState, navigateTab, refreshWorkspace]);

  const handleAuthenticated = async (session: AuthSessionResponse, toastMessage: string) => {
    const activeGen = advanceSessionGeneration();
    clearToast();
    setItems([]);
    setRecommendations(null);
    setSavedOutfits([]);
    setProjectStatus(null);
    setWearSummary(null);
    setMovement(null);
    setAnchorItem(null);
    setLastUploadedItem(null);
    setLoadingMoreOutfits(false);
    setForceQuizOpen(false);
    setWorkspaceError(null);
    setRecommendationsError(null);
    setStatusError(null);
    setPermissionNotice(null);
    setSubmittingOutfitId(null);
    setSavingOutfitId(null);
    setSwitchingDemo(false);
    setResetting(false);
    setUploadOpen(false);
    setResetOpen(false);
    setPresentationOpen(false);
    setViewMode("model_rank");

    setAuthBanner(null);
    setCsrfToken(session.csrf_token);
    setUser(session.user);
    setOccasion(session.user.default_occasion);
    const requestedTab = pathToTab(window.location.pathname);
    navigateTab(requestedTab === "admin" ? "admin" : "recommendations", session.user, true);
    await refreshWorkspace(session.user.default_occasion, activeGen, "model_rank");
    if (activeGen !== sessionGenRef.current) return;
    showToast(toastMessage);
  };

  const handleLogout = async () => {
    // Invalidate all in-flight callbacks from the outgoing session before awaiting server logout.
    const logoutGen = advanceSessionGeneration();
    try {
      await api.logout();
    } catch {
      // Clear client state regardless
    }
    if (sessionGenRef.current !== logoutGen) return;
    clearSignedInState();
    setAuthBanner({ kind: "info", text: "You have signed out cleanly." });
  };

  const handleChangeOccasion = async (nextOccasion: string) => {
    const gen = sessionGenRef.current;
    feedbackOpSeqRef.current += 1;
    setSubmittingOutfitId(null);
    setOccasion(nextOccasion);
    setMovement(null);
    await refreshWorkspace(nextOccasion, gen, viewMode, anchorItem?.id ?? null);
  };

  const handleChangeViewMode = async (nextMode: RecommendationViewMode) => {
    const gen = sessionGenRef.current;
    feedbackOpSeqRef.current += 1;
    setSubmittingOutfitId(null);
    setViewMode(nextMode);
    setMovement(null);
    await refreshWorkspace(occasion, gen, nextMode, anchorItem?.id ?? null);
  };

  const handleStylePiece = async (item: GarmentItem) => {
    const gen = sessionGenRef.current;
    feedbackOpSeqRef.current += 1;
    setSubmittingOutfitId(null);
    setAnchorItem({ id: item.id, name: item.name });
    setMovement(null);
    navigateTab("recommendations", user);
    await refreshWorkspace(occasion, gen, viewMode, item.id);
  };

  const handleClearAnchor = async () => {
    const gen = sessionGenRef.current;
    feedbackOpSeqRef.current += 1;
    setSubmittingOutfitId(null);
    setAnchorItem(null);
    setMovement(null);
    await refreshWorkspace(occasion, gen, viewMode, null);
  };

  const handleFeedback = async (outfitId: string, action: "like" | "dislike" | "clear") => {
    if (!recommendations) return;
    const gen = sessionGenRef.current;
    const targetOccasion = occasion;
    const targetViewMode = viewMode;
    const fbSeq = ++feedbackOpSeqRef.current;
    const recSeq = ++recViewSeqRef.current;
    const previousRanks: Record<string, number> = {};
    for (const outfit of recommendations.outfits) {
      previousRanks[outfit.outfit_id] = outfit.rank;
    }
    const oldRank = previousRanks[outfitId];

    setSubmittingOutfitId(outfitId);
    setWorkspaceError(null);
    try {
      await api.submitFeedback(outfitId, action);
      if (gen !== sessionGenRef.current || recSeq !== recViewSeqRef.current) return;
      const [meRes, nextRecs] = await Promise.all([
        api.getMe(),
        api.getRecommendations(targetOccasion, 12, targetViewMode, anchorItem?.id ?? null),
      ]);
      if (gen !== sessionGenRef.current || recSeq !== recViewSeqRef.current) return;
      setCsrfToken(meRes.csrf_token);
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
        occasion: targetOccasion,
        viewMode: targetViewMode,
      });
    } catch (err) {
      if (gen !== sessionGenRef.current) return;
      if (err instanceof ApiError && (err.status === 401 || err.authCode === "account_disabled")) {
        clearSignedInState();
        setAuthBanner({
          kind: err.authCode === "account_disabled" ? "error" : "warning",
          text: err.message,
        });
        return;
      }
      if (recSeq !== recViewSeqRef.current) return;
      setWorkspaceError(err instanceof Error ? err.message : "Could not record feedback.");
    } finally {
      if (gen === sessionGenRef.current && fbSeq === feedbackOpSeqRef.current) {
        setSubmittingOutfitId(null);
      }
    }
  };

  const handleToggleSaveOutfit = async (outfit: RankedOutfitResponse) => {
    const gen = sessionGenRef.current;
    setSavingOutfitId(outfit.outfit_id);
    setWorkspaceError(null);
    try {
      if (outfit.is_saved && outfit.saved_outfit_record_id) {
        await api.deleteSavedOutfit(outfit.saved_outfit_record_id);
        if (gen !== sessionGenRef.current) return;
        await refreshWorkspace(occasion, gen, viewMode);
        if (gen !== sessionGenRef.current) return;
        showToast("Removed outfit from Saved Outfits.");
      } else {
        await api.saveOutfit({ outfit_id: outfit.outfit_id, occasion });
        if (gen !== sessionGenRef.current) return;
        await refreshWorkspace(occasion, gen, viewMode);
        if (gen !== sessionGenRef.current) return;
        showToast("Saved outfit to your collection.");
      }
    } catch (err) {
      if (gen !== sessionGenRef.current) return;
      setWorkspaceError(err instanceof Error ? err.message : "Could not update saved outfit.");
    } finally {
      if (gen === sessionGenRef.current) {
        setSavingOutfitId(null);
      }
    }
  };

  const handleSwitchDemoTemplate = async (templateId: string) => {
    const gen = sessionGenRef.current;
    setSwitchingDemo(true);
    setMovement(null);
    try {
      const updated = await api.switchDemoTemplate(templateId);
      if (gen !== sessionGenRef.current) return;
      setUser(updated);
      setOccasion(updated.default_occasion);
      navigateTab("recommendations", updated, true);
      await refreshWorkspace(updated.default_occasion, gen, viewMode);
      if (gen !== sessionGenRef.current) return;
      showToast(`Switched temporary demo copy to ${updated.name}.`);
    } catch (err) {
      if (gen !== sessionGenRef.current) return;
      setWorkspaceError(err instanceof Error ? err.message : "Could not switch demo template.");
    } finally {
      if (gen === sessionGenRef.current) {
        setSwitchingDemo(false);
      }
    }
  };

  const handleResetDemo = async () => {
    const gen = sessionGenRef.current;
    setResetting(true);
    try {
      const updated = await api.resetMyDemo();
      if (gen !== sessionGenRef.current) return;
      setUser(updated);
      setOccasion(updated.default_occasion);
      setMovement(null);
      await refreshWorkspace(updated.default_occasion, gen, viewMode);
      if (gen !== sessionGenRef.current) return;
      setResetOpen(false);
      showToast("Your temporary demo session has been restored.");
    } catch (err) {
      if (gen !== sessionGenRef.current) return;
      setWorkspaceError(err instanceof Error ? err.message : "Could not reset demo session.");
    } finally {
      if (gen === sessionGenRef.current) {
        setResetting(false);
      }
    }
  };

  const handleOpenUpload = (hintCategory?: string | null) => {
    setUploadHintCategory(hintCategory ?? null);
    setUploadOpen(true);
  };

  const handleItemSaved = async (saved: GarmentItem, expectedGen: number) => {
    if (expectedGen !== sessionGenRef.current) return;
    setMovement(null);
    setLastUploadedItem(saved);
    await refreshWorkspace(occasion, expectedGen, viewMode);
    if (expectedGen !== sessionGenRef.current) return;
    showToast(`Added "${saved.name}" (${saved.dominant_color_name}) to your wardrobe`);
  };

  const handleLoadMoreOutfits = async () => {
    if (!recommendations || !recommendations.has_more || loadingMoreOutfits) return;
    const gen = sessionGenRef.current;
    const viewSeq = recViewSeqRef.current;
    const nextOffset = recommendations.outfits.length;
    setLoadingMoreOutfits(true);
    try {
      const nextPage = await api.getRecommendations(
        occasion,
        12,
        viewMode,
        anchorItem?.id ?? null,
        nextOffset
      );
      if (gen !== sessionGenRef.current || viewSeq !== recViewSeqRef.current) return;
      setRecommendations((prev) => {
        if (!prev) return nextPage;
        const existingIds = new Set(prev.outfits.map((o) => o.outfit_id));
        const merged = [
          ...prev.outfits,
          ...nextPage.outfits.filter((o) => !existingIds.has(o.outfit_id)),
        ];
        return {
          ...nextPage,
          outfits: merged,
          returned_count: merged.length,
        };
      });
    } catch (err) {
      if (gen !== sessionGenRef.current || viewSeq !== recViewSeqRef.current) return;
      setRecommendationsError(err instanceof Error ? err.message : "Could not load more outfits.");
    } finally {
      if (gen === sessionGenRef.current) setLoadingMoreOutfits(false);
    }
  };

  const handleWardrobeChanged = async (message: string, expectedGen: number) => {
    if (expectedGen !== sessionGenRef.current) return;
    setMovement(null);
    await refreshWorkspace(occasion, expectedGen, viewMode);
    if (expectedGen !== sessionGenRef.current) return;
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

  const renderSessionGen = sessionGenRef.current;
  const isDemo = user.account_kind === "demo";
  const isAdmin = user.role === "admin" && user.account_kind === "registered";
  const currentTemplate = metadata.demo_templates.find((t) => t.id === user.demo_template_id);

  return (
    <div>
      <a href="#main-content" className="skip-link">
        Skip to main content
      </a>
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
              aria-current={activeTab === "recommendations" ? "page" : undefined}
              onClick={() => navigateTab("recommendations", user)}
            >
              <Layers size={14} />
              Recommendations
            </button>
            <button
              type="button"
              className={`nav-tab ${activeTab === "wardrobe" ? "active" : ""}`}
              aria-current={activeTab === "wardrobe" ? "page" : undefined}
              onClick={() => navigateTab("wardrobe", user)}
            >
              <Shirt size={14} />
              Wardrobe <span className="tabular">({user.wardrobe_count})</span>
            </button>
            <button
              type="button"
              className={`nav-tab ${activeTab === "planner" ? "active" : ""}`}
              aria-current={activeTab === "planner" ? "page" : undefined}
              onClick={() => navigateTab("planner", user)}
            >
              <Luggage size={14} />
              Plan Trip
            </button>
            <button
              type="button"
              className={`nav-tab ${activeTab === "saved" ? "active" : ""}`}
              aria-current={activeTab === "saved" ? "page" : undefined}
              onClick={() => navigateTab("saved", user)}
            >
              <Bookmark size={14} />
              Saved <span className="tabular">({user.saved_outfit_count})</span>
            </button>
            <button
              type="button"
              className={`nav-tab ${activeTab === "settings" ? "active" : ""}`}
              aria-current={activeTab === "settings" ? "page" : undefined}
              onClick={() => navigateTab("settings", user)}
            >
              <Settings size={14} />
              Settings
            </button>
            {!isAdmin && (
              <button
                type="button"
                className={`nav-tab ${activeTab === "status" ? "active" : ""}`}
                aria-current={activeTab === "status" ? "page" : undefined}
                onClick={() => navigateTab("status", user)}
              >
                <Activity size={14} />
                Pipeline
              </button>
            )}
            {isAdmin && (
              <button
                type="button"
                className={`nav-tab ${activeTab === "admin" ? "active" : ""}`}
                aria-current={activeTab === "admin" ? "page" : undefined}
                onClick={() => navigateTab("admin", user)}
              >
                <Shield size={14} />
                Admin
              </button>
            )}
          </nav>

          <div className="header-actions">
            <button
              type="button"
              className="btn btn-sm"
              onClick={() => setPresentationOpen(true)}
              title="Open guided projector presentation mode"
            >
              <Presentation size={14} />
              Present
            </button>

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

      <main id="main-content" className="studio-main">
        {lastUploadedItem && (
          <div
            className="alert-success"
            role="status"
            style={{
              display: "flex",
              alignItems: "center",
              justifyContent: "space-between",
              gap: 10,
              flexWrap: "wrap",
              marginBottom: 14,
            }}
          >
            <span>
              <strong>New garment ready:</strong> &quot;{lastUploadedItem.name}&quot; was added to your wardrobe.
            </span>
            <div style={{ display: "flex", gap: 8 }}>
              <button
                type="button"
                className="btn btn-primary btn-sm"
                onClick={() => {
                  const target = lastUploadedItem;
                  setLastUploadedItem(null);
                  void handleStylePiece(target);
                }}
              >
                <Sparkles size={13} />
                Style this new piece
              </button>
              <button
                type="button"
                className="btn btn-ghost btn-sm"
                onClick={() => setLastUploadedItem(null)}
              >
                Dismiss
              </button>
            </div>
          </div>
        )}
        {permissionNotice && (
          <div
            className="alert-error"
            role="alert"
            style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: 12 }}
          >
            <span>{permissionNotice}</span>
            <button type="button" className="btn btn-sm" onClick={() => setPermissionNotice(null)}>
              Dismiss
            </button>
          </div>
        )}

        <StyleQuizBanner
          key={`${user.id}_${forceQuizOpen ? "open" : "auto"}`}
          user={user}
          metadata={metadata}
          forceOpen={forceQuizOpen}
          onCompleted={(updated, msg) => {
            if (renderSessionGen !== sessionGenRef.current) return;
            setUser(updated);
            setOccasion(updated.default_occasion);
            setForceQuizOpen(false);
            showToast(msg);
            void refreshWorkspace(updated.default_occasion, renderSessionGen, viewMode, anchorItem?.id ?? null);
          }}
          onDismiss={() => setForceQuizOpen(false)}
        />

        {activeTab === "recommendations" && (
          <RecommendationsView
            key={`${user.id}:${user.demo_template_id ?? "registered"}:${occasion}`}
            ownerName={user.name}
            occasion={occasion}
            occasions={metadata.occasions}
            categories={metadata.categories}
            weatherConditions={metadata.weather_conditions}
            wearSummary={wearSummary}
            anchorItemId={anchorItem?.id ?? null}
            anchorItemName={anchorItem?.name ?? null}
            data={recommendations}
            loading={workspaceLoading}
            error={recommendationsError ?? workspaceError}
            viewMode={viewMode}
            submittingOutfitId={submittingOutfitId}
            savingOutfitId={savingOutfitId}
            movement={movement}
            onChangeOccasion={handleChangeOccasion}
            onChangeViewMode={handleChangeViewMode}
            onClearAnchor={handleClearAnchor}
            onFeedback={handleFeedback}
            onToggleSaveOutfit={handleToggleSaveOutfit}
            onWearLogged={() => {
              api.getWearLogs().then((w) => {
                if (renderSessionGen === sessionGenRef.current) setWearSummary(w);
              }).catch(() => {});
            }}
            onNotify={(msg) => { if (renderSessionGen === sessionGenRef.current) showToast(msg); }}
            onOpenUpload={handleOpenUpload}
            onRetry={() => refreshWorkspace(occasion, renderSessionGen, viewMode, anchorItem?.id ?? null)}
            onLoadMore={handleLoadMoreOutfits}
            loadingMore={loadingMoreOutfits}
          />
        )}

        {activeTab === "wardrobe" && (
          <WardrobeView
            key={user.id}
            ownerName={user.name}
            items={items}
            categories={metadata.categories}
            subcategories={metadata.subcategories}
            styleTags={metadata.style_tags}
            weatherConditions={metadata.weather_conditions}
            colorPresets={metadata.color_presets}
            loading={workspaceLoading}
            error={workspaceError}
            onOpenUpload={handleOpenUpload}
            onStylePiece={handleStylePiece}
            onChanged={(msg) => handleWardrobeChanged(msg, renderSessionGen)}
            onRetry={() => refreshWorkspace(occasion, renderSessionGen, viewMode, anchorItem?.id ?? null)}
          />
        )}

        {activeTab === "planner" && (
          <TripPlannerView
            key={user.id}
            ownerName={user.name}
            items={items}
            occasions={metadata.occasions}
            categories={metadata.categories}
            weatherConditions={metadata.weather_conditions ?? []}
            defaultOccasion={occasion}
          />
        )}

        {activeTab === "saved" && (
          <SavedOutfitsView
            key={user.id}
            savedOutfits={savedOutfits}
            categories={metadata.categories}
            occasions={metadata.occasions}
            loading={workspaceLoading}
            onChanged={(msg) => handleWardrobeChanged(msg, renderSessionGen)}
            onGoRecommendations={() => navigateTab("recommendations", user)}
          />
        )}

        {activeTab === "settings" && (
          <AccountSettingsView
            key={user.id}
            user={user}
            metadata={metadata}
            onUserUpdated={(updated, msg) => {
              if (renderSessionGen !== sessionGenRef.current) return;
              setUser(updated);
              setOccasion(updated.default_occasion);
              showToast(msg);
            }}
            onAccountDeleted={() => {
              if (renderSessionGen !== sessionGenRef.current) return;
              clearSignedInState();
              setAuthBanner({
                kind: "info",
                text: "Your account, wardrobe items, and uploaded photos have been permanently deleted.",
              });
            }}
            onExitDemoToRegister={handleLogout}
            onOpenStyleQuiz={() => {
              setForceQuizOpen(true);
              navigateTab("recommendations", user);
            }}
          />
        )}

        {activeTab === "status" && !isAdmin && (
          <ProjectStatusView
            status={projectStatus}
            loading={workspaceLoading}
            error={statusError ?? workspaceError}
            onRetry={() => refreshWorkspace(occasion, renderSessionGen, viewMode)}
          />
        )}

        {activeTab === "admin" && isAdmin && (
          <AdminView key={user.id} currentAdminId={user.id} categories={metadata.categories} />
        )}
      </main>

      <PresentationModeOverlay
        open={presentationOpen}
        user={user}
        items={items}
        occasion={occasion}
        occasions={metadata.occasions}
        categories={metadata.categories}
        recommendations={recommendations}
        projectStatus={projectStatus}
        viewMode={viewMode}
        submittingOutfitId={submittingOutfitId}
        movement={movement}
        onChangeOccasion={handleChangeOccasion}
        onChangeViewMode={handleChangeViewMode}
        onFeedback={handleFeedback}
        onOpenUpload={handleOpenUpload}
        onRequestResetDemo={() => setResetOpen(true)}
        onClose={() => setPresentationOpen(false)}
      />

      <UploadGarmentModal
        key={user.id}
        open={uploadOpen}
        ownerName={user.name}
        categories={metadata.categories}
        subcategories={metadata.subcategories}
        styleTags={metadata.style_tags}
        weatherConditions={metadata.weather_conditions}
        colorPresets={metadata.color_presets}
        suggestedHintCategory={uploadHintCategory}
        onClose={() => setUploadOpen(false)}
        onSaved={(saved) => handleItemSaved(saved, renderSessionGen)}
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
