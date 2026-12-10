"""Pydantic v2 request and response schemas for WARDIQ Studio."""

from __future__ import annotations

from datetime import date
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator


class ColorSwatch(BaseModel):
    L: float
    a: float
    b: float
    proportion: float
    hex: str
    name: str


class DemoTemplateSummary(BaseModel):
    id: str
    name: str
    subtitle: str
    persona_note: str
    default_occasion: str
    accent_hint: str
    item_count: int


class UserPublic(BaseModel):
    id: str
    name: str
    email: str
    role: Literal["user", "admin"]
    account_kind: Literal["registered", "demo", "legacy_archive"]
    status: Literal["active", "disabled"]
    default_occasion: str
    preferred_occasions: list[str]
    style_preferences: list[str]
    avoided_colors: list[str] = Field(default_factory=list)
    onboarding_completed: bool = True
    max_budget_egp: int | None = None
    size_top: str | None = None
    size_bottom: str | None = None
    size_footwear: str | None = None
    shopping_preference: str = "no_preference"
    demo_template_id: str | None = None
    expires_at: str | None = None
    created_at: str
    last_login_at: str | None = None
    wardrobe_count: int = 0
    saved_outfit_count: int = 0
    feedback_count: int = 0


class AuthSessionResponse(BaseModel):
    user: UserPublic
    csrf_token: str
    session_expires_at: str


class RegisterRequest(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=1, max_length=256)


class LoginRequest(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=1, max_length=256)


class DemoStartRequest(BaseModel):
    template_id: str = Field(min_length=1, max_length=64)


class AccountUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=80)
    default_occasion: str | None = None
    preferred_occasions: list[str] | None = None
    style_preferences: list[str] | None = None
    avoided_colors: list[str] | None = None
    onboarding_completed: bool | None = None
    max_budget_egp: int | None = Field(default=None, ge=0, le=500000)
    size_top: str | None = Field(default=None, max_length=24)
    size_bottom: str | None = Field(default=None, max_length=24)
    size_footwear: str | None = Field(default=None, max_length=24)
    shopping_preference: str | None = Field(default=None, max_length=32)


class OnboardingRequest(BaseModel):
    default_occasion: str = Field(default="smart_casual", min_length=1, max_length=64)
    preferred_occasions: list[str] = Field(default_factory=lambda: ["smart_casual", "casual"])
    style_preferences: list[str] = Field(default_factory=list)
    avoided_colors: list[str] = Field(default_factory=list)
    skipped: bool = False


class ChangePasswordRequest(BaseModel):
    current_password: str = Field(min_length=1, max_length=256)
    new_password: str = Field(min_length=1, max_length=256)


class DeleteAccountRequest(BaseModel):
    password: str = Field(min_length=1, max_length=256)
    confirmation_text: str = Field(min_length=1, max_length=64)


class GarmentItem(BaseModel):
    id: str
    user_id: str
    name: str
    category: str
    subcategory: str | None = None
    availability: Literal["available", "laundry", "unavailable"] = "available"
    style_tags: list[str]
    season_tags: list[str] = Field(default_factory=list)
    photo_url: str
    image_sha256: str | None = None
    dominant_color_name: str
    dominant_color_hex: str
    color_palette: list[ColorSwatch]
    color_extractor_version: str
    color_region_method: str | None = "full_image"
    color_selection_mode: str | None = "legacy"
    color_warnings: list[str] = Field(default_factory=list)
    color_secondary: list[dict[str, Any]] = Field(default_factory=list)
    color_is_multicolour: bool = False
    color_user_corrected: bool = False
    color_crop_box: list[float] | None = None
    category_source: str
    predicted_category: str | None = None
    prediction_confidence: float | None = None
    recognition_model_version: str | None = None
    recognition_suggested_category: str | None = None
    recognition_suggested_subcategory: str | None = None
    recognition_confidence_band: str | None = None
    recognition_user_corrected: bool = False
    width: int
    height: int
    created_at: str
    updated_at: str


class GarmentUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=80)
    category: str | None = None
    subcategory: str | None = Field(default=None, max_length=64)
    availability: Literal["available", "laundry", "unavailable"] | None = None
    style_tags: list[str] | None = None
    season_tags: list[str] | None = None
    dominant_color_name: str | None = Field(default=None, min_length=1, max_length=40)
    dominant_color_hex: str | None = Field(default=None, min_length=7, max_length=7)


class ColorReanalyzeRequest(BaseModel):
    selected_region_id: str | None = Field(default=None, max_length=64)
    crop_box: list[float] | None = None
    apply: bool = False


class SampleGarmentOption(BaseModel):
    id: str
    name: str
    filename: str
    suggested_category: str
    hint: str
    source_note: str
    image_url: str
    is_sample: bool = True


class PhotoInspectionResponse(BaseModel):
    valid: bool
    width: int
    height: int
    format: str
    size_bytes: int
    dominant_color_name: str
    dominant_color_hex: str
    color_palette: list[ColorSwatch]
    color_extractor_version: str
    color_analysis: dict[str, Any] | None = None
    garment_check_status: Literal["accepted", "uncertain", "rejected"] = "accepted"
    garment_confidence: float | None = None
    garment_detector_model: str | None = None
    suggested_category: str | None = None
    prediction_confidence: float | None = None
    category_suggestion_source: str
    requires_manual_confirmation: bool = True
    suggested_name: str | None = None
    suggested_style_tags: list[str] = Field(default_factory=list)
    suggested_season_tags: list[str] = Field(default_factory=list)
    suggestion_note: str | None = None
    image_sha256: str | None = None
    duplicate_matches: list[dict[str, Any]] = Field(default_factory=list)
    recognition_v2: dict[str, Any] | None = None


class OutfitPiece(BaseModel):
    id: str
    name: str
    category: str
    photo_url: str | None = None
    dominant_color_name: str
    dominant_color_hex: str
    missing_from_wardrobe: bool = False


class PairwiseBreakdown(BaseModel):
    pair_id: str
    left_item_id: str
    right_item_id: str
    left_name: str
    right_name: str
    score: float
    color_harmony: float | None
    category_rule_score: float


class ScoreBreakdown(BaseModel):
    compatibility: float
    compatibility_source: str
    context: float | None
    context_source: str
    context_status: str | None = None
    preference: float | None
    preference_method: str
    preference_source: str
    final: float
    final_source: str
    weights_used: dict[str, float]


class RankedOutfitResponse(BaseModel):
    outfit_id: str
    rank: int
    model_rank: int | None = None
    display_rank: int | None = None
    template_id: str
    pieces: list[OutfitPiece]
    scores: ScoreBreakdown
    feedback_action: Literal["like", "dislike"] | None = None
    is_saved: bool = False
    saved_outfit_record_id: str | None = None
    pairwise: list[PairwiseBreakdown]
    explanation: str
    repeated_garment_names: list[str] = Field(default_factory=list)


class WardrobeGapSuggestion(BaseModel):
    has_gap: bool
    recommended_category: str | None = None
    headline: str
    plain_explanation: str
    unlocked_combinations: int
    baseline_combinations: int
    projected_combinations: int
    unlocked_templates: list[str]
    gap_score: float | None = None
    redundancy_score: float | None = None
    wus_score: float | None = None
    wus_status: str | None = None
    wus_improves: bool | None = None
    wus_config_ref: str | None = None
    wus_components: dict[str, float] = Field(default_factory=dict)
    wus_contributions: dict[str, float] = Field(default_factory=dict)
    wus_missing: list[dict[str, str]] = Field(default_factory=list)
    source_label: str
    source_module: str
    alternative_gaps: list[dict[str, Any]] = Field(default_factory=list)
    product_matching_records: list[dict[str, Any]] = Field(default_factory=list)
    recommended_colors: list[str] = Field(default_factory=list)
    pairing_insight: str | None = None


