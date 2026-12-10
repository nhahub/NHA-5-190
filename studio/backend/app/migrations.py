"""Explicit, versioned SQLite schema migrations with safe existing-data preservation.

Schema design uses standard SQL types and explicit foreign keys so it maps cleanly
to PostgreSQL when moving to Azure.
"""

from __future__ import annotations

import logging
import secrets
import sqlite3
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from app.security import hash_password, utc_now_iso

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Migration:
    version: int
    name: str
    apply_fn: Callable[[sqlite3.Connection], dict[str, int]]


def _table_exists(conn: sqlite3.Connection, table_name: str) -> bool:
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?",
        (table_name,),
    ).fetchone()
    return row is not None


def _migration_001_v1_baseline(conn: sqlite3.Connection) -> dict[str, int]:
    """Record the legacy v1 schema baseline if starting fresh or upgrading from v1."""
    had_legacy = _table_exists(conn, "profiles")
    return {"detected_legacy_v1_tables": int(had_legacy)}


def _migration_002_auth_accounts_admin_demo_saved(conn: sqlite3.Connection) -> dict[str, int]:
    """Create multi-user auth, private wardrobes, saved outfits, sessions, and admin audit tables.

    Preserves any existing pre-auth v1 profile, wardrobe item, and feedback records inside
    clearly marked read-only `legacy_archive` accounts and renames the legacy tables to
    `legacy_v1_*` so zero local data is lost.
    """
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS users (
            id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            email_normalized TEXT NOT NULL UNIQUE,
            email_display TEXT NOT NULL,
            password_hash TEXT NOT NULL,
            role TEXT NOT NULL DEFAULT 'user' CHECK (role IN ('user', 'admin')),
            account_kind TEXT NOT NULL DEFAULT 'registered'
                CHECK (account_kind IN ('registered', 'demo', 'legacy_archive')),
            status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'disabled')),
            disabled_reason TEXT,
            disabled_at TEXT,
            default_occasion TEXT NOT NULL DEFAULT 'smart_casual',
            preferred_occasions_json TEXT NOT NULL DEFAULT '["smart_casual", "casual"]',
            style_preferences_json TEXT NOT NULL DEFAULT '[]',
            demo_template_id TEXT,
            expires_at TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            last_login_at TEXT
        );

        CREATE INDEX IF NOT EXISTS idx_users_kind_status ON users(account_kind, status);
        CREATE INDEX IF NOT EXISTS idx_users_expires_at ON users(expires_at);

        CREATE TABLE IF NOT EXISTS sessions (
            id TEXT PRIMARY KEY,
            user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            token_hash TEXT NOT NULL UNIQUE,
            csrf_token TEXT NOT NULL,
            session_kind TEXT NOT NULL DEFAULT 'user' CHECK (session_kind IN ('user', 'demo')),
            created_at TEXT NOT NULL,
            expires_at TEXT NOT NULL,
            last_seen_at TEXT NOT NULL,
            revoked_at TEXT,
            revoked_reason TEXT,
            user_agent TEXT,
            ip_address TEXT
        );

        CREATE INDEX IF NOT EXISTS idx_sessions_user_id ON sessions(user_id);
        CREATE INDEX IF NOT EXISTS idx_sessions_expires_at ON sessions(expires_at);

        CREATE TABLE IF NOT EXISTS user_wardrobe_items (
            id TEXT PRIMARY KEY,
            user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            name TEXT NOT NULL,
            category TEXT NOT NULL,
            style_tags_json TEXT NOT NULL DEFAULT '[]',
            storage_key TEXT NOT NULL UNIQUE,
            storage_backend TEXT NOT NULL DEFAULT 'local',
            dominant_color_name TEXT NOT NULL,
            dominant_color_hex TEXT NOT NULL,
            color_palette_json TEXT NOT NULL,
            color_extractor_version TEXT NOT NULL,
            category_source TEXT NOT NULL,
            predicted_category TEXT,
            prediction_confidence REAL,
            width INTEGER NOT NULL,
            height INTEGER NOT NULL,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );

        CREATE INDEX IF NOT EXISTS idx_user_wardrobe_owner_created
            ON user_wardrobe_items(user_id, created_at);
        CREATE INDEX IF NOT EXISTS idx_user_wardrobe_owner_category
            ON user_wardrobe_items(user_id, category);

        CREATE TABLE IF NOT EXISTS saved_outfits (
            id TEXT PRIMARY KEY,
            user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            outfit_id TEXT NOT NULL,
            name TEXT NOT NULL,
            occasion TEXT NOT NULL,
            template_id TEXT NOT NULL,
            notes TEXT NOT NULL DEFAULT '',
            snapshot_json TEXT NOT NULL,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            UNIQUE(user_id, outfit_id)
        );

        CREATE INDEX IF NOT EXISTS idx_saved_outfits_owner_created
            ON saved_outfits(user_id, created_at);

        CREATE TABLE IF NOT EXISTS saved_outfit_items (
            saved_outfit_id TEXT NOT NULL REFERENCES saved_outfits(id) ON DELETE CASCADE,
            item_id TEXT REFERENCES user_wardrobe_items(id) ON DELETE SET NULL,
            original_item_id TEXT NOT NULL,
            item_name_snapshot TEXT NOT NULL,
            category_snapshot TEXT NOT NULL,
            position INTEGER NOT NULL,
            PRIMARY KEY (saved_outfit_id, original_item_id)
        );

        CREATE INDEX IF NOT EXISTS idx_saved_outfit_items_item
            ON saved_outfit_items(item_id);

        CREATE TABLE IF NOT EXISTS user_feedback_events (
            event_id TEXT PRIMARY KEY,
            user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            target_type TEXT NOT NULL CHECK (target_type IN ('outfit', 'item')),
            target_id TEXT NOT NULL,
            action TEXT NOT NULL CHECK (action IN ('like', 'dislike', 'clear')),
            occurred_at TEXT NOT NULL,
            source TEXT NOT NULL DEFAULT 'explicit_user'
        );

        CREATE INDEX IF NOT EXISTS idx_user_feedback_owner_time
            ON user_feedback_events(user_id, occurred_at);

        CREATE TABLE IF NOT EXISTS admin_audit_events (
            id TEXT PRIMARY KEY,
            admin_user_id TEXT NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
            target_user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            action TEXT NOT NULL CHECK (
                action IN (
                    'disable_account', 'reactivate_account', 'password_reset_cli', 'promote_admin'
                )
            ),
            reason TEXT NOT NULL,
            occurred_at TEXT NOT NULL
        );

        CREATE INDEX IF NOT EXISTS idx_admin_audit_time
            ON admin_audit_events(occurred_at);

        CREATE TABLE IF NOT EXISTS login_attempts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            rate_key TEXT NOT NULL,
            ip_address TEXT NOT NULL,
            attempted_at TEXT NOT NULL,
            succeeded INTEGER NOT NULL DEFAULT 0
        );

        CREATE INDEX IF NOT EXISTS idx_login_attempts_key_time
            ON login_attempts(rate_key, attempted_at);
        CREATE INDEX IF NOT EXISTS idx_login_attempts_ip_time
            ON login_attempts(ip_address, attempted_at);
        """
    )

    migrated_profiles = 0
    migrated_items = 0
    migrated_events = 0

    if _table_exists(conn, "profiles"):
        now = utc_now_iso()
        locked_hash = hash_password(secrets.token_urlsafe(32))
        profiles = conn.execute("SELECT * FROM profiles ORDER BY sort_order ASC, id ASC").fetchall()

        for prof in profiles:
            legacy_user_id = f"legacy_v1_{prof['id']}"
            email = f"{prof['id']}@legacy-v1.wardiq.local"
            conn.execute(
                """
                INSERT OR IGNORE INTO users (
                    id, name, email_normalized, email_display, password_hash,
                    role, account_kind, status, disabled_reason, disabled_at,
                    default_occasion, preferred_occasions_json, style_preferences_json,
                    demo_template_id, expires_at, created_at, updated_at, last_login_at
                ) VALUES (
                    ?, ?, ?, ?, ?, 'user', 'legacy_archive', 'disabled', ?, ?, ?,
                    '["smart_casual","casual"]', '[]', ?, NULL, ?, ?, NULL
                )
                """,
                (
                    legacy_user_id,
                    f"{prof['name']} (v1 Archive)",
                    email.lower(),
                    email,
                    locked_hash,
                    "Archived read-only profile migrated from pre-auth WARDIQ Studio v1.",
                    now,
                    prof["default_occasion"],
                    prof["id"],
                    now,
                    now,
                ),
            )
            migrated_profiles += 1

        if _table_exists(conn, "wardrobe_items"):
            legacy_items = conn.execute("SELECT * FROM wardrobe_items").fetchall()
            for item in legacy_items:
                legacy_user_id = f"legacy_v1_{item['profile_id']}"
                new_item_id = f"legacy_v1_{item['id']}"
                storage_key = str(item["photo_rel_path"]).replace("\\", "/")
                conn.execute(
                    """
                    INSERT OR IGNORE INTO user_wardrobe_items (
                        id, user_id, name, category, style_tags_json,
                        storage_key, storage_backend,
                        dominant_color_name, dominant_color_hex, color_palette_json,
                        color_extractor_version, category_source, predicted_category,
                        prediction_confidence, width, height, created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, 'local', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        new_item_id,
                        legacy_user_id,
                        item["name"],
                        item["category"],
                        item["style_tags_json"],
                        storage_key,
                        item["dominant_color_name"],
                        item["dominant_color_hex"],
                        item["color_palette_json"],
                        item["color_extractor_version"],
                        item["category_source"],
                        item["predicted_category"],
                        item["prediction_confidence"],
                        item["width"],
                        item["height"],
                        item["created_at"],
                        item["updated_at"],
                    ),
                )
                migrated_items += 1

        if _table_exists(conn, "feedback_events"):
            legacy_events = conn.execute("SELECT * FROM feedback_events").fetchall()
            for ev in legacy_events:
                legacy_user_id = f"legacy_v1_{ev['profile_id']}"
                new_event_id = f"legacy_v1_{ev['event_id']}"
                conn.execute(
                    """
                    INSERT OR IGNORE INTO user_feedback_events (
                        event_id, user_id, target_type, target_id, action, occurred_at, source
                    ) VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        new_event_id,
                        legacy_user_id,
                        ev["target_type"],
                        ev["target_id"],
                        ev["action"],
                        ev["occurred_at"],
                        ev["source"],
                    ),
                )
                migrated_events += 1

        # Preserve original tables under explicit legacy names instead of dropping them
        if not _table_exists(conn, "legacy_v1_feedback_events") and _table_exists(
            conn, "feedback_events"
        ):
            conn.execute("ALTER TABLE feedback_events RENAME TO legacy_v1_feedback_events")
        if not _table_exists(conn, "legacy_v1_wardrobe_items") and _table_exists(
            conn, "wardrobe_items"
        ):
            conn.execute("ALTER TABLE wardrobe_items RENAME TO legacy_v1_wardrobe_items")
        if not _table_exists(conn, "legacy_v1_profiles") and _table_exists(conn, "profiles"):
            conn.execute("ALTER TABLE profiles RENAME TO legacy_v1_profiles")

    return {
        "migrated_legacy_profiles": migrated_profiles,
        "migrated_legacy_items": migrated_items,
        "migrated_legacy_feedback_events": migrated_events,
    }


def _migration_003_item_clip_embeddings(conn: sqlite3.Connection) -> dict[str, int]:
    """Add nullable CLIP 512-d embedding storage columns to `user_wardrobe_items`."""
    cols = {
        str(row["name"])
        for row in conn.execute("PRAGMA table_info(user_wardrobe_items)").fetchall()
    }
    added = 0
    if "clip_embedding_json" not in cols:
        conn.execute("ALTER TABLE user_wardrobe_items ADD COLUMN clip_embedding_json TEXT")
        added += 1
    if "clip_model_version" not in cols:
        conn.execute("ALTER TABLE user_wardrobe_items ADD COLUMN clip_model_version TEXT")
        added += 1
    return {"added_columns": added}


def _migration_004_smart_features(conn: sqlite3.Connection) -> dict[str, int]:
    """Add onboarding/avoided-color preferences, garment season tags, and wear_logs table."""
    user_cols = {str(row["name"]) for row in conn.execute("PRAGMA table_info(users)").fetchall()}
    item_cols = {
        str(row["name"])
        for row in conn.execute("PRAGMA table_info(user_wardrobe_items)").fetchall()
    }
    added = 0
    if "onboarding_completed" not in user_cols:
        # Existing users default to 1 so they are not interrupted; new registrations pass 0
        # explicitly.
        conn.execute("ALTER TABLE users ADD COLUMN onboarding_completed INTEGER NOT NULL DEFAULT 1")
        added += 1
    if "avoided_colors_json" not in user_cols:
        conn.execute("ALTER TABLE users ADD COLUMN avoided_colors_json TEXT NOT NULL DEFAULT '[]'")
        added += 1
    if "season_tags_json" not in item_cols:
        conn.execute(
            "ALTER TABLE user_wardrobe_items ADD COLUMN season_tags_json TEXT NOT NULL DEFAULT '[]'"
        )
        added += 1

    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS wear_logs (
            id TEXT PRIMARY KEY,
            user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            outfit_id TEXT NOT NULL,
            worn_date TEXT NOT NULL,
            occasion TEXT NOT NULL,
            weather_condition TEXT,
            item_ids_json TEXT NOT NULL,
            outfit_snapshot_json TEXT NOT NULL DEFAULT '{}',
            notes TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        );

        CREATE INDEX IF NOT EXISTS idx_wear_logs_owner_date
            ON wear_logs(user_id, worn_date DESC, created_at DESC);
        """
    )
    return {"added_columns": added, "created_wear_logs": 1}


