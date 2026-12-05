"""Runtime configuration, paths, security settings, and WARDIQ taxonomy constants."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

BACKEND_ROOT = Path(__file__).resolve().parents[1]
STUDIO_ROOT = BACKEND_ROOT.parent
SEED_ASSETS_DIR = BACKEND_ROOT / "seed_assets"
DEMO_UPLOAD_SAMPLES_DIR = STUDIO_ROOT / "demo_upload_samples"


def _discover_repo_root() -> Path:
    candidate = STUDIO_ROOT.parent
    if (candidate / "configs" / "m3").is_dir() and (candidate / "src" / "wardiq").is_dir():
        return candidate.resolve()
    try:
        import wardiq

        pkg_root = Path(wardiq.__file__).resolve().parents[2]
        if (pkg_root / "configs" / "m3").is_dir():
            return pkg_root
    except Exception:
        pass
    return candidate.resolve()


REPO_ROOT = _discover_repo_root()

# Load optional .env in project root without overriding explicit environment variables
load_dotenv(STUDIO_ROOT / ".env", override=False)


def _resolve_path(env_value: str | None, default_path: Path) -> Path:
    if not env_value or not env_value.strip():
        return default_path.resolve()
    candidate = Path(env_value.strip())
    if not candidate.is_absolute():
        candidate = STUDIO_ROOT / candidate
    return candidate.resolve()


def _parse_bool(raw: str | None, default: bool) -> bool:
    if raw is None or not raw.strip():
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _parse_int(raw: str | None, default: int, minimum: int = 1) -> int:
    if raw is None or not raw.strip():
        return default
    try:
        value = int(raw.strip())
        return max(minimum, value)
    except ValueError:
        return default


DATA_DIR = _resolve_path(os.environ.get("WARDIQ_STUDIO_DATA_DIR"), BACKEND_ROOT / "data")
DB_PATH = _resolve_path(os.environ.get("WARDIQ_STUDIO_DB_PATH"), DATA_DIR / "wardiq_studio.db")
STORAGE_BACKEND = (os.environ.get("WARDIQ_STUDIO_STORAGE_BACKEND") or "local").strip().lower()
STORAGE_DIR = _resolve_path(
    os.environ.get("WARDIQ_STUDIO_STORAGE_DIR") or os.environ.get("WARDIQ_STUDIO_UPLOADS_DIR"),
    DATA_DIR / "uploads",
)
# Backward-compatible alias
UPLOADS_DIR = STORAGE_DIR

# Optional path to a verified, non-smoke WARDIQ ResNet category checkpoint.
CATEGORY_CHECKPOINT_ENV = os.environ.get("WARDIQ_CATEGORY_CHECKPOINT", "").strip() or None

# Optional path to a verified M3 Logistic Regression compatibility checkpoint.
M3_LR_MODEL_ENV = os.environ.get("WARDIQ_M3_LR_MODEL_PATH", "").strip() or None
DEFAULT_M3_LR_MODEL_REL = (
    Path("artifacts")
    / "m3"
    / "development_experiments"
    / "hayat_logistic_regression_v1"
    / "logistic_regression.joblib"
)


def resolve_m3_lr_model_path(explicit_path: str | None = None) -> Path | None:
    """Resolve an explicit or repo-local M3 Logistic Regression joblib path if present."""
    raw = (explicit_path if explicit_path is not None else M3_LR_MODEL_ENV) or ""
    raw = raw.strip()
    if raw:
        candidate = Path(raw).expanduser()
        if not candidate.is_absolute():
            candidate = REPO_ROOT / candidate
        candidate = candidate.resolve()
        return candidate if candidate.is_file() else None

    default_candidate = (REPO_ROOT / DEFAULT_M3_LR_MODEL_REL).resolve()
    if default_candidate.is_file():
        return default_candidate
    return None


@dataclass(frozen=True)
class SecuritySettings:
    session_secret: str | None
    cookie_name: str = "wardiq_session"
    csrf_header_name: str = "X-CSRF-Token"
    cookie_secure: bool = False
    cookie_samesite: str = "lax"
    session_ttl_hours: int = 168
    demo_ttl_hours: int = 6
    min_password_length: int = 10
    max_password_length: int = 256
    login_rate_limit_max: int = 5
    login_rate_limit_ip_max: int = 20
    login_rate_limit_window_seconds: int = 300
    cors_origins: tuple[str, ...] = (
        "http://127.0.0.1:5173",
        "http://localhost:5173",
        "http://127.0.0.1:4173",
        "http://localhost:4173",
    )


def load_security_settings() -> SecuritySettings:
    raw_origins = os.environ.get(
        "WARDIQ_STUDIO_CORS_ORIGINS",
        "http://127.0.0.1:5173,http://localhost:5173,http://127.0.0.1:4173,http://localhost:4173",
    )
    origins = tuple(o.strip() for o in raw_origins.split(",") if o.strip())
    samesite = (os.environ.get("WARDIQ_STUDIO_COOKIE_SAMESITE") or "lax").strip().lower()
    if samesite not in {"lax", "strict", "none"}:
        samesite = "lax"

    return SecuritySettings(
        session_secret=os.environ.get("WARDIQ_STUDIO_SESSION_SECRET", "").strip() or None,
        cookie_secure=_parse_bool(os.environ.get("WARDIQ_STUDIO_COOKIE_SECURE"), False),
        cookie_samesite=samesite,
        session_ttl_hours=_parse_int(os.environ.get("WARDIQ_STUDIO_SESSION_TTL_HOURS"), 168, minimum=1),
        demo_ttl_hours=_parse_int(os.environ.get("WARDIQ_STUDIO_DEMO_TTL_HOURS"), 6, minimum=1),
        login_rate_limit_max=_parse_int(os.environ.get("WARDIQ_STUDIO_LOGIN_RATE_LIMIT_MAX"), 5, minimum=1),
        login_rate_limit_window_seconds=_parse_int(
            os.environ.get("WARDIQ_STUDIO_LOGIN_RATE_LIMIT_WINDOW_SECONDS"), 300, minimum=10
        ),
        cors_origins=origins,
    )


# Upload validation constraints
MAX_UPLOAD_BYTES = 8 * 1024 * 1024  # 8 MB
MIN_UPLOAD_BYTES = 128
ALLOWED_IMAGE_FORMATS = ("JPEG", "PNG", "WEBP")
MIN_IMAGE_WIDTH = 64
MIN_IMAGE_HEIGHT = 64
MAX_IMAGE_WIDTH = 6000
MAX_IMAGE_HEIGHT = 6000
MAX_IMAGE_PIXELS = 25_000_000
THUMBNAIL_MAX_DIM = 720
MAX_WARDROBE_ITEMS_PER_USER = 80

# Canonical WARDIQ M1/M3 taxonomy categories (core template-active categories listed first)
WARDIQ_CATEGORIES: list[dict[str, object]] = [
    {"id": "top", "label": "Top", "template_active": True, "description": "Shirts, blouses, t-shirts, sweaters, knitwear"},
    {"id": "bottom", "label": "Bottom", "template_active": True, "description": "Trousers, jeans, chinos, shorts, skirts"},
    {"id": "footwear", "label": "Footwear", "template_active": True, "description": "Sneakers, loafers, boots, sandals, heels"},
    {"id": "outerwear", "label": "Outerwear", "template_active": True, "description": "Jackets, coats, blazers, trenches, vests"},
    {"id": "one_piece", "label": "One-Piece / Dress", "template_active": True, "description": "Dresses, jumpsuits, single-piece silhouettes"},
    {"id": "bag", "label": "Bag", "template_active": True, "description": "Totes, crossbody bags, shoulder bags, clutches"},
    {"id": "headwear", "label": "Headwear", "template_active": False, "description": "Hats, caps, headbands"},
    {"id": "eyewear", "label": "Eyewear", "template_active": False, "description": "Glasses and sunglasses"},
    {"id": "scarf", "label": "Scarf", "template_active": False, "description": "Scarves and neck wraps"},
    {"id": "jewellery", "label": "Jewellery", "template_active": False, "description": "Watches, necklaces, bracelets, earrings"},
    {"id": "accessory_other", "label": "Other Accessory", "template_active": False, "description": "Belts, ties, gloves, other accessories"},
]
VALID_CATEGORY_IDS = {str(c["id"]) for c in WARDIQ_CATEGORIES}

OCCASIONS: list[dict[str, str]] = [
    {"id": "casual", "label": "Casual", "description": "Relaxed everyday comfort, denim, knits, and sneakers"},
    {"id": "smart_casual", "label": "Smart Casual", "description": "Polished day-to-studio styling with crisp shirts, tailored layers, or loafers"},
    {"id": "work_formal", "label": "Work / Tailored", "description": "Structured silhouettes, refined neutrals, trousers, blouses, and sleek coats"},
    {"id": "evening", "label": "Evening Out", "description": "Elevated dresses, statement bags, tailored outerwear, and dress footwear"},
]
VALID_OCCASION_IDS = {o["id"] for o in OCCASIONS}

STYLE_TAG_OPTIONS: list[str] = [
    "casual",
    "smart_casual",
    "tailored",
    "minimalist",
    "evening",
    "relaxed",
    "structured",
]

WEATHER_CONDITIONS: list[dict[str, str]] = [
    {"id": "warm", "label": "Warm", "description": "Hot or sunny weather — breathable, light layers"},
    {"id": "mild", "label": "Mild", "description": "Comfortable spring/autumn temperatures — versatile everyday pieces"},
    {"id": "cool", "label": "Cool", "description": "Crisp or cold weather — knits, coats, and heavier layers"},
    {"id": "rainy", "label": "Rainy", "description": "Wet weather — outerwear and practical closed footwear"},
]
VALID_WEATHER_IDS = {w["id"] for w in WEATHER_CONDITIONS}

AVOIDABLE_COLOR_OPTIONS: list[str] = [
    "Black",
    "White",
    "Gray",
    "Navy",
    "Blue",
    "Beige",
    "Brown",
    "Green",
    "Olive",
    "Red",
    "Burgundy",
    "Pink",
    "Yellow",
    "Orange",
    "Purple",
]

# Curated local sample-garment gallery (always routed through normal upload screening & manual category confirmation)
DEMO_UPLOAD_SAMPLES: list[dict[str, str]] = [
    {
        "id": "sample_camel_coat",
        "name": "Camel Tailored Wool Coat",
        "filename": "camel_tailored_coat.jpg",
        "suggested_category": "outerwear",
        "hint": "Fills Nadia's Outerwear gap",
        "source_note": "WARDIQ Studio sample fixture (studio/ASSET_SOURCES.md)",
    },
    {
        "id": "sample_wide_trousers",
        "name": "Tailored Wide-Leg Trousers",
        "filename": "tailored_wide_trousers.jpg",
        "suggested_category": "bottom",
        "hint": "Fills Layla's Bottom gap",
        "source_note": "WARDIQ Studio sample fixture (studio/ASSET_SOURCES.md)",
    },
    {
        "id": "sample_messenger_bag",
        "name": "Espresso Leather Messenger Bag",
        "filename": "leather_messenger_bag.jpg",
        "suggested_category": "bag",
        "hint": "Fills Tariq's Bag gap",
        "source_note": "WARDIQ Studio generated sample (studio/ASSET_SOURCES.md)",
    },
    {
        "id": "sample_emerald_blouse",
        "name": "Emerald Draped Silk Blouse",
        "filename": "emerald_silk_blouse.jpg",
        "suggested_category": "top",
        "hint": "Editorial colour top",
        "source_note": "WARDIQ Studio generated sample (studio/ASSET_SOURCES.md)",
    },
    {
        "id": "sample_white_sneakers",
        "name": "Crisp White Canvas Low-Tops",
        "filename": "white_canvas_sneakers.jpg",
        "suggested_category": "footwear",
        "hint": "Versatile casual footwear",
        "source_note": "WARDIQ Studio generated sample (studio/ASSET_SOURCES.md)",
    },
    {
        "id": "sample_burgundy_dress",
        "name": "Burgundy Pleated Wrap Dress",
        "filename": "burgundy_wrap_dress.jpg",
        "suggested_category": "one_piece",
        "hint": "Evening / studio one-piece",
        "source_note": "WARDIQ Studio generated sample (studio/ASSET_SOURCES.md)",
    },
]
DEMO_UPLOAD_SAMPLE_BY_ID: dict[str, dict[str, str]] = {s["id"]: s for s in DEMO_UPLOAD_SAMPLES}