class RecommendationResponse(BaseModel):
    user_id: str
    occasion: str
    occasion_label: str
    scoring_label: str
    total_valid_candidates: int
    returned_count: int
    outfits: list[RankedOutfitResponse]
    gap: WardrobeGapSuggestion
    empty_reason: str | None = None
    missing_categories: list[str] = Field(default_factory=list)
    pipeline_summary: dict[str, str]
    rerank_summary: dict[str, Any] | None = None
    display_mode: Literal["model_rank", "more_variety"] = "model_rank"
    display_mode_label: str = "WARDIQ Model Rank (M3/M4)"
    display_mode_note: str | None = None
    variety_metrics: dict[str, Any] | None = None
    anchor_item_id: str | None = None
    anchor_item_name: str | None = None
    offset: int = 0
    has_more: bool = False
    coverage_meta: dict[str, Any] | None = None


class TodayOutfitRequest(BaseModel):
    occasion: str = Field(default="smart_casual", min_length=1, max_length=64)
    weather: str | None = None
    exclude_outfit_ids: list[str] = Field(default_factory=list)
    avoid_recent_days: int = Field(default=3, ge=0, le=30)


class TodayOutfitResponse(BaseModel):
    outfit: RankedOutfitResponse | None = None
    occasion: str
    occasion_label: str
    weather: str | None = None
    reason: str
    weather_note: str | None = None
    avoided_recent_count: int = 0
    total_candidates: int = 0
    pool_exhausted: bool = False
    already_worn_today: bool = False


class WearLogCreateRequest(BaseModel):
    outfit_id: str = Field(min_length=1, max_length=120)
    occasion: str = Field(min_length=1, max_length=64)
    weather_condition: str | None = None
    worn_date: str | None = None
    notes: str = Field(default="", max_length=240)

    @field_validator("worn_date")
    @classmethod
    def validate_worn_date(cls, value: str | None) -> str | None:
        if value is None:
            return None
        try:
            return date.fromisoformat(value.strip()).isoformat()
        except ValueError as exc:
            raise ValueError("Wear date must be a valid ISO calendar date.") from exc


class WearLogRecord(BaseModel):
    id: str
    user_id: str
    outfit_id: str
    worn_date: str
    occasion: str
    weather_condition: str | None = None
    item_ids: list[str]
    pieces: list[OutfitPiece]
    notes: str
    created_at: str
    duplicate_prevented: bool = False


class WearStatsItem(BaseModel):
    item_id: str
    name: str
    category: str
    photo_url: str
    wear_count: int
    last_worn_date: str | None = None


class WearLogSummaryResponse(BaseModel):
    logs: list[WearLogRecord]
    total_logs: int
    worn_today_outfit_id: str | None = None
    recent_outfit_ids: list[str] = Field(default_factory=list)
    most_worn: list[WearStatsItem] = Field(default_factory=list)
    never_worn_count: int = 0
    total_wardrobe_items: int = 0


class TripPlanRequest(BaseModel):
    days: int = Field(default=3, ge=1, le=14)
    occasions: list[str] = Field(default_factory=lambda: ["smart_casual"])
    weather: str | None = None
    packing_mode: Literal["balanced", "light"] = "balanced"
    laundry_available: bool = False
    laundry_after_day: int | None = Field(default=None, ge=1, le=13)
    allow_top_reuse: bool = False
    must_pack_item_ids: list[str] = Field(default_factory=list)
    excluded_item_ids: list[str] = Field(default_factory=list)
    plan_seed: int = Field(default=0, ge=0, le=1000)
    avoid_plan_signature: str | None = Field(default=None, max_length=64)


class TripDayPlan(BaseModel):
    day: int
    occasion: str
    occasion_label: str
    outfit: RankedOutfitResponse