def _migration_005_studio_v2_next(conn: sqlite3.Connection) -> dict[str, int]:
    """Additive Studio v2 schema: recognition metadata, availability, history, dislike reasons,
    catalog, weather cache.
    """
    user_cols = {str(row["name"]) for row in conn.execute("PRAGMA table_info(users)").fetchall()}
    item_cols = {
        str(row["name"])
        for row in conn.execute("PRAGMA table_info(user_wardrobe_items)").fetchall()
    }
    added = 0
    for col_name, col_ddl in (
        ("max_budget_egp", "REAL"),
        ("size_top", "TEXT"),
        ("size_bottom", "TEXT"),
        ("size_footwear", "TEXT"),
        ("shopping_preference", "TEXT NOT NULL DEFAULT 'no_preference'"),
    ):
        if col_name not in user_cols:
            conn.execute(f"ALTER TABLE users ADD COLUMN {col_name} {col_ddl}")
            added += 1

    for col_name, col_ddl in (
        ("subcategory", "TEXT"),
        ("availability", "TEXT NOT NULL DEFAULT 'available'"),
        ("image_sha256", "TEXT"),
        ("recognition_model_version", "TEXT"),
        ("recognition_suggested_category", "TEXT"),
        ("recognition_suggested_subcategory", "TEXT"),
        ("recognition_confidence", "REAL"),
        ("recognition_confidence_band", "TEXT"),
        ("recognition_user_corrected", "INTEGER NOT NULL DEFAULT 0"),
    ):
        if col_name not in item_cols:
            conn.execute(f"ALTER TABLE user_wardrobe_items ADD COLUMN {col_name} {col_ddl}")
            added += 1

    conn.executescript(
        """
        CREATE INDEX IF NOT EXISTS idx_wardrobe_owner_availability
            ON user_wardrobe_items(user_id, availability);
        CREATE INDEX IF NOT EXISTS idx_wardrobe_owner_sha256
            ON user_wardrobe_items(user_id, image_sha256);

        CREATE TABLE IF NOT EXISTS outfit_feedback_reasons (
            id TEXT PRIMARY KEY,
            user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            event_id TEXT NOT NULL,
            outfit_id TEXT NOT NULL,
            reason_code TEXT NOT NULL,
            note TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_feedback_reasons_owner
            ON outfit_feedback_reasons(user_id, created_at DESC);

        CREATE TABLE IF NOT EXISTS outfit_shown_history (
            id TEXT PRIMARY KEY,
            user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
            outfit_id TEXT NOT NULL,
            occasion TEXT NOT NULL,
            context_mode TEXT NOT NULL DEFAULT 'recommendations',
            shown_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_shown_history_owner_occ
            ON outfit_shown_history(user_id, occasion, shown_at DESC);

        CREATE TABLE IF NOT EXISTS catalog_brands (
            id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            domain TEXT NOT NULL UNIQUE,
            website_url TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'pending_review'
                CHECK (status IN ('pending_review', 'approved', 'inactive')),
            permission_basis TEXT NOT NULL DEFAULT 'unverified_pending_permission',
            notes TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS catalog_products (
            id TEXT PRIMARY KEY,
            brand_id TEXT NOT NULL REFERENCES catalog_brands(id) ON DELETE CASCADE,
            external_id TEXT NOT NULL,
            source_url TEXT NOT NULL,
            title TEXT NOT NULL,
            source_category TEXT NOT NULL,
            mapped_category TEXT NOT NULL,
            mapped_subcategory TEXT,
            color_name TEXT NOT NULL,
            retailer_classification TEXT NOT NULL DEFAULT 'unknown' CHECK (
                retailer_classification IN ('menswear', 'womenswear', 'unisex', 'unknown')
            ),
            size_guide_url TEXT,
            image_url TEXT,
            image_permitted INTEGER NOT NULL DEFAULT 0,
            is_synthetic_fixture INTEGER NOT NULL DEFAULT 0,
            status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'inactive', 'stale')),
            source_provenance TEXT NOT NULL,
            verified_at TEXT NOT NULL,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            UNIQUE(brand_id, external_id)
        );
        CREATE INDEX IF NOT EXISTS idx_catalog_products_cat_status
            ON catalog_products(mapped_category, status);

        CREATE TABLE IF NOT EXISTS catalog_variants (
            id TEXT PRIMARY KEY,
            product_id TEXT NOT NULL REFERENCES catalog_products(id) ON DELETE CASCADE,
            external_variant_id TEXT NOT NULL,
            size_label TEXT NOT NULL,
            price_amount REAL,
            currency TEXT,
            price_excludes_delivery INTEGER NOT NULL DEFAULT 1,
            stock_status TEXT NOT NULL DEFAULT 'unknown' CHECK (
                stock_status IN ('in_stock', 'out_of_stock', 'unknown')
            ),
            verified_at TEXT NOT NULL,
            UNIQUE(product_id, external_variant_id)
        );
        CREATE INDEX IF NOT EXISTS idx_catalog_variants_product
            ON catalog_variants(product_id, stock_status);

        CREATE TABLE IF NOT EXISTS weather_cache (
            cache_key TEXT PRIMARY KEY,
            city TEXT NOT NULL,
            provider TEXT NOT NULL,
            units TEXT NOT NULL,
            timezone TEXT NOT NULL,
            condition_id TEXT NOT NULL,
            temp_c REAL,
            payload_json TEXT NOT NULL,
            fetched_at TEXT NOT NULL,
            expires_at TEXT NOT NULL
        );
        """
    )
    return {"added_columns": added, "created_v2_tables": 6}


