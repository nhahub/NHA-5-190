"""FastAPI application for WARDIQ Studio with Auth, Private Wardrobes, Isolated Demos, and Admin."""

from __future__ import annotations

import hashlib
import json
import logging
import sqlite3
from contextlib import asynccontextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import urlparse
from uuid import uuid4

from fastapi import (
    Depends,
    FastAPI,
    File,
    Form,
    HTTPException,
    Query,
    Request,
    Response,
    UploadFile,
)
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from app.config import (
    ALLOWED_IMAGE_FORMATS,
    AVOIDABLE_COLOR_OPTIONS,
    DB_PATH,
    DEMO_UPLOAD_SAMPLE_BY_ID,
    DEMO_UPLOAD_SAMPLES,
    DEMO_UPLOAD_SAMPLES_DIR,
    DISLIKE_REASON_CODES,
    FEATURE_V2_CATALOG,
    FEATURE_V2_GAP_ANALYSIS,
    FEATURE_V2_LIVE_WEATHER,
    FEATURE_V2_RECOGNITION,
    GARMENT_AVAILABILITY_OPTIONS,
    MAX_IMAGE_HEIGHT,
    MAX_IMAGE_WIDTH,
    MAX_UPLOAD_BYTES,
    MAX_WARDROBE_ITEMS_PER_USER,
    MIN_IMAGE_HEIGHT,
    MIN_IMAGE_WIDTH,
    OCCASIONS,
    SHOPPING_PREFERENCE_OPTIONS,
    STORAGE_BACKEND,
    STORAGE_DIR,
    STYLE_TAG_OPTIONS,
    SUBCATEGORY_OPTIONS,
    SUBCATEGORY_TO_CATEGORY,
    VALID_AVAILABILITY_IDS,
    VALID_CATEGORY_IDS,
    VALID_DISLIKE_REASON_IDS,
    VALID_OCCASION_IDS,
    VALID_SHOPPING_PREFERENCE_IDS,
    VALID_SUBCATEGORY_IDS,
    VALID_WEATHER_IDS,
    WARDIQ_CATEGORIES,
    WEATHER_CONDITIONS,
    SecuritySettings,
    load_security_settings,
)
from app.db import _UNSET, StudioDatabase
from app.image_service import (
    PhotoValidationError,
    encode_garment_jpeg,
    validate_and_decode_photo,
)
from app.ml_extensions.garment_color import (
    MANUAL_COLOR_PRESETS,
    build_manual_color_swatch,
    normalize_crop_box,
)
from app.pipeline_adapter import WardiqPipelineAdapter
from app.schemas import (
    AccountUpdateRequest,
    AdminAuditEventRecord,
    AdminDisableAccountRequest,
    AdminReactivateAccountRequest,
    AdminUserDetailResponse,
    AdminUserSummary,
    AuthSessionResponse,
    CatalogBrandLinkOnlyReviewRequest,
    CatalogBrandUpsertRequest,
    CatalogLinkOnlyProductImportRequest,
    CatalogProductImportRequest,
    CatalogProductStatusUpdateRequest,
    ChangePasswordRequest,
    ColorReanalyzeRequest,
    ControlledOutfitRequest,
    DeleteAccountRequest,
    DemoStartRequest,
    DemoTemplateSummary,
    FeedbackHistoryItem,
    FeedbackRequest,
    FeedbackResponse,
    GarmentItem,
    GarmentUpdateRequest,
    LoginRequest,
    MetadataResponse,
    OnboardingRequest,
    PhotoInspectionResponse,
    ProjectStatusResponse,
    RecommendationResponse,
    RegisterRequest,
    ReplacePieceRequest,
    SampleGarmentOption,
    SavedOutfitRecord,
    SavedOutfitUpdateRequest,
    SaveOutfitRequest,
    TodayOutfitRequest,
    TodayOutfitResponse,
    TripPlanRequest,
    TripPlanResponse,
    UserPublic,
    WearLogCreateRequest,
    WearLogRecord,
    WearLogSummaryResponse,
    WearStatsItem,
)
from app.security import (
    generate_opaque_token,
    hash_password,
    hash_session_token,
    normalize_email,
    utc_now_iso,
    validate_password_policy,
    verify_csrf_token,
    verify_password,
)
from app.seed_data import (
    DEMO_TEMPLATE_BY_ID,
    cleanup_expired_demo_sessions,
    create_isolated_demo_user,
    list_demo_template_summaries,
    reset_or_switch_demo_user,
)
from app.storage import PhotoStorage, StorageError, create_photo_storage
from app.v2_catalog import (
    CatalogValidationError,
    delete_catalog_product,
    import_catalog_products,
    import_link_only_products,
    list_catalog_brands,
    match_catalog_products_to_gap,
    seed_candidate_brands,
    set_catalog_product_status,
    update_brand_link_only_review,
    upsert_catalog_brand,
)
from app.v2_gap_analysis import analyze_reliable_wardrobe_gaps
from app.v2_outfit_controls import generate_controlled_outfit, replace_single_piece
from app.v2_recognition import get_garment_identity_recognizer
from app.v2_trip_planner import plan_realistic_trip
from app.v2_weather import resolve_weather

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("wardiq_studio")


@dataclass(frozen=True)
class AuthContext:
    user: dict[str, Any]
    session: dict[str, Any]


def _public_user(user: dict[str, Any]) -> UserPublic:
    return UserPublic(
        id=user["id"],
        name=user["name"],
        email=user["email"],
        role=user["role"],
        account_kind=user["account_kind"],
        status=user["status"],
        default_occasion=user["default_occasion"],
        preferred_occasions=user["preferred_occasions"],
        style_preferences=user["style_preferences"],
        avoided_colors=user.get("avoided_colors", []),
        onboarding_completed=bool(user.get("onboarding_completed", True)),
        max_budget_egp=user.get("max_budget_egp"),
        size_top=user.get("size_top"),
        size_bottom=user.get("size_bottom"),
        size_footwear=user.get("size_footwear"),
        shopping_preference=user.get("shopping_preference", "no_preference"),
        demo_template_id=user.get("demo_template_id"),
        expires_at=user.get("expires_at"),
        created_at=user["created_at"],
        last_login_at=user.get("last_login_at"),
        wardrobe_count=user.get("wardrobe_count", 0),
        saved_outfit_count=user.get("saved_outfit_count", 0),
        feedback_count=user.get("feedback_count", 0),
    )


def _admin_user_summary(user: dict[str, Any]) -> AdminUserSummary:
    return AdminUserSummary(
        id=user["id"],
        name=user["name"],
        email=user["email"],
        role=user["role"],
        account_kind=user["account_kind"],
        status=user["status"],
        disabled_reason=user.get("disabled_reason"),
        disabled_at=user.get("disabled_at"),
        created_at=user["created_at"],
        last_login_at=user.get("last_login_at"),
        wardrobe_count=user.get("wardrobe_count", 0),
        saved_outfit_count=user.get("saved_outfit_count", 0),
        feedback_count=user.get("feedback_count", 0),
        active_sessions=user.get("active_sessions", 0),
    )


