"""SQLite repository layer with strict per-user ownership, sessions, saved outfits, and admin audit
trail.

All SQL uses standard relational clauses and parameter placeholders so it translates
cleanly to PostgreSQL for Azure deployment.
"""

from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import timedelta
from pathlib import Path
from typing import Any, Iterator
from uuid import uuid4

from app.config import DB_PATH
from app.migrations import get_schema_version, run_migrations
from app.security import future_utc_iso, parse_utc_iso, utc_now, utc_now_iso

_UNSET = object()


class StudioDatabase:
    """Data access layer for WARDIQ Studio."""

    def __init__(self, db_path: Path = DB_PATH, *, auto_migrate: bool = True) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        if auto_migrate:
            run_migrations(self.db_path)

    @property
    def schema_version(self) -> int:
        return get_schema_version(self.db_path)

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self.db_path, timeout=20.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    # ------------------------------------------------------------------
    # Users
    # ------------------------------------------------------------------
    def _row_to_user(self, row: sqlite3.Row) -> dict[str, Any]:
        keys = set(row.keys())
        return {
            "id": row["id"],
            "name": row["name"],
            "email": row["email_display"],
            "email_normalized": row["email_normalized"],
            "password_hash": row["password_hash"],
            "role": row["role"],
            "account_kind": row["account_kind"],
            "status": row["status"],
            "disabled_reason": row["disabled_reason"],
            "disabled_at": row["disabled_at"],
            "default_occasion": row["default_occasion"],
            "preferred_occasions": json.loads(row["preferred_occasions_json"]),
            "style_preferences": json.loads(row["style_preferences_json"]),
            "avoided_colors": json.loads(row["avoided_colors_json"])
            if "avoided_colors_json" in keys and row["avoided_colors_json"]
            else [],
            "onboarding_completed": bool(row["onboarding_completed"])
            if "onboarding_completed" in keys
            else True,
            "max_budget_egp": int(row["max_budget_egp"])
            if "max_budget_egp" in keys and row["max_budget_egp"] is not None
            else None,
            "size_top": row["size_top"] if "size_top" in keys else None,
            "size_bottom": row["size_bottom"] if "size_bottom" in keys else None,
            "size_footwear": row["size_footwear"] if "size_footwear" in keys else None,
            "shopping_preference": (
                row["shopping_preference"]
                if "shopping_preference" in keys and row["shopping_preference"]
                else "no_preference"
            ),
            "demo_template_id": row["demo_template_id"],
            "expires_at": row["expires_at"],
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
            "last_login_at": row["last_login_at"],
            "wardrobe_count": int(row["wardrobe_count"]) if "wardrobe_count" in keys else 0,
            "saved_outfit_count": int(row["saved_outfit_count"])
            if "saved_outfit_count" in keys
            else 0,
            "feedback_count": int(row["feedback_count"]) if "feedback_count" in keys else 0,
            "active_sessions": int(row["active_sessions"]) if "active_sessions" in keys else 0,
        }

    def _user_with_counts_select(self) -> str:
        now = utc_now_iso()
        return f"""
            SELECT
                u.*,
                (
                    SELECT COUNT(*) FROM user_wardrobe_items w WHERE w.user_id = u.id
                ) AS wardrobe_count,
                (
                    SELECT COUNT(*) FROM saved_outfits so WHERE so.user_id = u.id
                ) AS saved_outfit_count,
                (
                    SELECT COUNT(*) FROM (
                        SELECT f.target_id, f.action
                        FROM user_feedback_events f
                        WHERE f.user_id = u.id
                          AND f.event_id = (
                              SELECT f2.event_id
                              FROM user_feedback_events f2
                              WHERE f2.user_id = f.user_id
                                AND f2.target_type = f.target_type
                                AND f2.target_id = f.target_id
                              ORDER BY f2.occurred_at DESC, f2.event_id DESC
                              LIMIT 1
                          )
                          AND f.action IN ('like', 'dislike')
                    )
                ) AS feedback_count,
                (
                    SELECT COUNT(*) FROM sessions s
                    WHERE s.user_id = u.id
                      AND s.revoked_at IS NULL
                      AND s.expires_at > '{now}'
                ) AS active_sessions
            FROM users u
        """

    def create_user(
        self,
        *,
        user_id: str,
        name: str,
        email_normalized: str,
        email_display: str,
        password_hash: str,
        role: str = "user",
        account_kind: str = "registered",
        default_occasion: str = "smart_casual",
        preferred_occasions: list[str] | None = None,
        style_preferences: list[str] | None = None,
        avoided_colors: list[str] | None = None,
        onboarding_completed: bool = True,
        demo_template_id: str | None = None,
        expires_at: str | None = None,
    ) -> dict[str, Any]:
        now = utc_now_iso()
        pref_occ = (
            preferred_occasions if preferred_occasions is not None else [default_occasion, "casual"]
        )
        style_prefs = style_preferences if style_preferences is not None else []
        avoided = avoided_colors if avoided_colors is not None else []
        with self.connect() as conn:
            conn.execute(
                """
                INSERT INTO users (
                    id, name, email_normalized, email_display, password_hash,
                    role, account_kind, status, default_occasion,
                    preferred_occasions_json, style_preferences_json,
                    avoided_colors_json, onboarding_completed,
                    demo_template_id, expires_at, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, 'active', ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    user_id,
                    name.strip(),
                    email_normalized,
                    email_display,
                    password_hash,
                    role,
                    account_kind,
                    default_occasion,
                    json.dumps(sorted(set(pref_occ))),
                    json.dumps(sorted(set(style_prefs))),
                    json.dumps(sorted(set(avoided))),
                    1 if onboarding_completed else 0,
                    demo_template_id,
                    expires_at,
                    now,
                    now,
                ),
            )
        user = self.get_user_by_id(user_id)
        assert user is not None
        return user

    def get_user_by_id(self, user_id: str) -> dict[str, Any] | None:
        with self.connect() as conn:
            row = conn.execute(
                f"{self._user_with_counts_select()} WHERE u.id = ?",
                (user_id,),
            ).fetchone()
            return self._row_to_user(row) if row else None

    def get_user_by_email(self, email_normalized: str) -> dict[str, Any] | None:
        with self.connect() as conn:
            row = conn.execute(
                f"{self._user_with_counts_select()} WHERE u.email_normalized = ?",
                (email_normalized,),
            ).fetchone()
            return self._row_to_user(row) if row else None

    def update_user_profile(
        self,
        user_id: str,
        *,
        name: str | None = None,
        default_occasion: str | None = None,
        preferred_occasions: list[str] | None = None,
        style_preferences: list[str] | None = None,
        avoided_colors: list[str] | None = None,
        onboarding_completed: bool | None = None,
        demo_template_id: str | None = None,
        max_budget_egp: Any = _UNSET,
        size_top: Any = _UNSET,
        size_bottom: Any = _UNSET,
        size_footwear: Any = _UNSET,
        shopping_preference: Any = _UNSET,
    ) -> dict[str, Any] | None:
        existing = self.get_user_by_id(user_id)
        if existing is None:
            return None
        new_name = name.strip() if name is not None else existing["name"]
        new_default = (
            default_occasion if default_occasion is not None else existing["default_occasion"]
        )
        new_pref_occ = (
            sorted(set(preferred_occasions))
            if preferred_occasions is not None
            else existing["preferred_occasions"]
        )
        new_style = (
            sorted(set(style_preferences))
            if style_preferences is not None
            else existing["style_preferences"]
        )
        new_avoided = (
            sorted(set(avoided_colors))
            if avoided_colors is not None
            else existing["avoided_colors"]
        )
        new_onboarding = (
            onboarding_completed
            if onboarding_completed is not None
            else existing["onboarding_completed"]
        )
        new_tpl = demo_template_id if demo_template_id is not None else existing["demo_template_id"]
        new_budget = existing.get("max_budget_egp") if max_budget_egp is _UNSET else max_budget_egp
        new_size_top = existing.get("size_top") if size_top is _UNSET else size_top
        new_size_bottom = existing.get("size_bottom") if size_bottom is _UNSET else size_bottom
        new_size_footwear = (
            existing.get("size_footwear") if size_footwear is _UNSET else size_footwear
        )
        new_shopping_pref = (
            existing.get("shopping_preference", "no_preference")
            if shopping_preference is _UNSET
            else shopping_preference
        )
        with self.connect() as conn:
            conn.execute(
                """
                UPDATE users
                SET name = ?, default_occasion = ?, preferred_occasions_json = ?,
                    style_preferences_json = ?, avoided_colors_json = ?, onboarding_completed = ?,
                    demo_template_id = ?, max_budget_egp = ?, size_top = ?, size_bottom = ?,
                    size_footwear = ?, shopping_preference = ?, updated_at = ?
                WHERE id = ?
                """,
                (
                    new_name,
                    new_default,
                    json.dumps(new_pref_occ),
                    json.dumps(new_style),
                    json.dumps(new_avoided),
                    1 if new_onboarding else 0,
                    new_tpl,
                    new_budget,
                    new_size_top,
                    new_size_bottom,
                    new_size_footwear,
                    new_shopping_pref,
                    utc_now_iso(),
                    user_id,
                ),
            )
        return self.get_user_by_id(user_id)

    def update_user_password(self, user_id: str, new_password_hash: str) -> None:
        with self.connect() as conn:
            conn.execute(
                "UPDATE users SET password_hash = ?, updated_at = ? WHERE id = ?",
                (new_password_hash, utc_now_iso(), user_id),
            )

    def update_last_login(self, user_id: str) -> None:
        now = utc_now_iso()
        with self.connect() as conn:
            conn.execute(
                "UPDATE users SET last_login_at = ?, updated_at = ? WHERE id = ?",
                (now, now, user_id),
            )

    def promote_user_to_admin(self, user_id: str) -> dict[str, Any] | None:
        with self.connect() as conn:
            conn.execute(
                "UPDATE users SET role = 'admin', updated_at = ? WHERE id = ?",
                (utc_now_iso(), user_id),
            )
        return self.get_user_by_id(user_id)

    def count_active_admins(self) -> int:
        with self.connect() as conn:
            row = conn.execute(
                "SELECT COUNT(*) FROM users WHERE role = 'admin' AND status = 'active' AND "
                "account_kind = 'registered'"
            ).fetchone()
            return int(row[0]) if row else 0

    def disable_user_account(
        self, *, admin_user_id: str, target_user_id: str, reason: str
    ) -> dict[str, Any]:
        now = utc_now_iso()
        with self.connect() as conn:
            conn.execute(
                """
                UPDATE users
                SET status = 'disabled', disabled_reason = ?, disabled_at = ?, updated_at = ?
                WHERE id = ?
                """,
                (reason.strip(), now, now, target_user_id),
            )
            conn.execute(
                """
                UPDATE sessions
                SET revoked_at = ?, revoked_reason = 'account_disabled'
                WHERE user_id = ? AND revoked_at IS NULL
                """,
                (now, target_user_id),
            )
            conn.execute(
                """
                INSERT INTO admin_audit_events (
                    id, admin_user_id, target_user_id, action, reason, occurred_at
                )
                VALUES (?, ?, ?, 'disable_account', ?, ?)
                """,
                (f"aud_{uuid4().hex[:14]}", admin_user_id, target_user_id, reason.strip(), now),
            )
        updated = self.get_user_by_id(target_user_id)
        assert updated is not None
        return updated

    def reactivate_user_account(
        self, *, admin_user_id: str, target_user_id: str, reason: str
    ) -> dict[str, Any]:
        now = utc_now_iso()
        with self.connect() as conn:
            conn.execute(
                """
                UPDATE users
                SET status = 'active', disabled_reason = NULL, disabled_at = NULL, updated_at = ?
                WHERE id = ?
                """,
                (now, target_user_id),
            )
            conn.execute(
                """
                INSERT INTO admin_audit_events (
                    id, admin_user_id, target_user_id, action, reason, occurred_at
                )
                VALUES (?, ?, ?, 'reactivate_account', ?, ?)
                """,
                (f"aud_{uuid4().hex[:14]}", admin_user_id, target_user_id, reason.strip(), now),
            )
        updated = self.get_user_by_id(target_user_id)
        assert updated is not None
        return updated

    def delete_user_and_collect_storage_keys(self, user_id: str) -> list[str]:
        """Atomically revoke sessions, delete user + cascade rows,
        and return storage keys to purge.
        """
        now = utc_now_iso()
        with self.connect() as conn:
            key_rows = conn.execute(
                "SELECT storage_key FROM user_wardrobe_items WHERE user_id = ?",
                (user_id,),
            ).fetchall()
            keys = [str(r["storage_key"]) for r in key_rows]
            conn.execute(
                "UPDATE sessions SET revoked_at = ?, revoked_reason = 'account_deleted' WHERE "
                "user_id = ? AND revoked_at IS NULL",
                (now, user_id),
            )
            conn.execute("DELETE FROM users WHERE id = ?", (user_id,))
            return keys

    def list_users_for_admin(
        self,
        *,
        search: str | None = None,
        status: str | None = None,
        account_kind: str | None = "registered",
    ) -> list[dict[str, Any]]:
        clauses: list[str] = []
        params: list[Any] = []
        if account_kind and account_kind != "all":
            clauses.append("u.account_kind = ?")
            params.append(account_kind)
        if status and status != "all":
            clauses.append("u.status = ?")
            params.append(status)
        if search and search.strip():
            like = f"%{search.strip().lower()}%"
            clauses.append("(LOWER(u.name) LIKE ? OR u.email_normalized LIKE ?)")
            params.extend([like, like])

        where = f" WHERE {' AND '.join(clauses)}" if clauses else ""
        sql = f"{self._user_with_counts_select()}{where} ORDER BY u.created_at DESC, u.id ASC"
        with self.connect() as conn:
            rows = conn.execute(sql, params).fetchall()
            return [self._row_to_user(r) for r in rows]

    def list_expired_demo_users(self) -> list[dict[str, Any]]:
        now = utc_now_iso()
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT id FROM users WHERE account_kind = 'demo' AND expires_at IS NOT NULL AND "
                "expires_at <= ?",
                (now,),
            ).fetchall()
            return [dict(r) for r in rows]

    def clear_user_wardrobe_and_feedback_collect_keys(self, user_id: str) -> list[str]:
        """Used exclusively when resetting a user's own temporary demo session."""
        with self.connect() as conn:
            key_rows = conn.execute(
                "SELECT storage_key FROM user_wardrobe_items WHERE user_id = ?",
                (user_id,),
            ).fetchall()
            keys = [str(r["storage_key"]) for r in key_rows]
            conn.execute("DELETE FROM wear_logs WHERE user_id = ?", (user_id,))
            conn.execute("DELETE FROM outfit_shown_history WHERE user_id = ?", (user_id,))
            conn.execute("DELETE FROM outfit_feedback_reasons WHERE user_id = ?", (user_id,))
            conn.execute("DELETE FROM saved_outfits WHERE user_id = ?", (user_id,))
            conn.execute("DELETE FROM user_feedback_events WHERE user_id = ?", (user_id,))
            conn.execute("DELETE FROM user_wardrobe_items WHERE user_id = ?", (user_id,))
            return keys

    # ------------------------------------------------------------------
    # Sessions
    # ------------------------------------------------------------------
    def create_session(
        self,
        *,
        user_id: str,
        token_hash: str,
        csrf_token: str,
        session_kind: str,
        ttl_hours: int,
        user_agent: str | None = None,
        ip_address: str | None = None,
    ) -> dict[str, Any]:
        now = utc_now_iso()
        expires = future_utc_iso(hours=ttl_hours)
        session_id = f"sess_{uuid4().hex[:16]}"
        with self.connect() as conn:
            conn.execute(
                """
                INSERT INTO sessions (
                    id, user_id, token_hash, csrf_token, session_kind,
                    created_at, expires_at, last_seen_at, user_agent, ip_address
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    session_id,
                    user_id,
                    token_hash,
                    csrf_token,
                    session_kind,
                    now,
                    expires,
                    now,
                    (user_agent or "")[:250],
                    (ip_address or "")[:64],
                ),
            )
        return {
            "id": session_id,
            "user_id": user_id,
            "csrf_token": csrf_token,
            "session_kind": session_kind,
            "created_at": now,
            "expires_at": expires,
            "last_seen_at": now,
            "revoked_at": None,
        }

    def get_session_by_token_hash(self, token_hash: str) -> dict[str, Any] | None:
        with self.connect() as conn:
            row = conn.execute(
                "SELECT * FROM sessions WHERE token_hash = ?", (token_hash,)
            ).fetchone()
            return dict(row) if row else None

    def touch_session(self, session_id: str) -> None:
        with self.connect() as conn:
            conn.execute(
                "UPDATE sessions SET last_seen_at = ? WHERE id = ?", (utc_now_iso(), session_id)
            )

    def revoke_session(self, session_id: str, reason: str = "logout") -> None:
        with self.connect() as conn:
            conn.execute(
                "UPDATE sessions SET revoked_at = ?, revoked_reason = ? WHERE id = ? AND "
                "revoked_at IS NULL",
                (utc_now_iso(), reason, session_id),
            )

    def revoke_other_sessions(
        self, user_id: str, keep_session_id: str, reason: str = "password_changed"
    ) -> int:
        with self.connect() as conn:
            cur = conn.execute(
                """
                UPDATE sessions
                SET revoked_at = ?, revoked_reason = ?
                WHERE user_id = ? AND id != ? AND revoked_at IS NULL
                """,
                (utc_now_iso(), reason, user_id, keep_session_id),
            )
            return int(cur.rowcount)

    def revoke_all_user_sessions(self, user_id: str, reason: str = "password_reset") -> int:
        with self.connect() as conn:
            cur = conn.execute(
                """
                UPDATE sessions
                SET revoked_at = ?, revoked_reason = ?
                WHERE user_id = ? AND revoked_at IS NULL
                """,
                (utc_now_iso(), reason, user_id),
            )
            return int(cur.rowcount)

    # ------------------------------------------------------------------
    # Login Rate Limiting
    # ------------------------------------------------------------------
    def count_recent_failed_logins(
        self, *, rate_key: str, ip_address: str, window_seconds: int
    ) -> tuple[int, int]:
        cutoff = (utc_now() - timedelta(seconds=window_seconds)).isoformat(timespec="microseconds")
        with self.connect() as conn:
            key_cnt = conn.execute(
                """
                SELECT COUNT(*) FROM login_attempts
                WHERE rate_key = ? AND succeeded = 0 AND attempted_at >= ?
                """,
                (rate_key, cutoff),
            ).fetchone()[0]
            ip_cnt = conn.execute(
                """
                SELECT COUNT(*) FROM login_attempts
                WHERE ip_address = ? AND succeeded = 0 AND attempted_at >= ?
                """,
                (ip_address, cutoff),
            ).fetchone()[0]
            return int(key_cnt), int(ip_cnt)

    def record_login_attempt(self, *, rate_key: str, ip_address: str, succeeded: bool) -> None:
        with self.connect() as conn:
            if succeeded:
                conn.execute(
                    "DELETE FROM login_attempts WHERE rate_key = ? AND succeeded = 0", (rate_key,)
                )
            conn.execute(
                "INSERT INTO login_attempts (rate_key, ip_address, attempted_at, succeeded) "
                "VALUES (?, ?, ?, ?)",
                (rate_key, ip_address, utc_now_iso(), 1 if succeeded else 0),
            )

    # ------------------------------------------------------------------
    # Wardrobe Items (strictly user-scoped)
    # ------------------------------------------------------------------
    def _row_to_item(self, row: sqlite3.Row) -> dict[str, Any]:
        keys = set(row.keys())
        raw_clip = row["clip_embedding_json"] if "clip_embedding_json" in keys else None
        clip_model_version = row["clip_model_version"] if "clip_model_version" in keys else None
        clip_embedding = json.loads(raw_clip) if raw_clip else None
        return {
            "id": row["id"],
            "user_id": row["user_id"],
            "name": row["name"],
            "category": row["category"],
            "subcategory": row["subcategory"] if "subcategory" in keys else None,
            "availability": (
                row["availability"]
                if "availability" in keys and row["availability"]
                else "available"
            ),
            "style_tags": json.loads(row["style_tags_json"]),
            "season_tags": json.loads(row["season_tags_json"])
            if "season_tags_json" in keys and row["season_tags_json"]
            else [],
            "storage_key": row["storage_key"],
            "storage_backend": row["storage_backend"],
            "photo_url": f"/api/media/{row['id']}",
            "image_sha256": row["image_sha256"] if "image_sha256" in keys else None,
            "dominant_color_name": row["dominant_color_name"],
            "dominant_color_hex": row["dominant_color_hex"],
            "color_palette": json.loads(row["color_palette_json"]),
            "color_extractor_version": row["color_extractor_version"],
            "color_region_method": (
                row["color_region_method"] if "color_region_method" in keys else "full_image"
            ),
            "color_selection_mode": (
                row["color_selection_mode"] if "color_selection_mode" in keys else "legacy"
            ),
            "color_warnings": (
                json.loads(row["color_warnings_json"])
                if "color_warnings_json" in keys and row["color_warnings_json"]
                else []
            ),
            "color_secondary": (
                json.loads(row["color_secondary_json"])
                if "color_secondary_json" in keys and row["color_secondary_json"]
                else []
            ),
            "color_is_multicolour": (
                bool(row["color_is_multicolour"]) if "color_is_multicolour" in keys else False
            ),
            "color_user_corrected": (
                bool(row["color_user_corrected"]) if "color_user_corrected" in keys else False
            ),
            "color_crop_box": (
                json.loads(row["color_crop_box_json"])
                if "color_crop_box_json" in keys and row["color_crop_box_json"]
                else None
            ),
            "category_source": row["category_source"],
            "predicted_category": row["predicted_category"],
            "prediction_confidence": row["prediction_confidence"],
            "recognition_model_version": (
                row["recognition_model_version"] if "recognition_model_version" in keys else None
            ),
            "recognition_suggested_category": (
                row["recognition_suggested_category"]
                if "recognition_suggested_category" in keys
                else None
            ),
            "recognition_suggested_subcategory": (
                row["recognition_suggested_subcategory"]
                if "recognition_suggested_subcategory" in keys
                else None
            ),
            "recognition_confidence_band": (
                row["recognition_confidence_band"]
                if "recognition_confidence_band" in keys
                else None
            ),
            "recognition_user_corrected": (
                bool(row["recognition_user_corrected"])
                if "recognition_user_corrected" in keys
                else False
            ),
            "clip_embedding": clip_embedding,
            "clip_model_version": clip_model_version,
            "width": int(row["width"]),
            "height": int(row["height"]),
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        }

    def list_items(
        self,
        user_id: str,
        *,
        category: str | None = None,
        color: str | None = None,
        style: str | None = None,
        availability: str | None = None,
        q: str | None = None,
        sort: str = "newest",
    ) -> list[dict[str, Any]]:
        clauses = ["user_id = ?"]
        params: list[Any] = [user_id]
        if category:
            clauses.append("category = ?")
            params.append(category)
        if color:
            clauses.append("LOWER(dominant_color_name) = ?")
            params.append(color.strip().lower())
        if availability:
            clauses.append("COALESCE(availability, 'available') = ?")
            params.append(availability)
        if q and q.strip():
            clauses.append("LOWER(name) LIKE ?")
            params.append(f"%{q.strip().lower()}%")

        order_by = "created_at DESC, id ASC"
        if sort == "oldest":
            order_by = "created_at ASC, id ASC"
        elif sort == "name":
            order_by = "LOWER(name) ASC, id ASC"

        sql = f"SELECT * FROM user_wardrobe_items WHERE {' AND '.join(clauses)} ORDER BY {order_by}"
        with self.connect() as conn:
            rows = conn.execute(sql, params).fetchall()
            items = [self._row_to_item(r) for r in rows]

        if style:
            target_style = style.strip().lower()
            items = [i for i in items if any(t.lower() == target_style for t in i["style_tags"])]
        return items

    def get_item_for_user(self, user_id: str, item_id: str) -> dict[str, Any] | None:
        with self.connect() as conn:
            row = conn.execute(
                "SELECT * FROM user_wardrobe_items WHERE user_id = ? AND id = ?",
                (user_id, item_id),
            ).fetchone()
            return self._row_to_item(row) if row else None

    def get_item_any_owner(self, item_id: str) -> dict[str, Any] | None:
        """Used strictly by authorized media handler after verifying owner or admin role."""
        with self.connect() as conn:
            row = conn.execute(
                "SELECT * FROM user_wardrobe_items WHERE id = ?",
                (item_id,),
            ).fetchone()
            return self._row_to_item(row) if row else None

    def count_items(self, user_id: str) -> int:
        with self.connect() as conn:
            row = conn.execute(
                "SELECT COUNT(*) FROM user_wardrobe_items WHERE user_id = ?",
                (user_id,),
            ).fetchone()
            return int(row[0]) if row else 0

    def insert_item(self, item: dict[str, Any]) -> dict[str, Any]:
        clip_emb = item.get("clip_embedding")
        clip_json = json.dumps(clip_emb) if clip_emb is not None else None
        with self.connect() as conn:
            conn.execute(
                """
                INSERT INTO user_wardrobe_items (
                    id, user_id, name, category, subcategory, availability,
                    style_tags_json, season_tags_json,
                    storage_key, storage_backend, image_sha256,
                    dominant_color_name, dominant_color_hex, color_palette_json,
                    color_extractor_version, color_region_method, color_selection_mode,
                    color_warnings_json, color_secondary_json, color_is_multicolour,
                    color_user_corrected, color_crop_box_json,
                    category_source, predicted_category,
                    prediction_confidence,
                    recognition_model_version, recognition_suggested_category,
                    recognition_suggested_subcategory, recognition_confidence_band,
                    recognition_user_corrected,
                    clip_embedding_json, clip_model_version,
                    width, height, created_at, updated_at
                ) VALUES (
                    :id, :user_id, :name, :category, :subcategory, :availability,
                    :style_tags_json, :season_tags_json,
                    :storage_key, :storage_backend, :image_sha256,
                    :dominant_color_name, :dominant_color_hex, :color_palette_json,
                    :color_extractor_version, :color_region_method, :color_selection_mode,
                    :color_warnings_json, :color_secondary_json, :color_is_multicolour,
                    :color_user_corrected, :color_crop_box_json,
                    :category_source, :predicted_category,
                    :prediction_confidence,
                    :recognition_model_version, :recognition_suggested_category,
                    :recognition_suggested_subcategory, :recognition_confidence_band,
                    :recognition_user_corrected,
                    :clip_embedding_json, :clip_model_version,
                    :width, :height, :created_at, :updated_at
                )
                """,
                {
                    "id": item["id"],
                    "user_id": item["user_id"],
                    "name": item["name"],
                    "category": item["category"],
                    "subcategory": item.get("subcategory"),
                    "availability": item.get("availability", "available"),
                    "style_tags_json": json.dumps(item["style_tags"]),
                    "season_tags_json": json.dumps(item.get("season_tags", [])),
                    "storage_key": item["storage_key"],
                    "storage_backend": item.get("storage_backend", "local"),
                    "image_sha256": item.get("image_sha256"),
                    "dominant_color_name": item["dominant_color_name"],
                    "dominant_color_hex": item["dominant_color_hex"],
                    "color_palette_json": json.dumps(item["color_palette"]),
                    "color_extractor_version": item["color_extractor_version"],
                    "color_region_method": item.get("color_region_method", "full_image"),
                    "color_selection_mode": item.get("color_selection_mode", "auto"),
                    "color_warnings_json": json.dumps(item.get("color_warnings", [])),
                    "color_secondary_json": json.dumps(item.get("color_secondary", [])),
                    "color_is_multicolour": 1 if item.get("color_is_multicolour") else 0,
                    "color_user_corrected": 1 if item.get("color_user_corrected") else 0,
                    "color_crop_box_json": (
                        json.dumps(item["color_crop_box"])
                        if item.get("color_crop_box") is not None
                        else None
                    ),
                    "category_source": item["category_source"],
                    "predicted_category": item.get("predicted_category"),
                    "prediction_confidence": item.get("prediction_confidence"),
                    "recognition_model_version": item.get("recognition_model_version"),
                    "recognition_suggested_category": item.get("recognition_suggested_category"),
                    "recognition_suggested_subcategory": item.get(
                        "recognition_suggested_subcategory"
                    ),
                    "recognition_confidence_band": item.get("recognition_confidence_band"),
                    "recognition_user_corrected": 1
                    if item.get("recognition_user_corrected")
                    else 0,
                    "clip_embedding_json": clip_json,
                    "clip_model_version": item.get("clip_model_version"),
                    "width": item["width"],
                    "height": item["height"],
                    "created_at": item["created_at"],
                    "updated_at": item["updated_at"],
                },
            )
        saved = self.get_item_for_user(item["user_id"], item["id"])
        assert saved is not None
        return saved

    def find_duplicate_items_by_sha256(
        self, user_id: str, image_sha256: str
    ) -> list[dict[str, Any]]:
        if not image_sha256:
            return []
        with self.connect() as conn:
            rows = conn.execute(
                """
                SELECT id, name, category, subcategory
                FROM user_wardrobe_items
                WHERE user_id = ? AND image_sha256 = ?
                ORDER BY created_at DESC
                """,
                (user_id, image_sha256),
            ).fetchall()
            return [dict(r) for r in rows]

    def update_item(
        self,
        user_id: str,
        item_id: str,
        *,
        name: str | None = None,
        category: str | None = None,
        subcategory: Any = _UNSET,
        availability: str | None = None,
        style_tags: list[str] | None = None,
        season_tags: list[str] | None = None,
        dominant_color_name: str | None = None,
        dominant_color_hex: str | None = None,
        color_palette: list[dict[str, Any]] | None = None,
        color_extractor_version: str | None = None,
        color_region_method: str | None = None,
        color_selection_mode: str | None = None,
        color_warnings: list[str] | None = None,
        color_secondary: list[dict[str, Any]] | None = None,
        color_is_multicolour: bool | None = None,
        color_user_corrected: bool | None = None,
        color_crop_box: Any = _UNSET,
    ) -> dict[str, Any] | None:
        existing = self.get_item_for_user(user_id, item_id)
        if existing is None:
            return None
        new_name = name.strip() if name is not None else existing["name"]
        new_cat = category if category is not None else existing["category"]
        new_subcat = existing.get("subcategory") if subcategory is _UNSET else subcategory
        new_avail = (
            availability if availability is not None else existing.get("availability", "available")
        )
        new_tags = sorted(set(style_tags)) if style_tags is not None else existing["style_tags"]
        new_seasons = (
            sorted(set(season_tags)) if season_tags is not None else existing.get("season_tags", [])
        )
        new_dom_name = (
            dominant_color_name.strip()
            if dominant_color_name is not None
            else existing["dominant_color_name"]
        )
        new_dom_hex = (
            dominant_color_hex.strip().lower()
            if dominant_color_hex is not None
            else existing["dominant_color_hex"]
        )
        new_palette = color_palette if color_palette is not None else existing["color_palette"]
        new_ext_ver = (
            color_extractor_version
            if color_extractor_version is not None
            else existing["color_extractor_version"]
        )
        new_reg_method = (
            color_region_method
            if color_region_method is not None
            else existing.get("color_region_method", "full_image")
        )
        new_sel_mode = (
            color_selection_mode
            if color_selection_mode is not None
            else existing.get("color_selection_mode", "legacy")
        )
        new_warnings = (
            color_warnings if color_warnings is not None else existing.get("color_warnings", [])
        )
        new_secondary = (
            color_secondary if color_secondary is not None else existing.get("color_secondary", [])
        )
        new_multi = (
            color_is_multicolour
            if color_is_multicolour is not None
            else bool(existing.get("color_is_multicolour", False))
        )
        new_color_corr = (
            color_user_corrected
            if color_user_corrected is not None
            else bool(existing.get("color_user_corrected", False))
        )
        new_crop = existing.get("color_crop_box") if color_crop_box is _UNSET else color_crop_box
        new_source = (
            "manual_edit"
            if (category is not None and category != existing["category"])
            else existing["category_source"]
        )
        was_corrected = bool(existing.get("recognition_user_corrected", False))
        if (
            existing.get("recognition_suggested_category")
            and new_cat != existing.get("recognition_suggested_category")
        ) or (
            existing.get("recognition_suggested_subcategory")
            and new_subcat is not None
            and new_subcat != existing.get("recognition_suggested_subcategory")
        ):
            was_corrected = True
        with self.connect() as conn:
            conn.execute(
                """
                UPDATE user_wardrobe_items
                SET name = ?, category = ?, subcategory = ?, availability = ?,
                    style_tags_json = ?, season_tags_json = ?,
                    dominant_color_name = ?, dominant_color_hex = ?,
                    color_palette_json = ?, color_extractor_version = ?,
                    color_region_method = ?, color_selection_mode = ?,
                    color_warnings_json = ?, color_secondary_json = ?,
                    color_is_multicolour = ?, color_user_corrected = ?,
                    color_crop_box_json = ?,
                    category_source = ?, recognition_user_corrected = ?, updated_at = ?
                WHERE user_id = ? AND id = ?
                """,
                (
                    new_name,
                    new_cat,
                    new_subcat,
                    new_avail,
                    json.dumps(new_tags),
                    json.dumps(new_seasons),
                    new_dom_name,
                    new_dom_hex,
                    json.dumps(new_palette),
                    new_ext_ver,
                    new_reg_method,
                    new_sel_mode,
                    json.dumps(new_warnings),
                    json.dumps(new_secondary),
                    1 if new_multi else 0,
                    1 if new_color_corr else 0,
                    json.dumps(new_crop) if new_crop is not None else None,
                    new_source,
                    1 if was_corrected else 0,
                    utc_now_iso(),
                    user_id,
                    item_id,
                ),
            )
        return self.get_item_for_user(user_id, item_id)

    def delete_item(self, user_id: str, item_id: str) -> dict[str, Any] | None:
        existing = self.get_item_for_user(user_id, item_id)
        if existing is None:
            return None
        with self.connect() as conn:
            # saved_outfit_items.item_id is automatically set to NULL via ON DELETE SET NULL,
            # preserving saved outfit records cleanly with explicit missing-item flags.
            conn.execute(
                "DELETE FROM user_wardrobe_items WHERE user_id = ? AND id = ?",
                (user_id, item_id),
            )
        return existing

    # ------------------------------------------------------------------
    # Saved Outfits
    # ------------------------------------------------------------------
    def save_outfit(
        self,
        *,
        user_id: str,
        outfit_id: str,
        name: str,
        occasion: str,
        template_id: str,
        notes: str,
        pieces: list[dict[str, Any]],
        score_snapshot: dict[str, Any],
    ) -> dict[str, Any]:
        now = utc_now_iso()
        with self.connect() as conn:
            existing = conn.execute(
                "SELECT id FROM saved_outfits WHERE user_id = ? AND outfit_id = ?",
                (user_id, outfit_id),
            ).fetchone()
            if existing:
                record_id = str(existing["id"])
                conn.execute(
                    """
                    UPDATE saved_outfits
                    SET name = ?, occasion = ?, notes = ?, snapshot_json = ?, updated_at = ?
                    WHERE id = ? AND user_id = ?
                    """,
                    (
                        name.strip(),
                        occasion,
                        notes.strip(),
                        json.dumps(score_snapshot),
                        now,
                        record_id,
                        user_id,
                    ),
                )
            else:
                record_id = f"saved_{uuid4().hex[:14]}"
                conn.execute(
                    """
                    INSERT INTO saved_outfits (
                        id, user_id, outfit_id, name, occasion, template_id, notes,
                        snapshot_json, created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        record_id,
                        user_id,
                        outfit_id,
                        name.strip(),
                        occasion,
                        template_id,
                        notes.strip(),
                        json.dumps(score_snapshot),
                        now,
                        now,
                    ),
                )
                for idx, piece in enumerate(pieces):
                    conn.execute(
                        """
                        INSERT INTO saved_outfit_items (
                            saved_outfit_id, item_id, original_item_id,
                            item_name_snapshot, category_snapshot, position
                        ) VALUES (?, ?, ?, ?, ?, ?)
                        """,
                        (
                            record_id,
                            piece["id"],
                            piece["id"],
                            piece["name"],
                            piece["category"],
                            idx,
                        ),
                    )
        saved = self.get_saved_outfit(user_id, record_id)
        assert saved is not None
        return saved

    def _hydrate_saved_outfit(self, conn: sqlite3.Connection, row: sqlite3.Row) -> dict[str, Any]:
        piece_rows = conn.execute(
            """
            SELECT
                soi.item_id,
                soi.original_item_id,
                soi.item_name_snapshot,
                soi.category_snapshot,
                soi.position,
                w.name AS live_name,
                w.category AS live_category,
                w.dominant_color_name,
                w.dominant_color_hex
            FROM saved_outfit_items soi
            LEFT JOIN user_wardrobe_items w ON w.id = soi.item_id
            WHERE soi.saved_outfit_id = ?
            ORDER BY soi.position ASC
            """,
            (row["id"],),
        ).fetchall()

        pieces: list[dict[str, Any]] = []
        missing_names: list[str] = []
        for pr in piece_rows:
            is_missing = pr["item_id"] is None or pr["live_name"] is None
            if is_missing:
                missing_names.append(str(pr["item_name_snapshot"]))
            pieces.append(
                {
                    "id": str(pr["item_id"] or pr["original_item_id"]),
                    "name": str(pr["live_name"] or pr["item_name_snapshot"]),
                    "category": str(pr["live_category"] or pr["category_snapshot"]),
                    "photo_url": None if is_missing else f"/api/media/{pr['item_id']}",
                    "dominant_color_name": str(pr["dominant_color_name"] or "Removed"),
                    "dominant_color_hex": str(pr["dominant_color_hex"] or "#d4d0c7"),
                    "missing_from_wardrobe": is_missing,
                }
            )

        return {
            "id": row["id"],
            "user_id": row["user_id"],
            "outfit_id": row["outfit_id"],
            "name": row["name"],
            "occasion": row["occasion"],
            "template_id": row["template_id"],
            "notes": row["notes"],
            "pieces": pieces,
            "has_missing_items": len(missing_names) > 0,
            "missing_item_names": missing_names,
            "score_snapshot": json.loads(row["snapshot_json"]),
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        }

    def list_saved_outfits(self, user_id: str) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM saved_outfits WHERE user_id = ? ORDER BY created_at DESC, id ASC",
                (user_id,),
            ).fetchall()
            return [self._hydrate_saved_outfit(conn, r) for r in rows]

    def get_saved_outfit(self, user_id: str, saved_id: str) -> dict[str, Any] | None:
        with self.connect() as conn:
            row = conn.execute(
                "SELECT * FROM saved_outfits WHERE user_id = ? AND id = ?",
                (user_id, saved_id),
            ).fetchone()
            return self._hydrate_saved_outfit(conn, row) if row else None

    def get_saved_outfit_map(self, user_id: str) -> dict[str, str]:
        """Return {outfit_id: saved_record_id} for the user."""
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT outfit_id, id FROM saved_outfits WHERE user_id = ?",
                (user_id,),
            ).fetchall()
            return {str(r["outfit_id"]): str(r["id"]) for r in rows}

    def update_saved_outfit(
        self, user_id: str, saved_id: str, *, name: str | None = None, notes: str | None = None
    ) -> dict[str, Any] | None:
        existing = self.get_saved_outfit(user_id, saved_id)
        if existing is None:
            return None
        new_name = name.strip() if name is not None else existing["name"]
        new_notes = notes.strip() if notes is not None else existing["notes"]
        with self.connect() as conn:
            conn.execute(
                "UPDATE saved_outfits SET name = ?, notes = ?, updated_at = ? WHERE user_id = ? "
                "AND id = ?",
                (new_name, new_notes, utc_now_iso(), user_id, saved_id),
            )
        return self.get_saved_outfit(user_id, saved_id)

    def delete_saved_outfit(self, user_id: str, saved_id: str) -> bool:
        with self.connect() as conn:
            cur = conn.execute(
                "DELETE FROM saved_outfits WHERE user_id = ? AND id = ?",
                (user_id, saved_id),
            )
            return cur.rowcount > 0

    # ------------------------------------------------------------------
    # Wear Logs (Daily Styling & No-Repeat Memory)
    # ------------------------------------------------------------------
    def create_wear_log(
        self,
        *,
        user_id: str,
        outfit_id: str,
        worn_date: str,
        occasion: str,
        weather_condition: str | None,
        pieces: list[dict[str, Any]],
        notes: str = "",
    ) -> dict[str, Any]:
        log_id = f"wear_{uuid4().hex[:14]}"
        now = utc_now_iso()
        item_ids = [str(p["id"]) for p in pieces]
        snapshot = {"pieces": pieces}
        with self.connect() as conn:
            conn.execute(
                """
                INSERT INTO wear_logs (
                    id, user_id, outfit_id, worn_date, occasion, weather_condition,
                    item_ids_json, outfit_snapshot_json, notes, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    log_id,
                    user_id,
                    outfit_id,
                    worn_date,
                    occasion,
                    weather_condition,
                    json.dumps(item_ids),
                    json.dumps(snapshot),
                    notes.strip(),
                    now,
                ),
            )
        return {
            "id": log_id,
            "user_id": user_id,
            "outfit_id": outfit_id,
            "worn_date": worn_date,
            "occasion": occasion,
            "weather_condition": weather_condition,
            "item_ids": item_ids,
            "pieces": pieces,
            "notes": notes.strip(),
            "created_at": now,
        }

    def list_wear_logs(self, user_id: str, *, limit: int = 30) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(
                """
                SELECT * FROM wear_logs
                WHERE user_id = ?
                ORDER BY worn_date DESC, created_at DESC, id DESC
                LIMIT ?
                """,
                (user_id, limit),
            ).fetchall()
            items_by_id = {
                str(r["id"]): dict(r)
                for r in conn.execute(
                    "SELECT id, name, category, dominant_color_name, dominant_color_hex FROM "
                    "user_wardrobe_items WHERE user_id = ?",
                    (user_id,),
                ).fetchall()
            }

        results: list[dict[str, Any]] = []
        for row in rows:
            item_ids = json.loads(row["item_ids_json"])
            raw_snap = json.loads(row["outfit_snapshot_json"] or "{}")
            snap_pieces = raw_snap.get("pieces") or []
            hydrated_pieces: list[dict[str, Any]] = []
            for idx, pid in enumerate(item_ids):
                live = items_by_id.get(str(pid))
                snap = snap_pieces[idx] if idx < len(snap_pieces) else {}
                if live:
                    hydrated_pieces.append(
                        {
                            "id": str(live["id"]),
                            "name": str(live["name"]),
                            "category": str(live["category"]),
                            "photo_url": f"/api/media/{live['id']}",
                            "dominant_color_name": str(live["dominant_color_name"]),
                            "dominant_color_hex": str(live["dominant_color_hex"]),
                            "missing_from_wardrobe": False,
                        }
                    )
                else:
                    hydrated_pieces.append(
                        {
                            "id": str(pid),
                            "name": str(snap.get("name", "Removed garment")),
                            "category": str(snap.get("category", "other")),
                            "photo_url": None,
                            "dominant_color_name": str(snap.get("dominant_color_name", "Removed")),
                            "dominant_color_hex": str(snap.get("dominant_color_hex", "#d4d0c7")),
                            "missing_from_wardrobe": True,
                        }
                    )
            results.append(
                {
                    "id": row["id"],
                    "user_id": row["user_id"],
                    "outfit_id": row["outfit_id"],
                    "worn_date": row["worn_date"],
                    "occasion": row["occasion"],
                    "weather_condition": row["weather_condition"],
                    "item_ids": item_ids,
                    "pieces": hydrated_pieces,
                    "notes": row["notes"],
                    "created_at": row["created_at"],
                }
            )
        return results

    def get_wear_statistics(self, user_id: str) -> dict[str, Any]:
        """Lifetime counts are independent of the bounded recent-history response."""
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT outfit_id, item_ids_json, worn_date FROM wear_logs "
                "WHERE user_id = ? ORDER BY worn_date DESC, created_at DESC, id DESC",
                (user_id,),
            ).fetchall()
        counts: dict[str, int] = {}
        last_worn: dict[str, str] = {}
        today = utc_now().date().isoformat()
        worn_today_id = None
        for row in rows:
            if row["worn_date"] == today and worn_today_id is None:
                worn_today_id = row["outfit_id"]
            for item_id in set(json.loads(row["item_ids_json"])):
                counts[item_id] = counts.get(item_id, 0) + 1
                if item_id not in last_worn:
                    last_worn[item_id] = row["worn_date"]
        return {
            "total_logs": len(rows),
            "wear_counts": counts,
            "last_worn": last_worn,
            "worn_today_outfit_id": worn_today_id,
        }

    def delete_wear_log(self, user_id: str, log_id: str) -> bool:
        with self.connect() as conn:
            cur = conn.execute(
                "DELETE FROM wear_logs WHERE user_id = ? AND id = ?",
                (user_id, log_id),
            )
            return cur.rowcount > 0

    def get_recent_worn_outfit_ids(self, user_id: str, *, within_days: int = 3) -> list[str]:
        if within_days <= 0:
            return []
        cutoff_date = (utc_now() - timedelta(days=within_days)).date().isoformat()
        with self.connect() as conn:
            rows = conn.execute(
                """
                SELECT DISTINCT outfit_id FROM wear_logs
                WHERE user_id = ? AND worn_date >= ?
                ORDER BY worn_date DESC, created_at DESC
                """,
                (user_id, cutoff_date),
            ).fetchall()
            return [str(r["outfit_id"]) for r in rows]

    def find_wear_log_for_date(
        self, user_id: str, outfit_id: str, worn_date: str
    ) -> dict[str, Any] | None:
        logs = self.list_wear_logs(user_id, limit=50)
        for lg in logs:
            if lg["outfit_id"] == outfit_id and lg["worn_date"] == worn_date:
                return lg
        return None

    # ------------------------------------------------------------------
    # Shown Outfit History (Persisted Across Restarts)
    # ------------------------------------------------------------------
    def record_shown_outfit(
        self,
        *,
        user_id: str,
        outfit_id: str,
        occasion: str,
        mode: str = "controlled",
    ) -> dict[str, Any]:
        rec_id = f"shw_{uuid4().hex[:14]}"
        now = utc_now_iso()
        with self.connect() as conn:
            conn.execute(
                """
                INSERT INTO outfit_shown_history (
                    id, user_id, outfit_id, occasion, context_mode, shown_at
                )
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (rec_id, user_id, outfit_id, occasion, mode, now),
            )
        return {
            "id": rec_id,
            "user_id": user_id,
            "outfit_id": outfit_id,
            "occasion": occasion,
            "mode": mode,
            "shown_at": now,
        }

    def list_recent_shown_outfit_ids(
        self,
        user_id: str,
        *,
        occasion: str | None = None,
        context_modes: list[str] | None = None,
        limit: int = 40,
    ) -> list[str]:
        clauses = ["user_id = ?"]
        params: list[Any] = [user_id]
        if occasion:
            clauses.append("occasion = ?")
            params.append(occasion)
        if context_modes:
            placeholders = ", ".join("?" for _ in context_modes)
            clauses.append(f"context_mode IN ({placeholders})")
            params.extend(context_modes)
        where_sql = " AND ".join(clauses)
        params.append(limit)
        with self.connect() as conn:
            rows = conn.execute(
                f"""
                SELECT outfit_id FROM outfit_shown_history
                WHERE {where_sql}
                ORDER BY shown_at DESC, id DESC
                LIMIT ?
                """,
                tuple(params),
            ).fetchall()
        seen: set[str] = set()
        ordered: list[str] = []
        for r in rows:
            oid = str(r["outfit_id"])
            if oid not in seen:
                seen.add(oid)
                ordered.append(oid)
        return ordered

    def clear_shown_history(self, user_id: str, *, occasion: str | None = None) -> int:
        with self.connect() as conn:
            if occasion:
                cur = conn.execute(
                    "DELETE FROM outfit_shown_history WHERE user_id = ? AND occasion = ?",
                    (user_id, occasion),
                )
            else:
                cur = conn.execute(
                    "DELETE FROM outfit_shown_history WHERE user_id = ?",
                    (user_id,),
                )
            return int(cur.rowcount)

    # ------------------------------------------------------------------
    # Feedback Events & Optional Dislike Reasons
    # ------------------------------------------------------------------
    def record_feedback_reason(
        self,
        *,
        event_id: str,
        user_id: str,
        outfit_id: str,
        reason_code: str,
        note: str = "",
    ) -> dict[str, Any]:
        rec_id = f"fbr_{uuid4().hex[:14]}"
        now = utc_now_iso()
        with self.connect() as conn:
            conn.execute(
                """
                INSERT INTO outfit_feedback_reasons (
                    id, event_id, user_id, outfit_id, reason_code, note, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (rec_id, event_id, user_id, outfit_id, reason_code, note.strip()[:240], now),
            )
        return {
            "id": rec_id,
            "event_id": event_id,
            "user_id": user_id,
            "outfit_id": outfit_id,
            "reason_code": reason_code,
            "note": note.strip()[:240],
            "created_at": now,
        }

    def list_feedback_reasons(self, user_id: str) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(
                """
                SELECT id, event_id, user_id, outfit_id, reason_code, note, created_at
                FROM outfit_feedback_reasons
                WHERE user_id = ?
                ORDER BY created_at DESC, id DESC
                """,
                (user_id,),
            ).fetchall()
            return [dict(r) for r in rows]

    def record_feedback(
        self,
        *,
        event_id: str,
        user_id: str,
        target_type: str,
        target_id: str,
        action: str,
        occurred_at: str,
        source: str = "explicit_user",
    ) -> dict[str, Any]:
        with self.connect() as conn:
            conn.execute(
                """
                INSERT INTO user_feedback_events (
                    event_id, user_id, target_type, target_id, action, occurred_at, source
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (event_id, user_id, target_type, target_id, action, occurred_at, source),
            )
        return {
            "event_id": event_id,
            "user_id": user_id,
            "target_type": target_type,
            "target_id": target_id,
            "action": action,
            "occurred_at": occurred_at,
            "source": source,
        }

    def list_feedback_events(self, user_id: str) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(
                """
                SELECT event_id, user_id, target_type, target_id, action, occurred_at, source
                FROM user_feedback_events
                WHERE user_id = ?
                ORDER BY occurred_at ASC, event_id ASC
                """,
                (user_id,),
            ).fetchall()
            return [dict(r) for r in rows]

    # ------------------------------------------------------------------
    # Admin Audit Trail & Summary Counts
    # ------------------------------------------------------------------
    def list_audit_events(
        self, *, target_user_id: str | None = None, limit: int = 100
    ) -> list[dict[str, Any]]:
        where = "WHERE a.target_user_id = ?" if target_user_id else ""
        params: list[Any] = [target_user_id] if target_user_id else []
        params.append(limit)
        sql = f"""
            SELECT
                a.id,
                a.admin_user_id,
                adm.name AS admin_name,
                adm.email_display AS admin_email,
                a.target_user_id,
                tgt.name AS target_name,
                tgt.email_display AS target_email,
                a.action,
                a.reason,
                a.occurred_at
            FROM admin_audit_events a
            JOIN users adm ON adm.id = a.admin_user_id
            JOIN users tgt ON tgt.id = a.target_user_id
            {where}
            ORDER BY a.occurred_at DESC, a.id DESC
            LIMIT ?
        """
        with self.connect() as conn:
            rows = conn.execute(sql, params).fetchall()
            return [dict(r) for r in rows]

    def summary_counts(self) -> dict[str, int]:
        with self.connect() as conn:
            registered = conn.execute(
                "SELECT COUNT(*) FROM users WHERE account_kind = 'registered'"
            ).fetchone()[0]
            active_demos = conn.execute(
                "SELECT COUNT(*) FROM users WHERE account_kind = 'demo'"
            ).fetchone()[0]
            legacy_archives = conn.execute(
                "SELECT COUNT(*) FROM users WHERE account_kind = 'legacy_archive'"
            ).fetchone()[0]
            items = conn.execute("SELECT COUNT(*) FROM user_wardrobe_items").fetchone()[0]
            saved = conn.execute("SELECT COUNT(*) FROM saved_outfits").fetchone()[0]
            events = conn.execute("SELECT COUNT(*) FROM user_feedback_events").fetchone()[0]
            audits = conn.execute("SELECT COUNT(*) FROM admin_audit_events").fetchone()[0]
            return {
                "registered_users": int(registered),
                "active_demo_sessions": int(active_demos),
                "legacy_v1_archives": int(legacy_archives),
                "wardrobe_items": int(items),
                "saved_outfits": int(saved),
                "feedback_events": int(events),
                "audit_events": int(audits),
            }

    def is_session_expired(self, session: dict[str, Any]) -> bool:
        return parse_utc_iso(session["expires_at"]) <= utc_now()