class TripPlanResponse(BaseModel):
    days: int
    weather: str | None = None
    packing_items: list[GarmentItem]
    daily_plan: list[TripDayPlan]
    total_packing_items: int
    total_outfits_planned: int
    reuse_ratio: float
    coverage_note: str
    missing_note: str | None = None
    status: Literal["complete", "incomplete", "conflict", "empty"] = "complete"
    packing_mode: Literal["balanced", "light"] = "balanced"
    laundry_available: bool = False
    laundry_after_day: int | None = None
    allow_top_reuse: bool = False
    must_pack_item_ids: list[str] = Field(default_factory=list)
    excluded_item_ids: list[str] = Field(default_factory=list)
    uncovered_days: list[int] = Field(default_factory=list)
    missing_requirements: list[str] = Field(default_factory=list)
    unavoidable_reuse_notes: list[str] = Field(default_factory=list)
    relaxation_options: list[dict[str, str]] = Field(default_factory=list)
    garment_usage: list[dict[str, Any]] = Field(default_factory=list)
    planning_assumptions: list[str] = Field(default_factory=list)
    diversity_metrics: dict[str, Any] = Field(default_factory=dict)
    plan_signature: str = ""
    weather_note: str | None = None
    plan_seed: int = 0


class FeedbackRequest(BaseModel):
    outfit_id: str = Field(min_length=1, max_length=120)
    action: Literal["like", "dislike", "clear"]
    dislike_reason: str | None = Field(default=None, max_length=64)
    dislike_note: str = Field(default="", max_length=240)


class FeedbackResponse(BaseModel):
    event_id: str
    user_id: str
    outfit_id: str
    action: str
    occurred_at: str


class SaveOutfitRequest(BaseModel):
    outfit_id: str = Field(min_length=1, max_length=120)
    occasion: str = Field(min_length=1, max_length=64)
    name: str | None = Field(default=None, max_length=100)
    notes: str = Field(default="", max_length=300)


class SavedOutfitUpdateRequest(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=100)
    notes: str | None = Field(default=None, max_length=300)


class SavedOutfitRecord(BaseModel):
    id: str
    user_id: str
    outfit_id: str
    name: str
    occasion: str
    template_id: str
    notes: str
    pieces: list[OutfitPiece]
    has_missing_items: bool
    missing_item_names: list[str]
    score_snapshot: dict[str, Any]
    created_at: str
    updated_at: str


class FeedbackHistoryItem(BaseModel):
    event_id: str
    target_type: str
    target_id: str
    action: str
    occurred_at: str
    source: str


class AdminUserSummary(BaseModel):
    id: str
    name: str
    email: str
    role: Literal["user", "admin"]
    account_kind: Literal["registered", "demo", "legacy_archive"]
    status: Literal["active", "disabled"]
    disabled_reason: str | None = None
    disabled_at: str | None = None
    created_at: str
    last_login_at: str | None = None
    wardrobe_count: int
    saved_outfit_count: int
    feedback_count: int
    active_sessions: int


class AdminAuditEventRecord(BaseModel):
    id: str
    admin_user_id: str
    admin_name: str
    admin_email: str
    target_user_id: str
    target_name: str
    target_email: str
    action: str
    reason: str
    occurred_at: str


class AdminUserDetailResponse(BaseModel):
    user: AdminUserSummary
    preferences: dict[str, Any]
    wardrobe_items: list[GarmentItem]
    saved_outfits: list[SavedOutfitRecord]
    feedback_events: list[FeedbackHistoryItem]
    audit_events: list[AdminAuditEventRecord]


class AdminDisableAccountRequest(BaseModel):
    reason: str = Field(min_length=3, max_length=300)


class AdminReactivateAccountRequest(BaseModel):
    reason: str = Field(default="Reactivated by administrator", min_length=3, max_length=300)


class CapabilityStatusItem(BaseModel):
    id: str
    milestone: str
    name: str
    status: Literal["connected_wardiq", "demo_rules", "waiting_artifact"]
    status_label: str
    mode_tag: (
        Literal["trained_provisional", "rule_based", "manual", "demo_fallback", "unavailable"]
        | None
    ) = None
    module_or_provider: str
    detail: str


