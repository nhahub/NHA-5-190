import type {
  AdminAuditEventRecord,
  AdminUserDetailResponse,
  AdminUserSummary,
  AuthSessionResponse,
  CatalogMatchesResponse,
  ControlledOutfitResponse,
  GarmentItem,
  MetadataResponse,
  PhotoInspectionResponse,
  ProjectStatusResponse,
  RecommendationResponse,
  RecommendationViewMode,
  ReliableGapV2Response,
  ReplacePieceResponse,
  SampleGarmentOption,
  SavedOutfitRecord,
  TodayOutfitResponse,
  TripPlanResponse,
  UserPublic,
  WearLogRecord,
  WearLogSummaryResponse,
} from "./types";

export class ApiError extends Error {
  status: number;
  authCode: string | null;

  constructor(message: string, status: number, authCode: string | null = null) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.authCode = authCode;
  }
}

let activeCsrfToken: string | null = null;
let activeSessionGeneration = 0;
let authInvalidHandler: ((reason: string, authCode: string | null) => void) | null = null;

export function setCsrfToken(token: string | null) {
  activeCsrfToken = token;
}

export function setSessionGeneration(generation: number) {
  activeSessionGeneration = generation;
}

export function setAuthInvalidHandler(handler: ((reason: string, authCode: string | null) => void) | null) {
  authInvalidHandler = handler;
}

async function request<T>(
  url: string,
  init: RequestInit = {},
  options: { skipAuthRedirect?: boolean } = {}
): Promise<T> {
  const reqSessionGeneration = activeSessionGeneration;
  const method = (init.method || "GET").toUpperCase();
  const headers = new Headers(init.headers || undefined);

  if (["POST", "PUT", "PATCH", "DELETE"].includes(method) && activeCsrfToken) {
    headers.set("X-CSRF-Token", activeCsrfToken);
  }

  let response: Response;
  try {
    response = await fetch(url, {
      ...init,
      credentials: "include",
      headers,
    });
  } catch {
    throw new ApiError(
      "Unable to reach the WARDIQ Studio server. Check that the backend is running and try again.",
      0,
      "network_error"
    );
  }

  const authCode = response.headers.get("X-Auth-Code");
  let payload: unknown = null;
  const contentType = response.headers.get("content-type") || "";
  if (contentType.includes("application/json")) {
    payload = await response.json();
  }

  if (!response.ok) {
    const detail =
      payload && typeof payload === "object" && "detail" in payload
        ? typeof (payload as { detail: unknown }).detail === "string"
          ? String((payload as { detail: unknown }).detail)
          : JSON.stringify((payload as { detail: unknown }).detail)
        : `Request failed with status ${response.status}.`;

    if (
      !options.skipAuthRedirect &&
      authInvalidHandler &&
      reqSessionGeneration === activeSessionGeneration &&
      (response.status === 401 || (response.status === 403 && authCode === "account_disabled"))
    ) {
      authInvalidHandler(detail, authCode);
    }
    throw new ApiError(detail, response.status, authCode);
  }

  return payload as T;
}

