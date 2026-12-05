export interface ColorSwatch {
  L: number;
  a: number;
  b: number;
  proportion: number;
  hex: string;
  name: string;
}

export interface DemoTemplateSummary {
  id: string;
  name: string;
  subtitle: string;
  persona_note: string;
  default_occasion: string;
  accent_hint: string;
  item_count: number;
}

export interface UserPublic {
  id: string;
  name: string;
  email: string;
  role: "user" | "admin";
  account_kind: "registered" | "demo" | "legacy_archive";
  status: "active" | "disabled";
  default_occasion: string;
  preferred_occasions: string[];
  style_preferences: string[];
  avoided_colors?: string[];
  onboarding_completed?: boolean;
  demo_template_id: string | null;
  expires_at: string | null;
  created_at: string;
  last_login_at: string | null;
  wardrobe_count: number;
  saved_outfit_count: number;
  feedback_count: number;
}

export interface AuthSessionResponse {
  user: UserPublic;
  csrf_token: string;
  session_expires_at: string;
}

export interface GarmentItem {
  id: string;
  user_id: string;
  name: string;
  category: string;
  style_tags: string[];
  season_tags?: string[];
  photo_url: string;
  dominant_color_name: string;
  dominant_color_hex: string;
  color_palette: ColorSwatch[];
  color_extractor_version: string;
  category_source: string;
  predicted_category: string | null;
  prediction_confidence: number | null;
  width: number;
  height: number;
  created_at: string;
  updated_at: string;
}

export interface SampleGarmentOption {
  id: string;
  name: string;
  filename: string;
  suggested_category: string;
  hint: string;
  source_note: string;
  image_url: string;
  is_sample: boolean;
}

export type RecommendationViewMode = "model_rank" | "more_variety";

export interface PhotoInspectionResponse {
  valid: boolean;
  width: number;
  height: number;
  format: string;
  size_bytes: number;
  dominant_color_name: string;
  dominant_color_hex: string;
  color_palette: ColorSwatch[];
  color_extractor_version: string;
  garment_check_status?: "accepted" | "uncertain" | "rejected";
  garment_confidence?: number | null;
  garment_detector_model?: string | null;
  suggested_category: string | null;
  prediction_confidence: number | null;
  category_suggestion_source: string;
  requires_manual_confirmation: boolean;
  suggested_name?: string | null;
  suggested_style_tags?: string[];
  suggested_season_tags?: string[];
  suggestion_note?: string | null;
}

export interface OutfitPiece {
  id: string;
  name: string;
  category: string;
  photo_url: string | null;
  dominant_color_name: string;
  dominant_color_hex: string;
  missing_from_wardrobe?: boolean;
}

export interface PairwiseBreakdown {
  pair_id: string;
  left_item_id: string;
  right_item_id: string;
  left_name: string;
  right_name: string;
  score: number;
  color_harmony: number | null;
  category_rule_score: number;
}

export interface ScoreBreakdown {
  compatibility: number;
  compatibility_source: string;
  context: number | null;
  context_source: string;
  context_status?: string | null;
  preference: number | null;
  preference_method: string;
  preference_source: string;
  final: number;
  final_source: string;
  weights_used: Record<string, number>;
}

export interface RankedOutfitResponse {
  outfit_id: string;
  rank: number;
  model_rank?: number | null;
  display_rank?: number | null;
  template_id: string;
  pieces: OutfitPiece[];
  scores: ScoreBreakdown;
  feedback_action: "like" | "dislike" | null;
  is_saved: boolean;
  saved_outfit_record_id: string | null;
  pairwise: PairwiseBreakdown[];
  explanation: string;
  repeated_garment_names?: string[];
}

export interface AlternativeGap {
  category: string;
  label: string;
  unlocked_combinations: number;
  gap_score: number;
  existing_count: number;
  wus_score?: number | null;
}

export interface WardrobeGapSuggestion {
  has_gap: boolean;
  recommended_category: string | null;
  headline: string;
  plain_explanation: string;
  unlocked_combinations: number;
  baseline_combinations: number;
  projected_combinations: number;
  unlocked_templates: string[];
  gap_score: number | null;
  redundancy_score: number | null;
  wus_score?: number | null;
  wus_status?: string | null;
  wus_improves?: boolean | null;
  wus_config_ref?: string | null;
  wus_components?: Record<string, number>;
  wus_contributions?: Record<string, number>;
  wus_missing?: Array<{ component: string; reason: string }>;
  source_label: string;
  source_module: string;
  alternative_gaps: AlternativeGap[];
  recommended_colors?: string[];
  pairing_insight?: string | null;
}

export interface VarietyMetrics {
  unique_outfit_ids: number;
  unique_garments_shown: number;
  total_wardrobe_items: number;
  avg_shared_garments_per_pair: number;
  avg_jaccard_overlap: number;
}

export interface RecommendationResponse {
  user_id: string;
  occasion: string;
  occasion_label: string;
  scoring_label: string;
  total_valid_candidates: number;
  returned_count: number;
  outfits: RankedOutfitResponse[];
  gap: WardrobeGapSuggestion;
  empty_reason: string | null;
  missing_categories: string[];
  pipeline_summary: Record<string, string>;
  rerank_summary?: Record<string, unknown> | null;
  display_mode?: RecommendationViewMode;
  display_mode_label?: string;
  display_mode_note?: string | null;
  variety_metrics?: VarietyMetrics | null;
  anchor_item_id?: string | null;
  anchor_item_name?: string | null;
}