class ProjectStatusResponse(BaseModel):
    app_name: str
    adapter_path: str
    adapter_provider: str
    wardiq_package_installed: bool
    wardiq_package_path: str | None
    category_checkpoint_active: bool
    category_checkpoint_note: str
    storage_backend: str
    schema_version: int
    counts: dict[str, int]
    capabilities: list[CapabilityStatusItem]
    waiting_on_team: list[str]
    m5_swap_instructions: str


class MetadataResponse(BaseModel):
    categories: list[dict[str, Any]]
    subcategories: list[dict[str, str]] = Field(default_factory=list)
    occasions: list[dict[str, str]]
    style_tags: list[str]
    weather_conditions: list[dict[str, str]] = Field(default_factory=list)
    avoidable_colors: list[str] = Field(default_factory=list)
    color_presets: list[dict[str, str]] = Field(default_factory=list)
    availability_states: list[dict[str, str]] = Field(default_factory=list)
    shopping_preferences: list[dict[str, str]] = Field(default_factory=list)
    dislike_reasons: list[dict[str, str]] = Field(default_factory=list)
    feature_flags: dict[str, bool] = Field(default_factory=dict)
    demo_templates: list[DemoTemplateSummary]
    upload_limits: dict[str, Any]
    auth_policy: dict[str, Any]


# ----------------------------------------------------------------------
# Studio v2 Schemas: Controlled Outfits, Replacements, Gap v2, Catalog, Weather
# ----------------------------------------------------------------------
class ControlledOutfitRequest(BaseModel):
    occasion: str = Field(default="smart_casual", min_length=1, max_length=64)
    weather: str | None = None
    locked_item_ids: list[str] = Field(default_factory=list)
    excluded_item_ids: list[str] = Field(default_factory=list)
    shown_outfit_ids: list[str] = Field(default_factory=list)
    previous_outfit_id: str | None = None
    record_shown: bool = True


class ControlledOutfitResponse(BaseModel):
    outfit: RankedOutfitResponse | None = None
    occasion: str
    occasion_label: str
    weather: str | None = None
    weather_note: str | None = None
    selection_policy: str
    status: Literal["ok", "conflict", "exhausted", "empty"]
    message: str
    why_this_outfit: str | None = None
    blocking_constraint: str | None = None
    relaxation_suggestions: list[str] = Field(default_factory=list)
    eligible_candidate_count: int = 0
    total_candidate_count: int = 0
    candidate_pool_capped: bool = False
    candidate_pool_cap: int = 250
    core_changed_from_previous: bool | None = None
    locked_item_ids: list[str] = Field(default_factory=list)
    excluded_item_ids: list[str] = Field(default_factory=list)
    unavailable_excluded_count: int = 0
    persisted_shown_count: int = 0


class ReplacePieceRequest(BaseModel):
    occasion: str = Field(default="smart_casual", min_length=1, max_length=64)
    weather: str | None = None
    current_outfit_item_ids: list[str] = Field(min_length=2, max_length=6)
    replace_item_id: str = Field(min_length=1, max_length=64)
    locked_item_ids: list[str] = Field(default_factory=list)
    excluded_item_ids: list[str] = Field(default_factory=list)
    limit: int = Field(default=3, ge=1, le=5)


class ReplacementOptionResponse(BaseModel):
    replacement_item: OutfitPiece
    outfit: RankedOutfitResponse
    score_delta: float
    reason: str


class ReplacePieceResponse(BaseModel):
    status: Literal["ok", "conflict", "no_alternatives"]
    message: str
    replaced_item_id: str
    replaced_category: str | None = None
    weather: str | None = None
    weather_note: str | None = None
    alternatives: list[ReplacementOptionResponse] = Field(default_factory=list)
    blocking_constraint: str | None = None


class CatalogBrandUpsertRequest(BaseModel):
    id: str = Field(min_length=2, max_length=64)
    name: str = Field(min_length=1, max_length=120)
    domain: str = Field(min_length=3, max_length=120)
    homepage_url: str = Field(min_length=8, max_length=300)
    status: Literal["pending_review", "approved_active", "inactive"] = "pending_review"
    access_basis: str = Field(default="unverified", max_length=120)
    permission_note: str = Field(default="", max_length=400)
    caution_note: str = Field(default="", max_length=400)