export const api = {
  getMetadata(): Promise<MetadataResponse> {
    return request<MetadataResponse>("/api/metadata", {}, { skipAuthRedirect: true });
  },

  getMe(): Promise<AuthSessionResponse> {
    return request<AuthSessionResponse>("/api/auth/me", {}, { skipAuthRedirect: true });
  },

  register(payload: { name: string; email: string; password: string }): Promise<AuthSessionResponse> {
    return request<AuthSessionResponse>(
      "/api/auth/register",
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      },
      { skipAuthRedirect: true }
    );
  },

  login(payload: { email: string; password: string }): Promise<AuthSessionResponse> {
    return request<AuthSessionResponse>(
      "/api/auth/login",
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      },
      { skipAuthRedirect: true }
    );
  },

  logout(): Promise<{ signed_out: boolean }> {
    return request<{ signed_out: boolean }>("/api/auth/logout", { method: "POST" }, { skipAuthRedirect: true });
  },

  startDemo(templateId: string): Promise<AuthSessionResponse> {
    return request<AuthSessionResponse>(
      "/api/demo/start",
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ template_id: templateId }),
      },
      { skipAuthRedirect: true }
    );
  },

  switchDemoTemplate(templateId: string): Promise<UserPublic> {
    return request<UserPublic>("/api/demo/switch", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ template_id: templateId }),
    });
  },

  resetMyDemo(): Promise<UserPublic> {
    return request<UserPublic>("/api/demo/reset", { method: "POST" });
  },

  updateAccount(payload: {
    name?: string;
    default_occasion?: string;
    preferred_occasions?: string[];
    style_preferences?: string[];
    avoided_colors?: string[];
    onboarding_completed?: boolean;
    max_budget_egp?: number | null;
    size_top?: string | null;
    size_bottom?: string | null;
    size_footwear?: string | null;
    shopping_preference?: string;
  }): Promise<UserPublic> {
    return request<UserPublic>("/api/account", {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
  },

  completeOnboarding(payload: {
    default_occasion: string;
    preferred_occasions: string[];
    style_preferences: string[];
    avoided_colors: string[];
    skipped?: boolean;
  }): Promise<UserPublic> {
    return request<UserPublic>("/api/account/onboarding", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
  },

  changePassword(payload: { current_password: string; new_password: string }): Promise<{
    password_changed: boolean;
    other_sessions_revoked: number;
  }> {
    return request("/api/account/change-password", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
  },

  deleteAccount(payload: { password: string; confirmation_text: string }): Promise<{
    deleted: boolean;
    removed_photos: number;
  }> {
    return request(
      "/api/account/delete",
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      },
      { skipAuthRedirect: true }
    );
  },

  getItems(params?: {
    category?: string;
    color?: string;
    style?: string;
    q?: string;
    sort?: "newest" | "oldest" | "name";
  }): Promise<GarmentItem[]> {
    const search = new URLSearchParams();
    if (params?.category) search.set("category", params.category);
    if (params?.color) search.set("color", params.color);
    if (params?.style) search.set("style", params.style);
    if (params?.q) search.set("q", params.q);
    if (params?.sort) search.set("sort", params.sort);
    const qs = search.toString() ? `?${search.toString()}` : "";
    return request<GarmentItem[]>(`/api/wardrobe/items${qs}`);
  },

  getUploadSamples(): Promise<SampleGarmentOption[]> {
    return request<SampleGarmentOption[]>("/api/uploads/samples");
  },

  async fetchSampleImageFile(sample: SampleGarmentOption): Promise<File> {
    const reqSessionGeneration = activeSessionGeneration;
    let resp: Response;
    try {
      resp = await fetch(sample.image_url, { credentials: "include" });
    } catch {
      throw new ApiError(
        "Unable to reach the WARDIQ Studio server while loading the sample garment image.",
        0,
        "network_error"
      );
    }
    if (!resp.ok) {
      const authCode = resp.headers.get("X-Auth-Code");
      let detail = "Could not load the selected sample garment image.";
      const contentType = resp.headers.get("content-type") || "";
      if (contentType.includes("application/json")) {
        try {
          const payload = (await resp.json()) as { detail?: unknown };
          if (typeof payload?.detail === "string") {
            detail = payload.detail;
          }
        } catch {
          // Keep default detail message
        }
      }
      if (
        authInvalidHandler &&
        reqSessionGeneration === activeSessionGeneration &&
        (resp.status === 401 || (resp.status === 403 && authCode === "account_disabled"))
      ) {
        authInvalidHandler(detail, authCode);
      }
      throw new ApiError(detail, resp.status, authCode);
    }
    const blob = await resp.blob();
    return new File([blob], sample.filename, { type: blob.type || "image/jpeg" });
  },

  inspectPhoto(
    file: File,
    options?: {
      selectedRegionId?: string | null;
      cropBox?: [number, number, number, number] | null;
      categoryHint?: string | null;
    }
  ): Promise<PhotoInspectionResponse> {
    const form = new FormData();
    form.append("file", file);
    if (options?.selectedRegionId) form.append("selected_region_id", options.selectedRegionId);
    if (options?.cropBox) form.append("crop_box", JSON.stringify(options.cropBox));
    if (options?.categoryHint) form.append("category_hint", options.categoryHint);
    return request<PhotoInspectionResponse>("/api/uploads/inspect", {
      method: "POST",
      body: form,
    });
  },

  uploadItem(payload: {
    file: File;
    name: string;
    category: string;
    subcategory?: string | null;
    availability?: "available" | "laundry" | "unavailable";
    styleTags: string[];
    seasonTags?: string[];
    recognitionModelVersion?: string | null;
    recognitionSuggestedCategory?: string | null;
    recognitionSuggestedSubcategory?: string | null;
    recognitionConfidenceBand?: string | null;
    selectedRegionId?: string | null;
    cropBox?: [number, number, number, number] | null;
    dominantColorNameOverride?: string | null;
    dominantColorHexOverride?: string | null;
  }): Promise<GarmentItem> {
    const form = new FormData();
    form.append("file", payload.file);
    form.append("name", payload.name);
    form.append("category", payload.category);
    if (payload.subcategory) form.append("subcategory", payload.subcategory);
    if (payload.availability) form.append("availability", payload.availability);
    form.append("style_tags", JSON.stringify(payload.styleTags));
    if (payload.seasonTags) {
      form.append("season_tags", JSON.stringify(payload.seasonTags));
    }
    if (payload.recognitionModelVersion) {
      form.append("recognition_model_version", payload.recognitionModelVersion);
    }
    if (payload.recognitionSuggestedCategory) {
      form.append("recognition_suggested_category", payload.recognitionSuggestedCategory);
    }
    if (payload.recognitionSuggestedSubcategory) {
      form.append("recognition_suggested_subcategory", payload.recognitionSuggestedSubcategory);
    }
    if (payload.recognitionConfidenceBand) {
      form.append("recognition_confidence_band", payload.recognitionConfidenceBand);
    }
    if (payload.selectedRegionId) {
      form.append("selected_region_id", payload.selectedRegionId);
    }
    if (payload.cropBox) {
      form.append("crop_box", JSON.stringify(payload.cropBox));
    }
    if (payload.dominantColorNameOverride) {
      form.append("dominant_color_name_override", payload.dominantColorNameOverride);
      if (payload.dominantColorHexOverride) {
        form.append("dominant_color_hex_override", payload.dominantColorHexOverride);
      }
    }
    return request<GarmentItem>("/api/wardrobe/items", {
      method: "POST",
      body: form,
    });
  },

  updateItem(
    itemId: string,
    payload: {
      name?: string;
      category?: string;
      subcategory?: string | null;
      availability?: "available" | "laundry" | "unavailable";
      style_tags?: string[];
      season_tags?: string[];
      dominant_color_name?: string;
      dominant_color_hex?: string;
    }
  ): Promise<GarmentItem> {
    return request<GarmentItem>(`/api/wardrobe/items/${encodeURIComponent(itemId)}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
  },

  reanalyzeItemColor(
    itemId: string,
    payload: {
      selected_region_id?: string | null;
      crop_box?: [number, number, number, number] | null;
      apply?: boolean;
    }
  ): Promise<{
    item_id: string;
    applied: boolean;
    color_analysis: import("./types").GarmentColorAnalysis;
    item: GarmentItem | null;
  }> {
    return request(`/api/wardrobe/items/${encodeURIComponent(itemId)}/reanalyze-color`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
  },

  deleteItem(itemId: string): Promise<{ deleted: boolean; item_id: string }> {
    return request<{ deleted: boolean; item_id: string }>(
      `/api/wardrobe/items/${encodeURIComponent(itemId)}`,
      { method: "DELETE" }
    );
  },

  getRecommendations(
    occasion: string,
    limit = 12,
    viewMode: RecommendationViewMode = "model_rank",
    anchorItemId?: string | null,
    offset = 0
  ): Promise<RecommendationResponse> {
    const params = new URLSearchParams({
      occasion,
      limit: String(limit),
      offset: String(offset),
      view_mode: viewMode,
    });
    if (anchorItemId) {
      params.set("anchor_item_id", anchorItemId);
    }
    return request<RecommendationResponse>(`/api/recommendations?${params.toString()}`);
  },

  generateTodayOutfit(payload: {
    occasion: string;
    weather?: string | null;
    exclude_outfit_ids?: string[];
    avoid_recent_days?: number;
  }): Promise<TodayOutfitResponse> {
    return request<TodayOutfitResponse>("/api/recommendations/today", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
  },

  getWearLogs(): Promise<WearLogSummaryResponse> {
    return request<WearLogSummaryResponse>("/api/wear-logs");
  },

  logWornOutfit(payload: {
    outfit_id: string;
    occasion: string;
    weather_condition?: string | null;
    notes?: string;
  }): Promise<WearLogRecord> {
    return request<WearLogRecord>("/api/wear-logs", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
  },

  deleteWearLog(logId: string): Promise<{ deleted: boolean; id: string }> {
    return request<{ deleted: boolean; id: string }>(`/api/wear-logs/${encodeURIComponent(logId)}`, {
      method: "DELETE",
    });
  },

  planTripCapsule(payload: {
    days: number;
    occasions: string[];
    weather?: string | null;
    packing_mode?: "balanced" | "light";
    laundry_available?: boolean;
    laundry_after_day?: number | null;
    allow_top_reuse?: boolean;
    must_pack_item_ids?: string[];
    excluded_item_ids?: string[];
    plan_seed?: number;
    avoid_plan_signature?: string | null;
  }): Promise<TripPlanResponse> {
    return request<TripPlanResponse>("/api/planner/trip", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
  },

  submitFeedback(
    outfitId: string,
    action: "like" | "dislike" | "clear",
    options?: { dislikeReason?: string; dislikeNote?: string }
  ): Promise<{ event_id: string; action: string }> {
    const body: Record<string, string> = { outfit_id: outfitId, action };
    if (options?.dislikeReason) {
      body.dislike_reason = options.dislikeReason;
      if (options.dislikeNote) body.dislike_note = options.dislikeNote;
    }
    return request<{ event_id: string; action: string }>("/api/feedback", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
  },

  generateControlledOutfit(payload: {
    occasion: string;
    weather?: string | null;
    locked_item_ids?: string[];
    excluded_item_ids?: string[];
    shown_outfit_ids?: string[];
    previous_outfit_id?: string | null;
    record_shown?: boolean;
  }): Promise<ControlledOutfitResponse> {
    return request<ControlledOutfitResponse>("/api/recommendations/controlled", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
  },

  replaceOutfitPiece(payload: {
    occasion: string;
    weather?: string | null;
    current_outfit_item_ids: string[];
    replace_item_id: string;
    locked_item_ids?: string[];
    excluded_item_ids?: string[];
    limit?: number;
  }): Promise<ReplacePieceResponse> {
    return request<ReplacePieceResponse>("/api/recommendations/replace-piece", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
  },

  clearShownHistory(occasion?: string): Promise<{ cleared: number }> {
    const qs = occasion ? `?occasion=${encodeURIComponent(occasion)}` : "";
    return request<{ cleared: number }>(`/api/recommendations/shown-history${qs}`, {
      method: "DELETE",
    });
  },

  getReliableGapsV2(occasion?: string): Promise<ReliableGapV2Response> {
    const qs = occasion ? `?occasion=${encodeURIComponent(occasion)}` : "";
    return request<ReliableGapV2Response>(`/api/gaps/v2${qs}`);
  },

  getCatalogMatches(occasion?: string, limit = 3): Promise<CatalogMatchesResponse> {
    const params = new URLSearchParams({ limit: String(limit) });
    if (occasion) params.set("occasion", occasion);
    return request<CatalogMatchesResponse>(`/api/catalog/matches?${params.toString()}`);
  },

  getSavedOutfits(): Promise<SavedOutfitRecord[]> {
    return request<SavedOutfitRecord[]>("/api/saved-outfits");
  },

  saveOutfit(payload: {
    outfit_id: string;
    occasion: string;
    name?: string;
    notes?: string;
  }): Promise<SavedOutfitRecord> {
    return request<SavedOutfitRecord>("/api/saved-outfits", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
  },

  updateSavedOutfit(
    savedId: string,
    payload: { name?: string; notes?: string }
  ): Promise<SavedOutfitRecord> {
    return request<SavedOutfitRecord>(`/api/saved-outfits/${encodeURIComponent(savedId)}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
  },

  deleteSavedOutfit(savedId: string): Promise<{ deleted: boolean; id: string }> {
    return request<{ deleted: boolean; id: string }>(
      `/api/saved-outfits/${encodeURIComponent(savedId)}`,
      { method: "DELETE" }
    );
  },

  getProjectStatus(): Promise<ProjectStatusResponse> {
    return request<ProjectStatusResponse>("/api/status");
  },

  // Admin APIs
  adminListUsers(params?: { q?: string; status?: string; kind?: string }): Promise<AdminUserSummary[]> {
    const search = new URLSearchParams();
    if (params?.q) search.set("q", params.q);
    if (params?.status) search.set("status", params.status);
    if (params?.kind) search.set("kind", params.kind);
    const qs = search.toString() ? `?${search.toString()}` : "";
    return request<AdminUserSummary[]>(`/api/admin/users${qs}`);
  },

  adminGetUserDetail(userId: string): Promise<AdminUserDetailResponse> {
    return request<AdminUserDetailResponse>(`/api/admin/users/${encodeURIComponent(userId)}`);
  },

  adminDisableUser(userId: string, reason: string): Promise<AdminUserSummary> {
    return request<AdminUserSummary>(`/api/admin/users/${encodeURIComponent(userId)}/disable`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ reason }),
    });
  },

  adminReactivateUser(userId: string, reason: string): Promise<AdminUserSummary> {
    return request<AdminUserSummary>(`/api/admin/users/${encodeURIComponent(userId)}/reactivate`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ reason }),
    });
  },

  adminListAudit(limit = 100): Promise<AdminAuditEventRecord[]> {
    return request<AdminAuditEventRecord[]>(`/api/admin/audit?limit=${limit}`);
  },

  adminGetStatus(): Promise<ProjectStatusResponse> {
    return request<ProjectStatusResponse>("/api/admin/status");
  },
};