def _client_ip(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for", "").split(",")[0].strip()
    if forwarded:
        return forwarded[:64]
    if request.client and request.client.host:
        return str(request.client.host)[:64]
    return "127.0.0.1"


def create_app(
    *,
    db_path: Path = DB_PATH,
    storage_dir: Path = STORAGE_DIR,
    storage_backend: str = STORAGE_BACKEND,
    checkpoint_path: str | None = None,
    security_settings: SecuritySettings | None = None,
    photo_storage: PhotoStorage | None = None,
) -> FastAPI:
    """App factory supporting local server, future Azure deployment, and isolated pytest runs."""
    settings = security_settings or load_security_settings()
    db = StudioDatabase(db_path=db_path, auto_migrate=True)
    seed_candidate_brands(db)
    storage = photo_storage or create_photo_storage(storage_backend, Path(storage_dir))
    adapter = (
        WardiqPipelineAdapter(checkpoint_path=checkpoint_path)
        if checkpoint_path is not None
        else WardiqPipelineAdapter()
    )

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        cleaned = cleanup_expired_demo_sessions(db, storage)
        if cleaned["removed_demo_accounts"] > 0:
            logger.info("Cleaned up expired demo sessions on startup: %s", cleaned)
        yield

    app = FastAPI(
        title="WARDIQ Studio API",
        version="2.0.0",
        description=(
            "Local presentation backend with private accounts, isolated demos, and admin dashboard."
        ),
        lifespan=lifespan,
    )

    app.state.db = db
    app.state.storage = storage
    app.state.adapter = adapter
    app.state.security = settings

    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(settings.cors_origins),
        allow_credentials=True,
        allow_methods=["GET", "POST", "PATCH", "PUT", "DELETE", "OPTIONS"],
        allow_headers=["Content-Type", settings.csrf_header_name],
    )

    @app.exception_handler(Exception)
    async def unhandled_exception_handler(_request: Request, exc: Exception) -> JSONResponse:
        logger.exception("Unhandled error in WARDIQ Studio API: %s", exc)
        return JSONResponse(
            status_code=500,
            content={"detail": "An unexpected server error occurred. Please try again."},
        )

    def _set_session_cookie(response: Response, raw_token: str, *, ttl_hours: int) -> None:
        response.set_cookie(
            key=settings.cookie_name,
            value=raw_token,
            httponly=True,
            secure=settings.cookie_secure,
            samesite=settings.cookie_samesite,  # type: ignore[arg-type]
            max_age=ttl_hours * 3600,
            path="/",
        )

    def _clear_session_cookie(response: Response) -> None:
        response.delete_cookie(
            key=settings.cookie_name,
            httponly=True,
            secure=settings.cookie_secure,
            samesite=settings.cookie_samesite,  # type: ignore[arg-type]
            path="/",
        )

    def _issue_session(
        request: Request,
        response: Response,
        user: dict[str, Any],
        *,
        session_kind: str,
        ttl_hours: int,
    ) -> AuthSessionResponse:
        # Rotate any existing session bound to the incoming cookie
        existing_cookie = request.cookies.get(settings.cookie_name)
        if existing_cookie:
            old_hash = hash_session_token(existing_cookie, settings.session_secret)
            old_session = db.get_session_by_token_hash(old_hash)
            if old_session:
                db.revoke_session(old_session["id"], reason="session_rotated")

        raw_token = generate_opaque_token()
        token_hash = hash_session_token(raw_token, settings.session_secret)
        csrf_token = generate_opaque_token()
        session = db.create_session(
            user_id=user["id"],
            token_hash=token_hash,
            csrf_token=csrf_token,
            session_kind=session_kind,
            ttl_hours=ttl_hours,
            user_agent=request.headers.get("user-agent"),
            ip_address=_client_ip(request),
        )
        _set_session_cookie(response, raw_token, ttl_hours=ttl_hours)
        fresh_user = db.get_user_by_id(user["id"]) or user
        return AuthSessionResponse(
            user=_public_user(fresh_user),
            csrf_token=csrf_token,
            session_expires_at=session["expires_at"],
        )

    def _check_origin_header(request: Request) -> None:
        origin = request.headers.get("origin")
        if not origin:
            return
        allowed = set(settings.cors_origins)
        # Also allow same-host backend origin for direct calls
        parsed = urlparse(str(request.base_url))
        allowed.add(f"{parsed.scheme}://{parsed.netloc}")
        if origin not in allowed:
            raise HTTPException(
                status_code=403,
                detail={"message": "Request origin is not permitted.", "code": "origin_rejected"},
            )

    def require_auth(request: Request, response: Response) -> AuthContext:
        raw_token = request.cookies.get(settings.cookie_name)
        if not raw_token:
            raise HTTPException(
                status_code=401,
                detail="Please sign in to continue.",
                headers={"X-Auth-Code": "unauthenticated"},
            )
        token_hash = hash_session_token(raw_token, settings.session_secret)
        session = db.get_session_by_token_hash(token_hash)
        if session is None:
            _clear_session_cookie(response)
            raise HTTPException(
                status_code=401,
                detail="Your session is no longer valid. Please sign in again.",
                headers={"X-Auth-Code": "session_expired"},
            )

        if session["revoked_at"] is not None:
            _clear_session_cookie(response)
            if session.get("revoked_reason") == "account_disabled":
                raise HTTPException(
                    status_code=403,
                    detail="This account has been disabled by an administrator.",
                    headers={"X-Auth-Code": "account_disabled"},
                )
            raise HTTPException(
                status_code=401,
                detail="Your session has ended. Please sign in again.",
                headers={"X-Auth-Code": "session_revoked"},
            )

        if db.is_session_expired(session):
            db.revoke_session(session["id"], reason="expired")
            _clear_session_cookie(response)
            raise HTTPException(
                status_code=401,
                detail="Your session has expired. Please sign in again.",
                headers={"X-Auth-Code": "session_expired"},
            )

        user = db.get_user_by_id(session["user_id"])
        if user is None:
            db.revoke_session(session["id"], reason="account_deleted")
            _clear_session_cookie(response)
            raise HTTPException(
                status_code=401,
                detail="This account is no longer available.",
                headers={"X-Auth-Code": "session_expired"},
            )

        if user["status"] != "active":
            db.revoke_all_user_sessions(user["id"], reason="account_disabled")
            _clear_session_cookie(response)
            raise HTTPException(
                status_code=403,
                detail="This account has been disabled by an administrator.",
                headers={"X-Auth-Code": "account_disabled"},
            )

        # Enforce CSRF synchronizer token on every state-changing authenticated request
        if request.method in {"POST", "PUT", "PATCH", "DELETE"}:
            _check_origin_header(request)
            provided_csrf = request.headers.get(settings.csrf_header_name)
            if not verify_csrf_token(session["csrf_token"], provided_csrf):
                raise HTTPException(
                    status_code=403,
                    detail=(
                        "Security verification (CSRF token) failed. Refresh the page and try again."
                    ),
                    headers={"X-Auth-Code": "csrf_failed"},
                )

        db.touch_session(session["id"])
        return AuthContext(user=user, session=session)

    def require_admin(auth: AuthContext = Depends(require_auth)) -> AuthContext:
        if auth.user["role"] != "admin" or auth.user["account_kind"] != "registered":
            raise HTTPException(
                status_code=403,
                detail="Administrator privileges are required for this action.",
            )
        return auth

    def _parse_raw_tag_list(raw_tags: str | None) -> list[str]:
        if not raw_tags:
            return []
        raw_tags = raw_tags.strip()
        if not raw_tags:
            return []
        try:
            parsed = json.loads(raw_tags)
            if isinstance(parsed, list):
                return sorted(set(str(t).strip() for t in parsed if str(t).strip()))
            return [str(parsed).strip()]
        except json.JSONDecodeError:
            return sorted(set(t.strip() for t in raw_tags.split(",") if t.strip()))

    def _parse_style_tags(raw_tags: str | None) -> list[str]:
        return [t for t in _parse_raw_tag_list(raw_tags) if t in STYLE_TAG_OPTIONS]

    # ------------------------------------------------------------------
    # Public Health & Metadata
    # ------------------------------------------------------------------
    @app.get("/api/health")
    def health() -> dict[str, Any]:
        return {
            "status": "ok",
            "schema_version": db.schema_version,
            "storage_backend": storage.backend_name,
        }

    @app.get("/api/metadata", response_model=MetadataResponse)
    def get_metadata() -> MetadataResponse:
        return MetadataResponse(
            categories=WARDIQ_CATEGORIES,
            subcategories=SUBCATEGORY_OPTIONS,
            occasions=OCCASIONS,
            style_tags=STYLE_TAG_OPTIONS,
            weather_conditions=WEATHER_CONDITIONS,
            avoidable_colors=AVOIDABLE_COLOR_OPTIONS,
            color_presets=[{"name": name, "hex": hx} for name, hx in MANUAL_COLOR_PRESETS.items()],
            availability_states=GARMENT_AVAILABILITY_OPTIONS,
            shopping_preferences=SHOPPING_PREFERENCE_OPTIONS,
            dislike_reasons=DISLIKE_REASON_CODES,
            feature_flags={
                "v2_recognition": FEATURE_V2_RECOGNITION,
                "v2_gap_analysis": FEATURE_V2_GAP_ANALYSIS,
                "v2_catalog": FEATURE_V2_CATALOG,
                "v2_live_weather": FEATURE_V2_LIVE_WEATHER,
            },
            demo_templates=[DemoTemplateSummary(**t) for t in list_demo_template_summaries()],
            upload_limits={
                "max_bytes": MAX_UPLOAD_BYTES,
                "max_mb": MAX_UPLOAD_BYTES // (1024 * 1024),
                "allowed_formats": list(ALLOWED_IMAGE_FORMATS),
                "min_width": MIN_IMAGE_WIDTH,
                "min_height": MIN_IMAGE_HEIGHT,
                "max_width": MAX_IMAGE_WIDTH,
                "max_height": MAX_IMAGE_HEIGHT,
                "max_items_per_user": MAX_WARDROBE_ITEMS_PER_USER,
            },
            auth_policy={
                "min_password_length": settings.min_password_length,
                "max_password_length": settings.max_password_length,
                "demo_ttl_hours": settings.demo_ttl_hours,
                "email_recovery_available": False,
                "email_recovery_note": (
                    "Self-service email password recovery is planned for a later release. "
                    "For local demos, an administrator can reset passwords via the backend CLI."
                ),
            },
        )

    @app.get("/api/demo/templates", response_model=list[DemoTemplateSummary])
    def list_demo_templates() -> list[DemoTemplateSummary]:
        return [DemoTemplateSummary(**t) for t in list_demo_template_summaries()]

    # ------------------------------------------------------------------
    # Authentication & Temporary Isolated Demo Entry
    # ------------------------------------------------------------------
    @app.post("/api/auth/register", response_model=AuthSessionResponse, status_code=201)
    def register(
        payload: RegisterRequest, request: Request, response: Response
    ) -> AuthSessionResponse:
        _check_origin_header(request)
        clean_name = payload.name.strip()
        if not clean_name:
            raise HTTPException(status_code=400, detail="Please enter your name.")

        try:
            email_norm, email_display = normalize_email(payload.email)
            validate_password_policy(payload.password, settings)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        pw_hash = hash_password(payload.password)
        user_id = f"usr_{uuid4().hex[:14]}"
        try:
            user = db.create_user(
                user_id=user_id,
                name=clean_name,
                email_normalized=email_norm,
                email_display=email_display,
                password_hash=pw_hash,
                role="user",  # Registration ALWAYS creates a normal user account
                account_kind="registered",
                onboarding_completed=False,
            )
        except sqlite3.IntegrityError as exc:
            raise HTTPException(
                status_code=409,
                detail="An account with this email address already exists. Try signing in instead.",
            ) from exc

        db.update_last_login(user["id"])
        return _issue_session(
            request,
            response,
            user,
            session_kind="user",
            ttl_hours=settings.session_ttl_hours,
        )

    @app.post("/api/auth/login", response_model=AuthSessionResponse)
    def login(payload: LoginRequest, request: Request, response: Response) -> AuthSessionResponse:
        _check_origin_header(request)
        ip = _client_ip(request)
        try:
            email_norm, _ = normalize_email(payload.email)
        except ValueError:
            email_norm = (payload.email or "").strip().lower() or "invalid"

        rate_key = f"{ip}:{email_norm}"
        key_fails, ip_fails = db.count_recent_failed_logins(
            rate_key=rate_key,
            ip_address=ip,
            window_seconds=settings.login_rate_limit_window_seconds,
        )
        if (
            key_fails >= settings.login_rate_limit_max
            or ip_fails >= settings.login_rate_limit_ip_max
        ):
            raise HTTPException(
                status_code=429,
                detail=(
                    "Too many failed sign-in attempts. Please wait a few minutes before trying "
                    "again."
                ),
                headers={"Retry-After": str(settings.login_rate_limit_window_seconds)},
            )

        user = db.get_user_by_email(email_norm)
        generic_error = "Invalid email or password."

        if user is None or user["account_kind"] != "registered":
            db.record_login_attempt(rate_key=rate_key, ip_address=ip, succeeded=False)
            raise HTTPException(status_code=401, detail=generic_error)

        valid_pw, needs_rehash = verify_password(user["password_hash"], payload.password)
        if not valid_pw:
            db.record_login_attempt(rate_key=rate_key, ip_address=ip, succeeded=False)
            raise HTTPException(status_code=401, detail=generic_error)

        if user["status"] != "active":
            db.record_login_attempt(rate_key=rate_key, ip_address=ip, succeeded=False)
            raise HTTPException(
                status_code=403,
                detail="This account has been disabled by an administrator.",
                headers={"X-Auth-Code": "account_disabled"},
            )

        if needs_rehash:
            db.update_user_password(user["id"], hash_password(payload.password))

        db.record_login_attempt(rate_key=rate_key, ip_address=ip, succeeded=True)
        db.update_last_login(user["id"])
        return _issue_session(
            request,
            response,
            user,
            session_kind="user",
            ttl_hours=settings.session_ttl_hours,
        )

    @app.get("/api/auth/me", response_model=AuthSessionResponse)
    def get_me(auth: AuthContext = Depends(require_auth)) -> AuthSessionResponse:
        return AuthSessionResponse(
            user=_public_user(auth.user),
            csrf_token=auth.session["csrf_token"],
            session_expires_at=auth.session["expires_at"],
        )

    @app.post("/api/auth/logout")
    def logout(response: Response, auth: AuthContext = Depends(require_auth)) -> dict[str, bool]:
        db.revoke_session(auth.session["id"], reason="logout")
        _clear_session_cookie(response)
        return {"signed_out": True}

    @app.post("/api/demo/start", response_model=AuthSessionResponse, status_code=201)
    def start_demo_session(
        payload: DemoStartRequest, request: Request, response: Response
    ) -> AuthSessionResponse:
        _check_origin_header(request)
        if payload.template_id not in DEMO_TEMPLATE_BY_ID:
            raise HTTPException(
                status_code=400, detail="Choose Nadia, Tariq, or Layla to start a demo."
            )

        # Prune any expired demo sessions lazily
        cleanup_expired_demo_sessions(db, storage)

        demo_user = create_isolated_demo_user(
            db,
            storage,
            adapter,
            template_id=payload.template_id,
            ttl_hours=settings.demo_ttl_hours,
        )
        return _issue_session(
            request,
            response,
            demo_user,
            session_kind="demo",
            ttl_hours=settings.demo_ttl_hours,
        )

    @app.post("/api/demo/switch", response_model=UserPublic)
    def switch_demo_template(
        payload: DemoStartRequest, auth: AuthContext = Depends(require_auth)
    ) -> UserPublic:
        if auth.user["account_kind"] != "demo":
            raise HTTPException(
                status_code=403,
                detail=(
                    "Switching demo templates is only available inside a temporary demo session."
                ),
            )
        if payload.template_id not in DEMO_TEMPLATE_BY_ID:
            raise HTTPException(status_code=400, detail="Unsupported demo template.")
        updated = reset_or_switch_demo_user(
            db,
            storage,
            adapter,
            demo_user_id=auth.user["id"],
            template_id=payload.template_id,
        )
        adapter.invalidate_user_cache(auth.user["id"])
        return _public_user(updated)

    @app.post("/api/demo/reset", response_model=UserPublic)
    def reset_my_demo_session(auth: AuthContext = Depends(require_auth)) -> UserPublic:
        if auth.user["account_kind"] != "demo":
            raise HTTPException(
                status_code=403,
                detail=(
                    "Reset demo is restricted to temporary demo sessions "
                    "and cannot erase registered accounts."
                ),
            )
        template_id = auth.user.get("demo_template_id") or "nadia_capsule"
        updated = reset_or_switch_demo_user(
            db,
            storage,
            adapter,
            demo_user_id=auth.user["id"],
            template_id=template_id,
        )
        adapter.invalidate_user_cache(auth.user["id"])
        return _public_user(updated)

    # ------------------------------------------------------------------
    # Account Profile, Preferences, Change Password, Account Deletion
    # ------------------------------------------------------------------
    @app.patch("/api/account", response_model=UserPublic)
    def update_account(
        payload: AccountUpdateRequest, auth: AuthContext = Depends(require_auth)
    ) -> UserPublic:
        clean_name: str | None = None
        if payload.name is not None:
            clean_name = payload.name.strip()
            if not clean_name:
                raise HTTPException(status_code=400, detail="Display name cannot be blank.")
        if (
            payload.default_occasion is not None
            and payload.default_occasion not in VALID_OCCASION_IDS
        ):
            raise HTTPException(status_code=400, detail="Unsupported default occasion.")
        if payload.preferred_occasions is not None:
            bad_occ = [o for o in payload.preferred_occasions if o not in VALID_OCCASION_IDS]
            if bad_occ:
                raise HTTPException(status_code=400, detail=f"Unsupported occasion(s): {bad_occ}")
        if payload.style_preferences is not None:
            bad_tags = [t for t in payload.style_preferences if t not in STYLE_TAG_OPTIONS]
            if bad_tags:
                raise HTTPException(
                    status_code=400, detail=f"Unsupported style preference(s): {bad_tags}"
                )
        clean_avoided: list[str] | None = None
        if payload.avoided_colors is not None:
            clean_avoided = [c.strip() for c in payload.avoided_colors if c.strip()][:20]

        fields_set = payload.model_fields_set
        budget_arg: Any = _UNSET
        if "max_budget_egp" in fields_set:
            budget_arg = payload.max_budget_egp

        size_top_arg: Any = _UNSET
        if "size_top" in fields_set:
            size_top_arg = (payload.size_top or "").strip().upper() or None

        size_bottom_arg: Any = _UNSET
        if "size_bottom" in fields_set:
            size_bottom_arg = (payload.size_bottom or "").strip().upper() or None

        size_footwear_arg: Any = _UNSET
        if "size_footwear" in fields_set:
            size_footwear_arg = (payload.size_footwear or "").strip().upper() or None

        shopping_pref_arg: Any = _UNSET
        if "shopping_preference" in fields_set and payload.shopping_preference is not None:
            if payload.shopping_preference not in VALID_SHOPPING_PREFERENCE_IDS:
                raise HTTPException(
                    status_code=400,
                    detail=(
                        "Unsupported shopping preference. "
                        "Choose menswear, womenswear, mixed, or no_preference."
                    ),
                )
            shopping_pref_arg = payload.shopping_preference

        updated = db.update_user_profile(
            auth.user["id"],
            name=clean_name,
            default_occasion=payload.default_occasion,
            preferred_occasions=payload.preferred_occasions,
            style_preferences=payload.style_preferences,
            avoided_colors=clean_avoided,
            onboarding_completed=payload.onboarding_completed,
            max_budget_egp=budget_arg,
            size_top=size_top_arg,
            size_bottom=size_bottom_arg,
            size_footwear=size_footwear_arg,
            shopping_preference=shopping_pref_arg,
        )
        if updated is None:
            raise HTTPException(status_code=404, detail="Account not found.")
        return _public_user(updated)

    @app.post("/api/account/onboarding", response_model=UserPublic)
    def complete_onboarding(
        payload: OnboardingRequest, auth: AuthContext = Depends(require_auth)
    ) -> UserPublic:
        if payload.skipped:
            updated = db.update_user_profile(auth.user["id"], onboarding_completed=True)
            if updated is None:
                raise HTTPException(status_code=404, detail="Account not found.")
            return _public_user(updated)

        if payload.default_occasion not in VALID_OCCASION_IDS:
            raise HTTPException(status_code=400, detail="Unsupported default occasion.")
        bad_occ = [o for o in payload.preferred_occasions if o not in VALID_OCCASION_IDS]
        if bad_occ:
            raise HTTPException(status_code=400, detail=f"Unsupported occasion(s): {bad_occ}")
        bad_tags = [t for t in payload.style_preferences if t not in STYLE_TAG_OPTIONS]
        if bad_tags:
            raise HTTPException(
                status_code=400, detail=f"Unsupported style preference(s): {bad_tags}"
            )

        pref_occs = list(dict.fromkeys([payload.default_occasion, *payload.preferred_occasions]))
        clean_avoided = [c.strip() for c in payload.avoided_colors if c.strip()][:20]
        updated = db.update_user_profile(
            auth.user["id"],
            default_occasion=payload.default_occasion,
            preferred_occasions=pref_occs,
            style_preferences=payload.style_preferences,
            avoided_colors=clean_avoided,
            onboarding_completed=True,
        )
        if updated is None:
            raise HTTPException(status_code=404, detail="Account not found.")
        return _public_user(updated)

    @app.post("/api/account/change-password")
    def change_password(
        payload: ChangePasswordRequest, auth: AuthContext = Depends(require_auth)
    ) -> dict[str, Any]:
        if auth.user["account_kind"] != "registered":
            raise HTTPException(
                status_code=400,
                detail="Password changes are only available for registered accounts.",
            )

        valid_current, _ = verify_password(auth.user["password_hash"], payload.current_password)
        if not valid_current:
            raise HTTPException(status_code=400, detail="Current password is incorrect.")

        try:
            validate_password_policy(payload.new_password, settings)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        if payload.new_password == payload.current_password:
            raise HTTPException(
                status_code=400, detail="New password must be different from your current password."
            )

        db.update_user_password(auth.user["id"], hash_password(payload.new_password))
        revoked_count = db.revoke_other_sessions(
            auth.user["id"],
            keep_session_id=auth.session["id"],
            reason="password_changed",
        )
        return {
            "password_changed": True,
            "other_sessions_revoked": revoked_count,
        }

    @app.post("/api/account/delete")
    def delete_account(
        payload: DeleteAccountRequest,
        response: Response,
        auth: AuthContext = Depends(require_auth),
    ) -> dict[str, Any]:
        if auth.user["account_kind"] != "registered":
            raise HTTPException(
                status_code=400, detail="Only registered accounts can be deleted here."
            )

        if payload.confirmation_text.strip().upper() != "DELETE":
            raise HTTPException(
                status_code=400,
                detail="Please type DELETE to confirm permanent account deletion.",
            )

        valid_pw, _ = verify_password(auth.user["password_hash"], payload.password)
        if not valid_pw:
            raise HTTPException(status_code=400, detail="Password verification failed.")

        if auth.user["role"] == "admin" and db.count_active_admins() <= 1:
            raise HTTPException(
                status_code=400,
                detail="Cannot delete the last active administrator account.",
            )

        try:
            keys = db.delete_user_and_collect_storage_keys(auth.user["id"])
        except sqlite3.IntegrityError as exc:
            raise HTTPException(
                status_code=400,
                detail=(
                    "This administrator account is referenced by admin audit log entries and "
                    "cannot be "
                    "deleted. Disable the account from another administrator account instead."
                ),
            ) from exc
        removed_files = sum(1 for k in keys if storage.delete(k))
        _clear_session_cookie(response)
        return {"deleted": True, "removed_photos": removed_files}

    # ------------------------------------------------------------------
    # Authorized Private Media Serving
    # ------------------------------------------------------------------
    @app.get("/api/media/{item_id}")
    def get_private_media(item_id: str, auth: AuthContext = Depends(require_auth)) -> Response:
        item = db.get_item_any_owner(item_id)
        if item is None:
            raise HTTPException(status_code=404, detail="Photo not found.")

        is_owner = item["user_id"] == auth.user["id"]
        is_admin = auth.user["role"] == "admin" and auth.user["account_kind"] == "registered"
        if not (is_owner or is_admin):
            raise HTTPException(status_code=404, detail="Photo not found.")

        try:
            data = storage.read_bytes(item["storage_key"])
        except (FileNotFoundError, StorageError) as exc:
            raise HTTPException(
                status_code=404, detail="Stored garment photo could not be found."
            ) from exc

        return Response(
            content=data,
            media_type="image/jpeg",
            headers={
                "Cache-Control": "private, max-age=3600",
                "X-Content-Type-Options": "nosniff",
            },
        )

    # ------------------------------------------------------------------
    # Private Wardrobe CRUD & Photo Inspection
    # ------------------------------------------------------------------
    def _enforce_garment_check(image: Any, *, with_embedding: bool = False):
        try:
            if with_embedding:
                detection, embedding, clip_version = adapter.detect_garment_and_embed(image)
            else:
                detection = adapter.detect_garment(image)
                embedding, clip_version = None, None
        except RuntimeError as exc:
            logger.exception("Garment presence detector failed: %s", exc)
            raise HTTPException(
                status_code=503,
                detail=(
                    "Garment verification model is currently unavailable. Please try again shortly."
                ),
            ) from exc

        if detection.decision == "rejected":
            raise HTTPException(
                status_code=422,
                detail=detection.message
                or "No garment detected. Upload a clear photo of one clothing item.",
            )
        if detection.decision == "uncertain":
            raise HTTPException(
                status_code=422,
                detail=detection.message
                or (
                    "We could not clearly confirm a single garment in this photo. "
                    "Please upload a clearer photo of one clothing item."
                ),
            )
        if with_embedding:
            return detection, embedding, clip_version
        return detection

    @app.get("/api/uploads/samples", response_model=list[SampleGarmentOption])
    def list_upload_samples(
        _auth: AuthContext = Depends(require_auth),
    ) -> list[SampleGarmentOption]:
        available: list[SampleGarmentOption] = []
        for sample in DEMO_UPLOAD_SAMPLES:
            path = (DEMO_UPLOAD_SAMPLES_DIR / sample["filename"]).resolve()
            if not path.is_file():
                continue
            available.append(
                SampleGarmentOption(
                    id=sample["id"],
                    name=sample["name"],
                    filename=sample["filename"],
                    suggested_category=sample["suggested_category"],
                    hint=sample["hint"],
                    source_note=sample["source_note"],
                    image_url=f"/api/uploads/samples/{sample['id']}/image",
                    is_sample=True,
                )
            )
        return available

    @app.get("/api/uploads/samples/{sample_id}/image")
    def get_upload_sample_image(
        sample_id: str,
        _auth: AuthContext = Depends(require_auth),
    ) -> Response:
        sample = DEMO_UPLOAD_SAMPLE_BY_ID.get(sample_id)
        if sample is None:
            raise HTTPException(status_code=404, detail="Sample garment not found.")
        path = (DEMO_UPLOAD_SAMPLES_DIR / sample["filename"]).resolve()
        if not path.is_file():
            raise HTTPException(status_code=404, detail="Sample garment image file not found.")
        return Response(
            content=path.read_bytes(),
            media_type="image/jpeg",
            headers={
                "Cache-Control": "private, max-age=3600",
                "X-Content-Type-Options": "nosniff",
            },
        )

    def _parse_crop_box_form(raw_crop: str | None) -> list[float] | None:
        if not raw_crop or not raw_crop.strip():
            return None
        try:
            parsed = json.loads(raw_crop)
        except json.JSONDecodeError as exc:
            raise HTTPException(
                status_code=400, detail="crop_box must be a JSON array [x, y, w, h]."
            ) from exc
        if not isinstance(parsed, list):
            raise HTTPException(
                status_code=400, detail="crop_box must be a JSON array [x, y, w, h]."
            )
        try:
            return normalize_crop_box(parsed)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/uploads/inspect", response_model=PhotoInspectionResponse)
    async def inspect_photo(
        file: UploadFile = File(...),
        selected_region_id: str = Form(default=""),
        crop_box: str = Form(default=""),
        category_hint: str = Form(default=""),
        auth: AuthContext = Depends(require_auth),
    ) -> PhotoInspectionResponse:
        raw_bytes = await file.read(MAX_UPLOAD_BYTES + 1)
        try:
            validated = validate_and_decode_photo(raw_bytes)
        except PhotoValidationError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        detection = _enforce_garment_check(validated.image)
        parsed_crop = _parse_crop_box_form(crop_box)
        clean_region = selected_region_id.strip() or None
        clean_hint = category_hint.strip() or None

        try:
            color_info = adapter.extract_color_features(
                validated.image,
                rgba_image=validated.rgba_image,
                has_transparency=validated.has_transparency,
                selected_region_id=clean_region,
                crop_box=parsed_crop,
                category_hint=clean_hint,
            )
            suggestion = adapter.suggest_category(
                validated.image, item_id=f"inspect_{uuid4().hex[:10]}"
            )
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

        image_sha256 = hashlib.sha256(raw_bytes).hexdigest()
        duplicate_matches = db.find_duplicate_items_by_sha256(auth.user["id"], image_sha256)

        recognition_v2_payload: dict[str, Any] | None = None
        effective_suggested_cat = suggestion["suggested_category"]
        effective_source = suggestion["category_suggestion_source"]
        if FEATURE_V2_RECOGNITION:
            rec_v2 = get_garment_identity_recognizer().identify(validated.image)
            recognition_v2_payload = rec_v2.to_dict()
            if effective_suggested_cat is None and rec_v2.suggested_category is not None:
                effective_suggested_cat = rec_v2.suggested_category
                effective_source = f"studio_v2_zero_shot ({rec_v2.model_version})"

        return PhotoInspectionResponse(
            valid=True,
            width=validated.width,
            height=validated.height,
            format=validated.original_format,
            size_bytes=validated.size_bytes,
            dominant_color_name=color_info["dominant_color_name"],
            dominant_color_hex=color_info["dominant_color_hex"],
            color_palette=color_info["color_palette"],
            color_extractor_version=color_info["color_extractor_version"],
            color_analysis=color_info["color_analysis"],
            garment_check_status=detection.decision,
            garment_confidence=detection.garment_confidence,
            garment_detector_model=detection.model_id,
            suggested_category=effective_suggested_cat,
            prediction_confidence=suggestion["prediction_confidence"],
            category_suggestion_source=effective_source,
            requires_manual_confirmation=True,
            image_sha256=image_sha256,
            duplicate_matches=duplicate_matches,
            recognition_v2=recognition_v2_payload,
            **adapter.suggest_upload_metadata(
                filename=file.filename or "garment.jpg",
                dominant_color_name=color_info["dominant_color_name"],
                suggested_category=effective_suggested_cat,
            ),
        )

    @app.get("/api/wardrobe/items", response_model=list[GarmentItem])
    def list_my_wardrobe(
        category: str | None = Query(default=None),
        color: str | None = Query(default=None),
        style: str | None = Query(default=None),
        availability: str | None = Query(default=None),
        q: str | None = Query(default=None),
        sort: str = Query(default="newest"),
        auth: AuthContext = Depends(require_auth),
    ) -> list[GarmentItem]:
        if category and category not in VALID_CATEGORY_IDS:
            raise HTTPException(
                status_code=400, detail=f"Unsupported category filter '{category}'."
            )
        if availability and availability not in VALID_AVAILABILITY_IDS:
            raise HTTPException(
                status_code=400, detail=f"Unsupported availability filter '{availability}'."
            )
        if sort not in {"newest", "oldest", "name"}:
            raise HTTPException(status_code=400, detail="Sort must be newest, oldest, or name.")
        items = db.list_items(
            auth.user["id"],
            category=category or None,
            color=color or None,
            style=style or None,
            availability=availability or None,
            q=q or None,
            sort=sort,
        )
        return [GarmentItem(**item) for item in items]

    @app.post("/api/wardrobe/items", response_model=GarmentItem, status_code=201)
    async def upload_my_wardrobe_item(
        file: UploadFile = File(...),
        name: str = Form(...),
        category: str = Form(...),
        subcategory: str = Form(default=""),
        availability: str = Form(default="available"),
        style_tags: str = Form(default=""),
        season_tags: str = Form(default=""),
        recognition_model_version: str = Form(default=""),
        recognition_suggested_category: str = Form(default=""),
        recognition_suggested_subcategory: str = Form(default=""),
        recognition_confidence_band: str = Form(default=""),
        selected_region_id: str = Form(default=""),
        crop_box: str = Form(default=""),
        dominant_color_name_override: str = Form(default=""),
        dominant_color_hex_override: str = Form(default=""),
        auth: AuthContext = Depends(require_auth),
    ) -> GarmentItem:
        clean_name = name.strip()
        if not clean_name or len(clean_name) > 80:
            raise HTTPException(
                status_code=400,
                detail="Please provide an item name between 1 and 80 characters.",
            )
        clean_category = category.strip()
        if clean_category not in VALID_CATEGORY_IDS:
            raise HTTPException(
                status_code=400,
                detail="Please confirm a valid wardrobe Category before saving.",
            )
        clean_subcategory: str | None = subcategory.strip() or None
        if clean_subcategory is not None:
            if clean_subcategory not in VALID_SUBCATEGORY_IDS:
                raise HTTPException(
                    status_code=400,
                    detail=f"Unsupported garment subcategory '{clean_subcategory}'.",
                )
            if SUBCATEGORY_TO_CATEGORY[clean_subcategory] != clean_category:
                raise HTTPException(
                    status_code=400,
                    detail=(
                        f"Subcategory '{clean_subcategory}' belongs to category "
                        f"'{SUBCATEGORY_TO_CATEGORY[clean_subcategory]}', not '{clean_category}'."
                    ),
                )
        clean_availability = (availability or "available").strip()
        if clean_availability not in VALID_AVAILABILITY_IDS:
            raise HTTPException(
                status_code=400,
                detail="Availability must be available, laundry, or unavailable.",
            )
        if db.count_items(auth.user["id"]) >= MAX_WARDROBE_ITEMS_PER_USER:
            raise HTTPException(
                status_code=400,
                detail=f"Wardrobe limit of {MAX_WARDROBE_ITEMS_PER_USER} items reached.",
            )

        raw_bytes = await file.read(MAX_UPLOAD_BYTES + 1)
        try:
            validated = validate_and_decode_photo(raw_bytes)
        except PhotoValidationError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        # Enforce the exact same garment check on final save so skipping preview cannot bypass it,
        # and capture the verified 512-d L2-normalized CLIP embedding in the same forward pass.
        _detection, clip_embedding, clip_model_version = _enforce_garment_check(
            validated.image, with_embedding=True
        )

        parsed_crop = _parse_crop_box_form(crop_box)
        clean_region = selected_region_id.strip() or None

        try:
            color_info = adapter.extract_color_features(
                validated.image,
                rgba_image=validated.rgba_image,
                has_transparency=validated.has_transparency,
                selected_region_id=clean_region,
                crop_box=parsed_crop,
                category_hint=clean_category,
            )
            item_id = f"item_{uuid4().hex[:12]}"
            suggestion = adapter.suggest_category(validated.image, item_id=item_id)
            jpeg_bytes, saved_w, saved_h = encode_garment_jpeg(validated.image)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

        dom_name = color_info["dominant_color_name"]
        dom_hex = color_info["dominant_color_hex"]
        palette = list(color_info["color_palette"])
        color_user_corrected = False
        color_sel_mode = color_info["color_selection_mode"]
        color_is_multi = bool(color_info["color_is_multicolour"])
        clean_color_override = dominant_color_name_override.strip()
        if clean_color_override:
            ov_name, ov_hex, ov_swatch = build_manual_color_swatch(
                clean_color_override, dominant_color_hex_override.strip() or None
            )
            dom_name = ov_name
            dom_hex = ov_hex
            color_user_corrected = True
            color_sel_mode = "manual_color_override"
            color_is_multi = ov_name.lower() == "multicolour"
            if not color_is_multi:
                # Keep extracted secondary swatches with reduced weight alongside user base swatch
                rem = [
                    dict(s, proportion=round(float(s["proportion"]) * 0.35, 4)) for s in palette[:4]
                ]
                rem_sum = sum(s["proportion"] for s in rem)
                ov_swatch["proportion"] = round(max(0.05, 1.0 - rem_sum), 4)
                palette = [ov_swatch, *rem]

        image_sha256 = hashlib.sha256(raw_bytes).hexdigest()
        rec_model = recognition_model_version.strip() or None
        rec_sugg_cat = recognition_suggested_category.strip() or None
        rec_sugg_subcat = recognition_suggested_subcategory.strip() or None
        rec_band = recognition_confidence_band.strip() or None
        user_corrected = bool(
            (rec_sugg_cat and rec_sugg_cat != clean_category)
            or (rec_sugg_subcat and clean_subcategory and rec_sugg_subcat != clean_subcategory)
        )

        namespace = "demos" if auth.user["account_kind"] == "demo" else "users"
        storage_key = storage.generate_key(namespace, auth.user["id"], "jpg")
        try:
            storage.put_bytes(storage_key, jpeg_bytes, content_type="image/jpeg")
        except StorageError as exc:
            raise HTTPException(
                status_code=500, detail="Could not store the uploaded garment photo."
            ) from exc

        now = utc_now_iso()
        category_source = (
            "checkpoint_confirmed"
            if suggestion["suggested_category"] == clean_category
            else (
                "studio_v2_confirmed"
                if (rec_sugg_cat and rec_sugg_cat == clean_category and not user_corrected)
                else "manual_confirmed"
            )
        )
        try:
            saved = db.insert_item(
                {
                    "id": item_id,
                    "user_id": auth.user["id"],
                    "name": clean_name,
                    "category": clean_category,
                    "subcategory": clean_subcategory,
                    "availability": clean_availability,
                    "style_tags": _parse_style_tags(style_tags),
                    "season_tags": [
                        t for t in _parse_raw_tag_list(season_tags) if t in VALID_WEATHER_IDS
                    ],
                    "storage_key": storage_key,
                    "storage_backend": storage.backend_name,
                    "image_sha256": image_sha256,
                    "dominant_color_name": dom_name,
                    "dominant_color_hex": dom_hex,
                    "color_palette": palette,
                    "color_extractor_version": color_info["color_extractor_version"],
                    "color_region_method": color_info["color_region_method"],
                    "color_selection_mode": color_sel_mode,
                    "color_warnings": color_info["color_warnings"],
                    "color_secondary": color_info["color_secondary"],
                    "color_is_multicolour": color_is_multi,
                    "color_user_corrected": color_user_corrected,
                    "color_crop_box": color_info["color_crop_box"],
                    "category_source": category_source,
                    "predicted_category": suggestion["suggested_category"],
                    "prediction_confidence": suggestion["prediction_confidence"],
                    "recognition_model_version": rec_model,
                    "recognition_suggested_category": rec_sugg_cat,
                    "recognition_suggested_subcategory": rec_sugg_subcat,
                    "recognition_confidence_band": rec_band,
                    "recognition_user_corrected": user_corrected,
                    "clip_embedding": clip_embedding,
                    "clip_model_version": clip_model_version,
                    "width": saved_w,
                    "height": saved_h,
                    "created_at": now,
                    "updated_at": now,
                }
            )
        except Exception as exc:
            # Roll back file write so interrupted DB writes never leave orphan files or broken rows
            storage.delete(storage_key)
            raise HTTPException(status_code=500, detail="Could not save garment record.") from exc

        adapter.invalidate_user_cache(auth.user["id"])
        return GarmentItem(**saved)

    @app.patch("/api/wardrobe/items/{item_id}", response_model=GarmentItem)
    def update_my_wardrobe_item(
        item_id: str,
        payload: GarmentUpdateRequest,
        auth: AuthContext = Depends(require_auth),
    ) -> GarmentItem:
        existing = db.get_item_for_user(auth.user["id"], item_id)
        if existing is None:
            raise HTTPException(status_code=404, detail="Garment not found.")

        clean_name: str | None = None
        if payload.name is not None:
            clean_name = payload.name.strip()
            if not clean_name:
                raise HTTPException(status_code=400, detail="Item name cannot be blank.")
        if payload.category is not None and payload.category not in VALID_CATEGORY_IDS:
            raise HTTPException(
                status_code=400, detail=f"Unsupported category '{payload.category}'."
            )
        effective_category = payload.category or existing["category"]

        subcat_arg: Any = _UNSET
        if "subcategory" in payload.model_fields_set:
            clean_sub = (payload.subcategory or "").strip() or None
            if clean_sub is not None:
                if clean_sub not in VALID_SUBCATEGORY_IDS:
                    raise HTTPException(
                        status_code=400, detail=f"Unsupported subcategory '{clean_sub}'."
                    )
                if SUBCATEGORY_TO_CATEGORY[clean_sub] != effective_category:
                    raise HTTPException(
                        status_code=400,
                        detail=(
                            f"Subcategory '{clean_sub}' does not belong to "
                            f"category '{effective_category}'."
                        ),
                    )
            subcat_arg = clean_sub
        elif payload.category is not None and existing.get("subcategory"):
            # Clear stale subcategory if user switched core category without specifying a new
            # subcategory
            if SUBCATEGORY_TO_CATEGORY.get(existing["subcategory"]) != effective_category:
                subcat_arg = None

        if payload.availability is not None and payload.availability not in VALID_AVAILABILITY_IDS:
            raise HTTPException(
                status_code=400, detail="Availability must be available, laundry, or unavailable."
            )
        if payload.style_tags is not None:
            invalid_tags = [t for t in payload.style_tags if t not in STYLE_TAG_OPTIONS]
            if invalid_tags:
                raise HTTPException(
                    status_code=400, detail=f"Unsupported style tag(s): {invalid_tags}"
                )
        if payload.season_tags is not None:
            invalid_seasons = [t for t in payload.season_tags if t not in VALID_WEATHER_IDS]
            if invalid_seasons:
                raise HTTPException(
                    status_code=400, detail=f"Unsupported season tag(s): {invalid_seasons}"
                )

        color_kwargs: dict[str, Any] = {}
        if payload.dominant_color_name is not None:
            ov_name, ov_hex, ov_swatch = build_manual_color_swatch(
                payload.dominant_color_name, payload.dominant_color_hex
            )
            is_multi = ov_name.lower() == "multicolour"
            existing_pal = list(existing.get("color_palette") or [])
            if is_multi:
                new_palette = existing_pal if existing_pal else [ov_swatch]
            else:
                rem = [
                    dict(s, proportion=round(float(s["proportion"]) * 0.35, 4))
                    for s in existing_pal[:4]
                ]
                rem_sum = sum(s["proportion"] for s in rem)
                ov_swatch["proportion"] = round(max(0.05, 1.0 - rem_sum), 4)
                new_palette = [ov_swatch, *rem]
            color_kwargs = {
                "dominant_color_name": ov_name,
                "dominant_color_hex": ov_hex,
                "color_palette": new_palette,
                "color_selection_mode": "manual_color_override",
                "color_is_multicolour": is_multi,
                "color_user_corrected": True,
            }

        updated = db.update_item(
            auth.user["id"],
            item_id,
            name=clean_name,
            category=payload.category,
            subcategory=subcat_arg,
            availability=payload.availability,
            style_tags=payload.style_tags,
            season_tags=payload.season_tags,
            **color_kwargs,
        )
        if updated is None:
            raise HTTPException(status_code=404, detail="Garment not found.")
        adapter.invalidate_user_cache(auth.user["id"])
        return GarmentItem(**updated)

    @app.post("/api/wardrobe/items/{item_id}/reanalyze-color")
    def reanalyze_my_item_color(
        item_id: str,
        payload: ColorReanalyzeRequest,
        auth: AuthContext = Depends(require_auth),
    ) -> dict[str, Any]:
        """Explicit, opt-in per-item garment-focused colour re-analysis."""
        existing = db.get_item_for_user(auth.user["id"], item_id)
        if existing is None:
            raise HTTPException(status_code=404, detail="Garment not found.")
        try:
            raw_bytes = storage.read_bytes(existing["storage_key"])
            validated = validate_and_decode_photo(raw_bytes)
        except (FileNotFoundError, StorageError, PhotoValidationError) as exc:
            raise HTTPException(
                status_code=404, detail="Stored garment photo could not be read for re-analysis."
            ) from exc

        try:
            parsed_crop = normalize_crop_box(payload.crop_box)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        try:
            color_info = adapter.extract_color_features(
                validated.image,
                rgba_image=validated.rgba_image,
                has_transparency=validated.has_transparency,
                selected_region_id=(payload.selected_region_id or "").strip() or None,
                crop_box=parsed_crop,
                category_hint=existing["category"],
            )
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

        updated_item: dict[str, Any] | None = None
        if payload.apply:
            updated_item = db.update_item(
                auth.user["id"],
                item_id,
                dominant_color_name=color_info["dominant_color_name"],
                dominant_color_hex=color_info["dominant_color_hex"],
                color_palette=color_info["color_palette"],
                color_extractor_version=color_info["color_extractor_version"],
                color_region_method=color_info["color_region_method"],
                color_selection_mode=color_info["color_selection_mode"],
                color_warnings=color_info["color_warnings"],
                color_secondary=color_info["color_secondary"],
                color_is_multicolour=color_info["color_is_multicolour"],
                color_user_corrected=False,
                color_crop_box=color_info["color_crop_box"],
            )
            adapter.invalidate_user_cache(auth.user["id"])

        return {
            "item_id": item_id,
            "applied": bool(payload.apply and updated_item is not None),
            "color_analysis": color_info["color_analysis"],
            "item": GarmentItem(**updated_item).model_dump() if updated_item else None,
        }

    @app.delete("/api/wardrobe/items/{item_id}")
    def delete_my_wardrobe_item(
        item_id: str, auth: AuthContext = Depends(require_auth)
    ) -> dict[str, Any]:
        deleted = db.delete_item(auth.user["id"], item_id)
        if deleted is None:
            raise HTTPException(status_code=404, detail="Garment not found.")
        storage.delete(deleted["storage_key"])
        adapter.invalidate_user_cache(auth.user["id"])
        return {"deleted": True, "item_id": item_id}

    # ------------------------------------------------------------------
    # Recommendations, Feedback & Saved Outfits
    # ------------------------------------------------------------------
    @app.get("/api/recommendations", response_model=RecommendationResponse)
    def get_my_recommendations(
        occasion: str | None = Query(default=None),
        limit: int = Query(default=12, ge=1, le=30),
        offset: int = Query(default=0, ge=0, le=250),
        view_mode: str = Query(default="model_rank"),
        anchor_item_id: str | None = Query(default=None),
        auth: AuthContext = Depends(require_auth),
    ) -> RecommendationResponse:
        selected_occasion = occasion or auth.user["default_occasion"]
        if selected_occasion not in VALID_OCCASION_IDS:
            raise HTTPException(
                status_code=400, detail=f"Unsupported occasion '{selected_occasion}'."
            )
        if view_mode not in {"model_rank", "more_variety"}:
            raise HTTPException(
                status_code=400,
                detail="Unsupported view_mode. Use 'model_rank' or 'more_variety'.",
            )
        if anchor_item_id:
            anchor = db.get_item_for_user(auth.user["id"], anchor_item_id)
            if anchor is None:
                raise HTTPException(
                    status_code=404, detail="Selected anchor garment not found in your wardrobe."
                )
            if anchor.get("availability", "available") != "available":
                raise HTTPException(
                    status_code=400,
                    detail=(
                        f"'{anchor['name']}' is currently marked as {anchor['availability']} and "
                        "cannot be "
                        "styled until marked Available."
                    ),
                )

        items = db.list_items(auth.user["id"], availability="available")
        events = db.list_feedback_events(auth.user["id"])
        saved_map = db.get_saved_outfit_map(auth.user["id"])
        try:
            return adapter.recommend(
                user_id=auth.user["id"],
                items=items,
                occasion=selected_occasion,
                feedback_events=events,
                saved_outfit_map=saved_map,
                limit=limit,
                offset=offset,
                view_mode=view_mode,
                anchor_item_id=anchor_item_id,
            )
        except Exception as exc:
            logger.exception("WARDIQ recommendation pipeline error: %s", exc)
            raise HTTPException(
                status_code=503,
                detail=(
                    "Recommendations are temporarily unavailable because a WARDIQ scoring "
                    "dependency "
                    "encountered an error. Your wardrobe and photos remain safely saved."
                ),
            ) from exc

    def _normalize_weather_param(raw_weather: str | None) -> str | None:
        if raw_weather is None:
            return None
        cleaned = raw_weather.strip().lower()
        if not cleaned:
            return None
        if cleaned not in VALID_WEATHER_IDS:
            raise HTTPException(
                status_code=400,
                detail=f"Unsupported weather condition '{raw_weather}'.",
            )
        return cleaned

    @app.post("/api/recommendations/today", response_model=TodayOutfitResponse)
    def generate_today_outfit(
        payload: TodayOutfitRequest, auth: AuthContext = Depends(require_auth)
    ) -> TodayOutfitResponse:
        selected_occasion = payload.occasion or auth.user["default_occasion"]
        if selected_occasion not in VALID_OCCASION_IDS:
            raise HTTPException(
                status_code=400, detail=f"Unsupported occasion '{selected_occasion}'."
            )
        selected_weather = _normalize_weather_param(payload.weather)

        items = db.list_items(auth.user["id"], availability="available")
        events = db.list_feedback_events(auth.user["id"])
        saved_map = db.get_saved_outfit_map(auth.user["id"])
        recent_ids = db.get_recent_worn_outfit_ids(
            auth.user["id"], within_days=payload.avoid_recent_days
        )
        today_iso = utc_now_iso()[:10]
        recent_logs = db.list_wear_logs(auth.user["id"], limit=10)
        worn_today_id = next(
            (lg["outfit_id"] for lg in recent_logs if lg["worn_date"] == today_iso), None
        )

        return adapter.pick_today_outfit(
            user_id=auth.user["id"],
            items=items,
            occasion=selected_occasion,
            feedback_events=events,
            saved_outfit_map=saved_map,
            weather=selected_weather,
            recent_outfit_ids=recent_ids,
            exclude_outfit_ids=payload.exclude_outfit_ids,
            worn_today_outfit_id=worn_today_id,
            avoided_colors=auth.user.get("avoided_colors", []),
        )

    @app.get("/api/wear-logs", response_model=WearLogSummaryResponse)
    def get_my_wear_logs(auth: AuthContext = Depends(require_auth)) -> WearLogSummaryResponse:
        logs = db.list_wear_logs(auth.user["id"], limit=50)
        items = db.list_items(auth.user["id"])
        lifetime = db.get_wear_statistics(auth.user["id"])
        worn_today_id = lifetime["worn_today_outfit_id"]
        recent_ids = db.get_recent_worn_outfit_ids(auth.user["id"], within_days=3)
        wear_counts = lifetime["wear_counts"]
        last_worn = lifetime["last_worn"]

        stats = [
            WearStatsItem(
                item_id=it["id"],
                name=it["name"],
                category=it["category"],
                photo_url=it["photo_url"],
                wear_count=wear_counts.get(it["id"], 0),
                last_worn_date=last_worn.get(it["id"]),
            )
            for it in items
        ]
        most_worn = sorted(
            [s for s in stats if s.wear_count > 0],
            key=lambda s: (-s.wear_count, s.name.lower()),
        )[:5]
        never_worn_count = sum(1 for s in stats if s.wear_count == 0)

        return WearLogSummaryResponse(
            logs=[WearLogRecord(**lg) for lg in logs],
            total_logs=lifetime["total_logs"],
            worn_today_outfit_id=worn_today_id,
            recent_outfit_ids=recent_ids,
            most_worn=most_worn,
            never_worn_count=never_worn_count,
            total_wardrobe_items=len(items),
        )

    @app.post("/api/wear-logs", response_model=WearLogRecord, status_code=201)
    def log_worn_outfit(
        payload: WearLogCreateRequest, auth: AuthContext = Depends(require_auth)
    ) -> WearLogRecord:
        if payload.occasion not in VALID_OCCASION_IDS:
            raise HTTPException(
                status_code=400, detail=f"Unsupported occasion '{payload.occasion}'."
            )
        if payload.weather_condition and payload.weather_condition not in VALID_WEATHER_IDS:
            raise HTTPException(
                status_code=400,
                detail=f"Unsupported weather condition '{payload.weather_condition}'.",
            )

        items = db.list_items(auth.user["id"], availability="available")
        events = db.list_feedback_events(auth.user["id"])
        saved_map = db.get_saved_outfit_map(auth.user["id"])
        rec = adapter.recommend(
            user_id=auth.user["id"],
            items=items,
            occasion=payload.occasion,
            feedback_events=events,
            saved_outfit_map=saved_map,
            limit=250,
            view_mode="model_rank",
        )
        target = next((o for o in rec.outfits if o.outfit_id == payload.outfit_id), None)
        if target is None:
            raise HTTPException(
                status_code=404, detail="Outfit not found in your current wardrobe combinations."
            )

        worn_date = payload.worn_date or utc_now_iso()[:10]
        existing_today = db.find_wear_log_for_date(auth.user["id"], target.outfit_id, worn_date)
        if existing_today is not None:
            return WearLogRecord(**existing_today, duplicate_prevented=True)

        created = db.create_wear_log(
            user_id=auth.user["id"],
            outfit_id=target.outfit_id,
            worn_date=worn_date,
            occasion=payload.occasion,
            weather_condition=payload.weather_condition,
            pieces=[p.model_dump() for p in target.pieces],
            notes=payload.notes,
        )
        return WearLogRecord(**created, duplicate_prevented=False)

    @app.delete("/api/wear-logs/{log_id}")
    def delete_my_wear_log(
        log_id: str, auth: AuthContext = Depends(require_auth)
    ) -> dict[str, Any]:
        if not db.delete_wear_log(auth.user["id"], log_id):
            raise HTTPException(status_code=404, detail="Wear log entry not found.")
        return {"deleted": True, "id": log_id}

    @app.post("/api/planner/trip", response_model=TripPlanResponse)
    def plan_my_trip(
        payload: TripPlanRequest, auth: AuthContext = Depends(require_auth)
    ) -> TripPlanResponse:
        bad_occs = [o for o in payload.occasions if o not in VALID_OCCASION_IDS]
        if bad_occs:
            raise HTTPException(status_code=400, detail=f"Unsupported occasion(s): {bad_occs}")
        selected_weather = _normalize_weather_param(payload.weather)
        if (
            payload.laundry_available
            and payload.laundry_after_day is not None
            and payload.days >= 2
            and payload.laundry_after_day >= payload.days
        ):
            raise HTTPException(
                status_code=400,
                detail=(
                    f"laundry_after_day ({payload.laundry_after_day}) must be earlier than "
                    f"trip length ({payload.days} days)."
                ),
            )

        all_items = db.list_items(auth.user["id"])
        events = db.list_feedback_events(auth.user["id"])
        saved_map = db.get_saved_outfit_map(auth.user["id"])
        return plan_realistic_trip(
            adapter=adapter,
            user_id=auth.user["id"],
            items=all_items,
            days=payload.days,
            occasions=payload.occasions,
            feedback_events=events,
            saved_outfit_map=saved_map,
            weather=selected_weather,
            packing_mode=payload.packing_mode,
            laundry_available=payload.laundry_available,
            laundry_after_day=payload.laundry_after_day,
            allow_top_reuse=payload.allow_top_reuse,
            must_pack_item_ids=payload.must_pack_item_ids,
            excluded_item_ids=payload.excluded_item_ids,
            avoided_colors=auth.user.get("avoided_colors", []),
            plan_seed=payload.plan_seed,
            avoid_plan_signature=payload.avoid_plan_signature,
        )

    @app.post("/api/feedback", response_model=FeedbackResponse)
    def submit_my_feedback(
        payload: FeedbackRequest, auth: AuthContext = Depends(require_auth)
    ) -> FeedbackResponse:
        clean_outfit_id = payload.outfit_id.strip()
        if not clean_outfit_id:
            raise HTTPException(status_code=400, detail="Outfit ID cannot be blank.")
        if payload.dislike_reason:
            if payload.action != "dislike":
                raise HTTPException(
                    status_code=400,
                    detail="Dislike reason can only be recorded when action is 'dislike'.",
                )
            if payload.dislike_reason not in VALID_DISLIKE_REASON_IDS:
                raise HTTPException(
                    status_code=400,
                    detail=f"Unsupported dislike reason '{payload.dislike_reason}'.",
                )
        event_id = f"fb_{uuid4().hex[:14]}"
        now = utc_now_iso()
        saved = db.record_feedback(
            event_id=event_id,
            user_id=auth.user["id"],
            target_type="outfit",
            target_id=clean_outfit_id,
            action=payload.action,
            occurred_at=now,
            source="explicit_user",
        )
        if payload.action == "dislike" and payload.dislike_reason:
            db.record_feedback_reason(
                event_id=event_id,
                user_id=auth.user["id"],
                outfit_id=clean_outfit_id,
                reason_code=payload.dislike_reason,
                note=payload.dislike_note,
            )
        adapter.invalidate_user_cache(auth.user["id"])
        return FeedbackResponse(
            event_id=saved["event_id"],
            user_id=saved["user_id"],
            outfit_id=saved["target_id"],
            action=saved["action"],
            occurred_at=saved["occurred_at"],
        )

    @app.get("/api/saved-outfits", response_model=list[SavedOutfitRecord])
    def list_my_saved_outfits(auth: AuthContext = Depends(require_auth)) -> list[SavedOutfitRecord]:
        return [SavedOutfitRecord(**row) for row in db.list_saved_outfits(auth.user["id"])]

    @app.post("/api/saved-outfits", response_model=SavedOutfitRecord, status_code=201)
    def save_my_outfit(
        payload: SaveOutfitRequest, auth: AuthContext = Depends(require_auth)
    ) -> SavedOutfitRecord:
        if payload.occasion not in VALID_OCCASION_IDS:
            raise HTTPException(status_code=400, detail="Unsupported occasion.")

        items = db.list_items(auth.user["id"], availability="available")
        events = db.list_feedback_events(auth.user["id"])
        recs = adapter.recommend(
            user_id=auth.user["id"],
            items=items,
            occasion=payload.occasion,
            feedback_events=events,
            limit=250,
        )
        matched = next((o for o in recs.outfits if o.outfit_id == payload.outfit_id), None)
        if matched is None:
            raise HTTPException(
                status_code=404,
                detail="This outfit is no longer valid for your current wardrobe.",
            )

        default_name = (
            f"{recs.occasion_label} Look · "
            f"{' + '.join(p.name.split()[0] for p in matched.pieces[:2])}"
        )
        saved = db.save_outfit(
            user_id=auth.user["id"],
            outfit_id=matched.outfit_id,
            name=(payload.name or "").strip() or default_name,
            occasion=payload.occasion,
            template_id=matched.template_id,
            notes=payload.notes,
            pieces=[p.model_dump() for p in matched.pieces],
            score_snapshot=matched.scores.model_dump(),
        )
        return SavedOutfitRecord(**saved)

    @app.patch("/api/saved-outfits/{saved_id}", response_model=SavedOutfitRecord)
    def update_my_saved_outfit(
        saved_id: str,
        payload: SavedOutfitUpdateRequest,
        auth: AuthContext = Depends(require_auth),
    ) -> SavedOutfitRecord:
        clean_name: str | None = None
        if payload.name is not None:
            clean_name = payload.name.strip()
            if not clean_name:
                raise HTTPException(status_code=400, detail="Saved outfit title cannot be blank.")
        updated = db.update_saved_outfit(
            auth.user["id"],
            saved_id,
            name=clean_name,
            notes=payload.notes,
        )
        if updated is None:
            raise HTTPException(status_code=404, detail="Saved outfit not found.")
        return SavedOutfitRecord(**updated)

    @app.delete("/api/saved-outfits/{saved_id}")
    def delete_my_saved_outfit(
        saved_id: str, auth: AuthContext = Depends(require_auth)
    ) -> dict[str, Any]:
        deleted = db.delete_saved_outfit(auth.user["id"], saved_id)
        if not deleted:
            raise HTTPException(status_code=404, detail="Saved outfit not found.")
        return {"deleted": True, "id": saved_id}

    # ------------------------------------------------------------------
    # Studio v2 Endpoints: Controlled Outfits, One-Piece Replacement,
    # Reliable Gap Analysis, Egyptian Brand Catalog, Optional Weather
    # ------------------------------------------------------------------
    @app.post("/api/recommendations/controlled")
    def controlled_outfit_generation(
        payload: ControlledOutfitRequest, auth: AuthContext = Depends(require_auth)
    ) -> dict[str, Any]:
        selected_occasion = payload.occasion or auth.user["default_occasion"]
        if selected_occasion not in VALID_OCCASION_IDS:
            raise HTTPException(
                status_code=400, detail=f"Unsupported occasion '{selected_occasion}'."
            )
        selected_weather = _normalize_weather_param(payload.weather)
        shown_mode = f"controlled:{selected_weather}" if selected_weather else "controlled:any"
        shown_modes = [shown_mode] if selected_weather else ["controlled:any", "controlled"]

        all_items = db.list_items(auth.user["id"])
        events = db.list_feedback_events(auth.user["id"])
        saved_map = db.get_saved_outfit_map(auth.user["id"])
        persisted_shown = db.list_recent_shown_outfit_ids(
            auth.user["id"],
            occasion=selected_occasion,
            context_modes=shown_modes,
            limit=40,
        )
        combined_shown = list(dict.fromkeys([*persisted_shown, *payload.shown_outfit_ids]))
        recent_worn = db.get_recent_worn_outfit_ids(auth.user["id"], within_days=3)

        result = generate_controlled_outfit(
            adapter=adapter,
            user_id=auth.user["id"],
            items=all_items,
            occasion=selected_occasion,
            feedback_events=events,
            saved_outfit_map=saved_map,
            locked_item_ids=payload.locked_item_ids,
            excluded_item_ids=payload.excluded_item_ids,
            shown_outfit_ids=combined_shown,
            recent_worn_outfit_ids=recent_worn,
            current_outfit_id=payload.previous_outfit_id,
            weather=selected_weather,
            avoided_colors=auth.user.get("avoided_colors", []),
        )
        picked = result.get("outfit")
        if picked is not None and payload.record_shown:
            db.record_shown_outfit(
                user_id=auth.user["id"],
                outfit_id=picked.outfit_id,
                occasion=selected_occasion,
                mode=shown_mode,
            )
        return {
            **result,
            "outfit": picked.model_dump() if picked is not None else None,
            "alternatives": [a.model_dump() for a in result.get("alternatives", [])],
            "persisted_shown_count": len(combined_shown)
            + (1 if picked is not None and payload.record_shown else 0),
        }

    @app.post("/api/recommendations/replace-piece")
    def replace_outfit_piece(
        payload: ReplacePieceRequest, auth: AuthContext = Depends(require_auth)
    ) -> dict[str, Any]:
        selected_occasion = payload.occasion or auth.user["default_occasion"]
        if selected_occasion not in VALID_OCCASION_IDS:
            raise HTTPException(
                status_code=400, detail=f"Unsupported occasion '{selected_occasion}'."
            )
        selected_weather = _normalize_weather_param(payload.weather)

        all_items = db.list_items(auth.user["id"])
        events = db.list_feedback_events(auth.user["id"])
        saved_map = db.get_saved_outfit_map(auth.user["id"])

        result = replace_single_piece(
            adapter=adapter,
            user_id=auth.user["id"],
            items=all_items,
            occasion=selected_occasion,
            feedback_events=events,
            saved_outfit_map=saved_map,
            outfit_item_ids=payload.current_outfit_item_ids,
            replace_item_id=payload.replace_item_id,
            locked_item_ids=payload.locked_item_ids,
            excluded_item_ids=payload.excluded_item_ids,
            weather=selected_weather,
            max_alternatives=payload.limit,
        )
        return {
            **result,
            "alternatives": [
                {**alt, "outfit": alt["outfit"].model_dump()}
                for alt in result.get("alternatives", [])
            ],
        }

    @app.delete("/api/recommendations/shown-history")
    def reset_shown_history(
        occasion: str | None = Query(default=None),
        auth: AuthContext = Depends(require_auth),
    ) -> dict[str, Any]:
        if occasion and occasion not in VALID_OCCASION_IDS:
            raise HTTPException(status_code=400, detail=f"Unsupported occasion '{occasion}'.")
        cleared = db.clear_shown_history(auth.user["id"], occasion=occasion)
        return {"cleared": cleared}

    @app.get("/api/gaps/v2")
    def get_reliable_gaps_v2(
        occasion: str | None = Query(default=None),
        auth: AuthContext = Depends(require_auth),
    ) -> dict[str, Any]:
        selected_occasion = occasion or auth.user["default_occasion"]
        if selected_occasion not in VALID_OCCASION_IDS:
            raise HTTPException(
                status_code=400, detail=f"Unsupported occasion '{selected_occasion}'."
            )
        all_items = db.list_items(auth.user["id"])
        return analyze_reliable_wardrobe_gaps(
            adapter=adapter,
            user_id=auth.user["id"],
            items=all_items,
            occasion=selected_occasion,
            preferred_occasions=auth.user.get("preferred_occasions", []),
        )

    @app.get("/api/catalog/brands")
    def get_catalog_brands_public(
        _auth: AuthContext = Depends(require_auth),
    ) -> list[dict[str, Any]]:
        return list_catalog_brands(db)

    @app.get("/api/catalog/matches")
    def get_catalog_matches(
        occasion: str | None = Query(default=None),
        limit: int = Query(default=3, ge=1, le=5),
        auth: AuthContext = Depends(require_auth),
    ) -> dict[str, Any]:
        selected_occasion = occasion or auth.user["default_occasion"]
        if selected_occasion not in VALID_OCCASION_IDS:
            raise HTTPException(
                status_code=400, detail=f"Unsupported occasion '{selected_occasion}'."
            )
        all_items = db.list_items(auth.user["id"])
        gap_v2 = analyze_reliable_wardrobe_gaps(
            adapter=adapter,
            user_id=auth.user["id"],
            items=all_items,
            occasion=selected_occasion,
            preferred_occasions=auth.user.get("preferred_occasions", []),
        )
        return match_catalog_products_to_gap(
            db,
            user=auth.user,
            items=all_items,
            gap_analysis=gap_v2,
            include_synthetic_fixtures=False,
            limit=limit,
        )

    @app.post("/api/admin/catalog/brands")
    def admin_upsert_catalog_brand(
        payload: CatalogBrandUpsertRequest, _admin: AuthContext = Depends(require_admin)
    ) -> dict[str, Any]:
        status_map = {
            "approved_active": "approved",
            "pending_review": "pending_review",
            "inactive": "inactive",
        }
        try:
            return upsert_catalog_brand(
                db,
                name=payload.name,
                domain=payload.domain,
                website_url=payload.homepage_url,
                status=status_map[payload.status],
                permission_basis=payload.access_basis,
                notes=payload.permission_note or payload.caution_note,
            )
        except CatalogValidationError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/api/admin/catalog/import")
    def admin_import_catalog_product(
        payload: CatalogProductImportRequest, _admin: AuthContext = Depends(require_admin)
    ) -> dict[str, Any]:
        ret_map = {
            "menswear": "menswear",
            "womenswear": "womenswear",
            "unisex": "unisex",
            "unspecified": "unknown",
        }
        product_dict = {
            "external_id": payload.external_id,
            "title": payload.title,
            "source_url": payload.product_url,
            "image_url": payload.image_url,
            "image_permitted": bool(payload.image_permission_basis),
            "source_category": payload.source_category,
            "mapped_category": payload.mapped_category,
            "mapped_subcategory": payload.mapped_subcategory,
            "color_name": payload.color_name,
            "retailer_classification": ret_map[payload.retailer_classification],
            "size_guide_url": payload.size_guide_url,
            "is_synthetic_fixture": payload.is_synthetic_fixture,
            "status": "active" if payload.is_active else "inactive",
            "source_provenance": payload.source_provenance,
            "verified_at": payload.verified_at,
            "variants": [
                {
                    "external_variant_id": v.variant_key,
                    "size_label": v.size_label,
                    "price_amount": v.price_amount,
                    "currency": v.currency,
                    "price_excludes_delivery": payload.price_excludes_delivery,
                    "stock_status": "unknown" if v.availability == "stale" else v.availability,
                    "verified_at": v.verified_at or payload.verified_at,
                }
                for v in payload.variants
            ],
        }
        try:
            return import_catalog_products(
                db,
                brand_id=payload.brand_id,
                products=[product_dict],
                import_mode=payload.import_mode,
            )
        except CatalogValidationError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.patch("/api/admin/catalog/products/{product_id}")
    def admin_update_catalog_product_status(
        product_id: str,
        payload: CatalogProductStatusUpdateRequest,
        _admin: AuthContext = Depends(require_admin),
    ) -> dict[str, Any]:
        try:
            updated = set_catalog_product_status(
                db,
                product_id=product_id,
                status="active" if payload.is_active else "inactive",
                review_status=payload.review_status,
            )
        except CatalogValidationError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        if updated is None:
            raise HTTPException(status_code=404, detail="Catalog product not found.")
        return updated

    @app.delete("/api/admin/catalog/products/{product_id}")
    def admin_delete_catalog_product(
        product_id: str,
        _admin: AuthContext = Depends(require_admin),
    ) -> dict[str, Any]:
        if not delete_catalog_product(db, product_id=product_id):
            raise HTTPException(status_code=404, detail="Catalog product not found.")
        return {"deleted": True, "product_id": product_id}

    @app.post("/api/admin/catalog/brands/{brand_id}/link-only-review")
    def admin_update_brand_link_only_review(
        brand_id: str,
        payload: CatalogBrandLinkOnlyReviewRequest,
        _admin: AuthContext = Depends(require_admin),
    ) -> dict[str, Any]:
        try:
            updated = update_brand_link_only_review(
                db,
                brand_id=brand_id,
                link_only_status=payload.link_only_status,
                link_only_review_basis=payload.link_only_review_basis,
                egypt_origin_basis=payload.egypt_origin_basis,
                terms_checked_at=payload.terms_checked_at,
            )
        except CatalogValidationError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        if updated is None:
            raise HTTPException(status_code=404, detail="Catalog brand not found.")
        return updated

    @app.post("/api/admin/catalog/link-only/import")
    def admin_import_link_only_product(
        payload: CatalogLinkOnlyProductImportRequest,
        _admin: AuthContext = Depends(require_admin),
    ) -> dict[str, Any]:
        ret_map = {
            "menswear": "menswear",
            "womenswear": "womenswear",
            "unisex": "unisex",
            "unspecified": "unknown",
        }
        product_dict = {
            "external_id": payload.external_id,
            "title": payload.title,
            "source_url": payload.product_url,
            "image_url": payload.image_url,
            "source_category": payload.source_category or payload.mapped_category,
            "mapped_category": payload.mapped_category,
            "mapped_subcategory": payload.mapped_subcategory,
            "color_name": payload.color_name,
            "retailer_classification": ret_map[payload.retailer_classification],
            "price_amount": payload.price_amount,
            "currency": payload.currency,
            "price_excludes_delivery": payload.price_excludes_delivery,
            "stock_status": payload.stock_status,
            "review_status": payload.review_status,
            "review_basis": payload.review_basis,
            "is_synthetic_fixture": payload.is_synthetic_fixture,
            "status": "active" if payload.is_active else "inactive",
            "source_provenance": payload.source_provenance,
            "verified_at": payload.verified_at,
        }
        try:
            return import_link_only_products(
                db,
                brand_id=payload.brand_id,
                products=[product_dict],
            )
        except CatalogValidationError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.get("/api/weather")
    def get_weather_v2(
        city: str | None = Query(default=None),
        manual_condition: str | None = Query(default=None),
        days_ahead: int = Query(default=0, ge=0, le=14),
        _auth: AuthContext = Depends(require_auth),
    ) -> dict[str, Any]:
        res = resolve_weather(
            db,
            manual_condition=manual_condition,
            city=city,
            days_ahead=days_ahead,
            live_enabled=FEATURE_V2_LIVE_WEATHER,
        )
        return res.to_dict()

    # ------------------------------------------------------------------
    # Project / Pipeline Status
    # ------------------------------------------------------------------
    @app.get("/api/status", response_model=ProjectStatusResponse)
    def get_project_status(_auth: AuthContext = Depends(require_auth)) -> ProjectStatusResponse:
        return adapter.get_project_status(
            counts=db.summary_counts(),
            storage_backend=storage.backend_name,
            schema_version=db.schema_version,
        )

    # ------------------------------------------------------------------
    # Admin Dashboard APIs (Strictly Admin-Only, Read-Only Wardrobe Access)
    # ------------------------------------------------------------------
    @app.get("/api/admin/users", response_model=list[AdminUserSummary])
    def admin_list_users(
        q: str | None = Query(default=None),
        status: str | None = Query(default="all"),
        kind: str | None = Query(default="registered"),
        _admin: AuthContext = Depends(require_admin),
    ) -> list[AdminUserSummary]:
        if status not in {"all", "active", "disabled"}:
            raise HTTPException(status_code=400, detail="Unsupported status filter.")
        if kind not in {"registered", "demo", "legacy_archive", "all"}:
            raise HTTPException(status_code=400, detail="Unsupported account kind filter.")
        rows = db.list_users_for_admin(search=q, status=status, account_kind=kind)
        return [_admin_user_summary(r) for r in rows]

    @app.get("/api/admin/users/{target_user_id}", response_model=AdminUserDetailResponse)
    def admin_get_user_detail(
        target_user_id: str, _admin: AuthContext = Depends(require_admin)
    ) -> AdminUserDetailResponse:
        target = db.get_user_by_id(target_user_id)
        if target is None:
            raise HTTPException(status_code=404, detail="User not found.")

        wardrobe_items = [GarmentItem(**item) for item in db.list_items(target_user_id)]
        saved_outfits = [SavedOutfitRecord(**so) for so in db.list_saved_outfits(target_user_id)]
        feedback_events = [
            FeedbackHistoryItem(**ev) for ev in db.list_feedback_events(target_user_id)
        ]
        audit_events = [
            AdminAuditEventRecord(**a) for a in db.list_audit_events(target_user_id=target_user_id)
        ]

        return AdminUserDetailResponse(
            user=_admin_user_summary(target),
            preferences={
                "default_occasion": target["default_occasion"],
                "preferred_occasions": target["preferred_occasions"],
                "style_preferences": target["style_preferences"],
            },
            wardrobe_items=wardrobe_items,
            saved_outfits=saved_outfits,
            feedback_events=feedback_events,
            audit_events=audit_events,
        )

    @app.post("/api/admin/users/{target_user_id}/disable", response_model=AdminUserSummary)
    def admin_disable_user(
        target_user_id: str,
        payload: AdminDisableAccountRequest,
        admin: AuthContext = Depends(require_admin),
    ) -> AdminUserSummary:
        target = db.get_user_by_id(target_user_id)
        if target is None:
            raise HTTPException(status_code=404, detail="User not found.")
        if target["status"] == "disabled":
            raise HTTPException(status_code=400, detail="This account is already disabled.")

        if target["role"] == "admin" and target["account_kind"] == "registered":
            if db.count_active_admins() <= 1:
                raise HTTPException(
                    status_code=400,
                    detail="Cannot disable the last active administrator account.",
                )

        reason = payload.reason.strip()
        if len(reason) < 3:
            raise HTTPException(
                status_code=400, detail="Please enter a reason for disabling this account."
            )

        updated = db.disable_user_account(
            admin_user_id=admin.user["id"],
            target_user_id=target_user_id,
            reason=reason,
        )
        return _admin_user_summary(updated)

    @app.post("/api/admin/users/{target_user_id}/reactivate", response_model=AdminUserSummary)
    def admin_reactivate_user(
        target_user_id: str,
        payload: AdminReactivateAccountRequest,
        admin: AuthContext = Depends(require_admin),
    ) -> AdminUserSummary:
        target = db.get_user_by_id(target_user_id)
        if target is None:
            raise HTTPException(status_code=404, detail="User not found.")
        if target["account_kind"] == "legacy_archive":
            raise HTTPException(
                status_code=400,
                detail=(
                    "Archived v1 profiles are read-only snapshots and "
                    "cannot be reactivated for login."
                ),
            )
        if target["status"] == "active":
            raise HTTPException(status_code=400, detail="This account is already active.")

        updated = db.reactivate_user_account(
            admin_user_id=admin.user["id"],
            target_user_id=target_user_id,
            reason=payload.reason.strip() or "Reactivated by administrator",
        )
        return _admin_user_summary(updated)

    @app.get("/api/admin/audit", response_model=list[AdminAuditEventRecord])
    def admin_list_audit(
        limit: int = Query(default=100, ge=1, le=500),
        _admin: AuthContext = Depends(require_admin),
    ) -> list[AdminAuditEventRecord]:
        return [AdminAuditEventRecord(**a) for a in db.list_audit_events(limit=limit)]

    @app.get("/api/admin/status", response_model=ProjectStatusResponse)
    def admin_project_status(_admin: AuthContext = Depends(require_admin)) -> ProjectStatusResponse:
        return adapter.get_project_status(
            counts=db.summary_counts(),
            storage_backend=storage.backend_name,
            schema_version=db.schema_version,
        )

    # ------------------------------------------------------------------
    # Optional Single-Address Production SPA Serving (Docker / Single-Host)
    # ------------------------------------------------------------------
    import os

    frontend_dist_raw = os.environ.get("WARDIQ_STUDIO_FRONTEND_DIST", "").strip()
    if frontend_dist_raw:
        dist_dir = Path(frontend_dist_raw).expanduser().resolve()
        index_html = dist_dir / "index.html"
        assets_dir = dist_dir / "assets"
        if index_html.is_file():
            if assets_dir.is_dir():
                app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="frontend-assets")

            @app.get("/{full_path:path}", include_in_schema=False)
            def serve_spa(full_path: str) -> Response:
                if full_path.startswith("api/") or full_path == "api":
                    raise HTTPException(status_code=404, detail="API endpoint not found.")
                candidate = (dist_dir / full_path).resolve()
                try:
                    candidate.relative_to(dist_dir)
                except ValueError as exc:
                    raise HTTPException(status_code=404, detail="Not found.") from exc
                if full_path and candidate.is_file():
                    return FileResponse(candidate)
                return FileResponse(index_html)

    return app


app = create_app()