export interface TodayOutfitResponse {
  outfit: RankedOutfitResponse | null;
  occasion: string;
  occasion_label: string;
  weather: string | null;
  reason: string;
  weather_note: string | null;
  avoided_recent_count: number;
  total_candidates: number;
  pool_exhausted: boolean;
  already_worn_today: boolean;
}

export interface WearLogRecord {
  id: string;
  user_id: string;
  outfit_id: string;
  worn_date: string;
  occasion: string;
  weather_condition: string | null;
  item_ids: string[];
  pieces: OutfitPiece[];
  notes: string;
  created_at: string;
}

export interface WearStatsItem {
  item_id: string;
  name: string;
  category: string;
  photo_url: string;
  wear_count: number;
  last_worn_date: string | null;
}

export interface WearLogSummaryResponse {
  logs: WearLogRecord[];
  total_logs: number;
  worn_today_outfit_id: string | null;
  recent_outfit_ids: string[];
  most_worn: WearStatsItem[];
  never_worn_count: number;
  total_wardrobe_items: number;
}

export interface TripDayPlan {
  day: number;
  occasion: string;
  occasion_label: string;
  outfit: RankedOutfitResponse;
}

export interface TripPlanResponse {
  days: number;
  weather: string | null;
  packing_items: GarmentItem[];
  daily_plan: TripDayPlan[];
  total_packing_items: number;
  total_outfits_planned: number;
  reuse_ratio: number;
  coverage_note: string;
  missing_note: string | null;
}

export interface SavedOutfitRecord {
  id: string;
  user_id: string;
  outfit_id: string;
  name: string;
  occasion: string;
  template_id: string;
  notes: string;
  pieces: OutfitPiece[];
  has_missing_items: boolean;
  missing_item_names: string[];
  score_snapshot: Record<string, unknown>;
  created_at: string;
  updated_at: string;
}

export interface FeedbackHistoryItem {
  event_id: string;
  target_type: string;
  target_id: string;
  action: string;
  occurred_at: string;
  source: string;
}

export interface AdminUserSummary {
  id: string;
  name: string;
  email: string;
  role: "user" | "admin";
  account_kind: "registered" | "demo" | "legacy_archive";
  status: "active" | "disabled";
  disabled_reason: string | null;
  disabled_at: string | null;
  created_at: string;
  last_login_at: string | null;
  wardrobe_count: number;
  saved_outfit_count: number;
  feedback_count: number;
  active_sessions: number;
}

export interface AdminAuditEventRecord {
  id: string;
  admin_user_id: string;
  admin_name: string;
  admin_email: string;
  target_user_id: string;
  target_name: string;
  target_email: string;
  action: string;
  reason: string;
  occurred_at: string;
}

export interface AdminUserDetailResponse {
  user: AdminUserSummary;
  preferences: {
    default_occasion: string;
    preferred_occasions: string[];
    style_preferences: string[];
  };
  wardrobe_items: GarmentItem[];
  saved_outfits: SavedOutfitRecord[];
  feedback_events: FeedbackHistoryItem[];
  audit_events: AdminAuditEventRecord[];
}

export interface CapabilityStatusItem {
  id: string;
  milestone: string;
  name: string;
  status: "connected_wardiq" | "demo_rules" | "waiting_artifact";
  status_label: string;
  mode_tag?: "trained_provisional" | "rule_based" | "manual" | "demo_fallback" | "unavailable" | null;
  module_or_provider: string;
  detail: string;
}

export interface ProjectStatusResponse {
  app_name: string;
  adapter_path: string;
  adapter_provider: string;
  wardiq_package_installed: boolean;
  wardiq_package_path: string | null;
  category_checkpoint_active: boolean;
  category_checkpoint_note: string;
  storage_backend: string;
  schema_version: number;
  counts: Record<string, number>;
  capabilities: CapabilityStatusItem[];
  waiting_on_team: string[];
  m5_swap_instructions: string;
}

export interface CategoryMeta {
  id: string;
  label: string;
  template_active: boolean;
  description: string;
}

export interface OccasionMeta {
  id: string;
  label: string;
  description: string;
}

export interface WeatherConditionMeta {
  id: string;
  label: string;
  description: string;
}

export interface MetadataResponse {
  categories: CategoryMeta[];
  occasions: OccasionMeta[];
  style_tags: string[];
  weather_conditions?: WeatherConditionMeta[];
  avoidable_colors?: string[];
  demo_templates: DemoTemplateSummary[];
  upload_limits: {
    max_bytes: number;
    max_mb: number;
    allowed_formats: string[];
    min_width: number;
    min_height: number;
    max_width: number;
    max_height: number;
    max_items_per_user: number;
  };
  auth_policy: {
    min_password_length: number;
    max_password_length: number;
    demo_ttl_hours: number;
    email_recovery_available: boolean;
    email_recovery_note: string;
  };
}

export type ActiveTab = "recommendations" | "wardrobe" | "planner" | "saved" | "settings" | "status" | "admin";