class CatalogVariantInput(BaseModel):
    variant_key: str = Field(min_length=1, max_length=120)
    size_label: str = Field(min_length=1, max_length=32)
    price_amount: float | None = Field(default=None, ge=0)
    currency: str | None = Field(default=None, max_length=12)
    availability: Literal["in_stock", "out_of_stock", "unknown", "stale"] = "unknown"
    verified_at: str | None = None


class CatalogProductImportRequest(BaseModel):
    brand_id: str = Field(min_length=2, max_length=64)
    external_id: str = Field(min_length=1, max_length=120)
    title: str = Field(min_length=1, max_length=180)
    product_url: str = Field(min_length=8, max_length=400)
    image_url: str | None = Field(default=None, max_length=400)
    image_permission_basis: str | None = Field(default=None, max_length=120)
    source_category: str = Field(min_length=1, max_length=120)
    mapped_category: str = Field(min_length=1, max_length=64)
    mapped_subcategory: str | None = Field(default=None, max_length=64)
    color_name: str = Field(default="Unknown", max_length=64)
    retailer_classification: Literal["menswear", "womenswear", "unisex", "unspecified"] = (
        "unspecified"
    )
    size_guide_url: str | None = Field(default=None, max_length=400)
    price_excludes_delivery: bool = True
    is_synthetic_fixture: bool = False
    is_active: bool = True
    source_provenance: str = Field(default="admin_manual_import", max_length=160)
    import_mode: Literal["authoritative_snapshot", "incremental"] = "authoritative_snapshot"
    verified_at: str | None = None
    variants: list[CatalogVariantInput] = Field(min_length=1)


class CatalogProductStatusUpdateRequest(BaseModel):
    is_active: bool
    review_status: Literal["verified", "needs_review", "rejected"] | None = None


class CatalogBrandLinkOnlyReviewRequest(BaseModel):
    link_only_status: Literal["approved_link_only", "needs_review", "inactive"]
    link_only_review_basis: str = Field(default="", max_length=600)
    egypt_origin_basis: str | None = Field(default=None, max_length=400)
    terms_checked_at: str | None = Field(default=None, max_length=32)


class CatalogLinkOnlyProductImportRequest(BaseModel):
    brand_id: str = Field(min_length=2, max_length=64)
    external_id: str = Field(min_length=1, max_length=120)
    title: str = Field(min_length=1, max_length=180)
    product_url: str = Field(min_length=8, max_length=400)
    image_url: str | None = Field(default=None, max_length=400)
    source_category: str = Field(default="", max_length=120)
    mapped_category: str = Field(min_length=1, max_length=64)
    mapped_subcategory: str | None = Field(default=None, max_length=64)
    color_name: str = Field(default="Unknown", max_length=64)
    retailer_classification: Literal["menswear", "womenswear", "unisex", "unspecified"] = (
        "unspecified"
    )
    price_amount: float | None = Field(default=None, ge=0)
    currency: str | None = Field(default=None, max_length=12)
    price_excludes_delivery: bool = True
    stock_status: Literal["unknown", "in_stock", "out_of_stock"] = "unknown"
    review_status: Literal["verified", "needs_review", "rejected"] = "verified"
    review_basis: str = Field(default="", max_length=500)
    is_synthetic_fixture: bool = False
    is_active: bool = True
    source_provenance: str = Field(default="admin_link_only_import", max_length=160)
    verified_at: str | None = None


class WeatherForecastResponse(BaseModel):
    status: str
    source: str
    live_weather_enabled: bool
    city: str | None = None
    country: str | None = None
    timezone: str | None = None
    units: str = "metric"
    temperature_c: float | None = None
    weather_condition: str | None = None
    fetched_at: str | None = None
    expires_at: str | None = None
    is_stale: bool = False
    note: str