def _migration_006_garment_color_provenance(conn: sqlite3.Connection) -> dict[str, object]:
    """Add garment-focused colour extraction provenance and manual-correction columns.

    Existing user wardrobe rows are preserved untouched (never silently reprocessed).
    """
    item_cols = {
        str(row["name"])
        for row in conn.execute("PRAGMA table_info(user_wardrobe_items)").fetchall()
    }
    added: list[str] = []
    for col, ddl in (
        ("color_region_method", "TEXT DEFAULT 'full_image'"),
        ("color_selection_mode", "TEXT DEFAULT 'legacy'"),
        ("color_warnings_json", "TEXT NOT NULL DEFAULT '[]'"),
        ("color_secondary_json", "TEXT NOT NULL DEFAULT '[]'"),
        ("color_is_multicolour", "INTEGER NOT NULL DEFAULT 0"),
        ("color_user_corrected", "INTEGER NOT NULL DEFAULT 0"),
        ("color_crop_box_json", "TEXT"),
    ):
        if col not in item_cols:
            conn.execute(f"ALTER TABLE user_wardrobe_items ADD COLUMN {col} {ddl}")
            added.append(f"user_wardrobe_items.{col}")
    return {"added_columns": added}


def _migration_007_link_only_catalog(conn: sqlite3.Connection) -> dict[str, object]:
    """Add scoped `link_only` catalog capability independent of full feed/image approval.

    Existing `pending_review` / `approved` feed gates remain strictly enforced and separate.
    """
    brand_cols = {
        str(row["name"]) for row in conn.execute("PRAGMA table_info(catalog_brands)").fetchall()
    }
    prod_cols = {
        str(row["name"]) for row in conn.execute("PRAGMA table_info(catalog_products)").fetchall()
    }
    added: list[str] = []
    for col, ddl in (
        ("link_only_status", "TEXT NOT NULL DEFAULT 'needs_review'"),
        ("link_only_review_basis", "TEXT NOT NULL DEFAULT ''"),
        ("egypt_origin_basis", "TEXT NOT NULL DEFAULT ''"),
        ("terms_checked_at", "TEXT"),
    ):
        if col not in brand_cols:
            conn.execute(f"ALTER TABLE catalog_brands ADD COLUMN {col} {ddl}")
            added.append(f"catalog_brands.{col}")
    for col, ddl in (
        ("record_mode", "TEXT NOT NULL DEFAULT 'full_feed'"),
        ("review_status", "TEXT NOT NULL DEFAULT 'needs_review'"),
        ("review_basis", "TEXT NOT NULL DEFAULT ''"),
        ("price_amount", "REAL"),
        ("currency", "TEXT"),
        ("price_excludes_delivery", "INTEGER NOT NULL DEFAULT 1"),
        ("stock_status", "TEXT NOT NULL DEFAULT 'unknown'"),
    ):
        if col not in prod_cols:
            conn.execute(f"ALTER TABLE catalog_products ADD COLUMN {col} {ddl}")
            added.append(f"catalog_products.{col}")
    conn.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_catalog_products_mode_review
            ON catalog_products(record_mode, review_status, status, mapped_category)
        """
    )
    return {"added_columns": added}


MIGRATIONS: list[Migration] = [
    Migration(version=1, name="001_v1_baseline", apply_fn=_migration_001_v1_baseline),
    Migration(
        version=2,
        name="002_auth_accounts_admin_demo_saved",
        apply_fn=_migration_002_auth_accounts_admin_demo_saved,
    ),
    Migration(
        version=3,
        name="003_item_clip_embeddings",
        apply_fn=_migration_003_item_clip_embeddings,
    ),
    Migration(
        version=4,
        name="004_smart_features",
        apply_fn=_migration_004_smart_features,
    ),
    Migration(
        version=5,
        name="005_studio_v2_next",
        apply_fn=_migration_005_studio_v2_next,
    ),
    Migration(
        version=6,
        name="006_garment_color_provenance",
        apply_fn=_migration_006_garment_color_provenance,
    ),
    Migration(
        version=7,
        name="007_link_only_catalog",
        apply_fn=_migration_007_link_only_catalog,
    ),
]

LATEST_SCHEMA_VERSION = MIGRATIONS[-1].version


def run_migrations(db_path: Path) -> list[dict[str, object]]:
    """Apply all pending versioned migrations transactionally."""
    db_path = Path(db_path)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path, timeout=20.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")

    applied_now: list[dict[str, object]] = []
    try:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS schema_migrations (
                version INTEGER PRIMARY KEY,
                name TEXT NOT NULL,
                applied_at TEXT NOT NULL
            )
            """
        )
        conn.commit()

        existing_versions = {
            int(row["version"])
            for row in conn.execute("SELECT version FROM schema_migrations").fetchall()
        }

        for migration in MIGRATIONS:
            if migration.version in existing_versions:
                continue
            logger.info("Applying migration %03d (%s)...", migration.version, migration.name)
            try:
                details = migration.apply_fn(conn)
                conn.execute(
                    "INSERT INTO schema_migrations (version, name, applied_at) VALUES (?, ?, ?)",
                    (migration.version, migration.name, utc_now_iso()),
                )
                conn.commit()
                applied_now.append(
                    {
                        "version": migration.version,
                        "name": migration.name,
                        "details": details,
                    }
                )
            except Exception:
                conn.rollback()
                raise
    finally:
        conn.close()

    return applied_now


def get_schema_version(db_path: Path) -> int:
    if not Path(db_path).exists():
        return 0
    conn = sqlite3.connect(db_path, timeout=10.0)
    try:
        row = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='schema_migrations'"
        ).fetchone()
        if not row:
            return 0
        ver = conn.execute("SELECT MAX(version) FROM schema_migrations").fetchone()[0]
        return int(ver) if ver is not None else 0
    finally:
        conn.close()
