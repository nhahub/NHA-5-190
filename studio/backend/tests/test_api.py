"""Comprehensive backend test suite for WARDIQ Studio v2 (Auth, Garment Detector, Ownership, Admin,
Demo, Migration).
"""

from __future__ import annotations

import io
import os
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

import pytest
from app.config import SEED_ASSETS_DIR, SecuritySettings
from app.db import StudioDatabase
from app.garment_detector import REJECTED_MESSAGE, UNCERTAIN_MESSAGE, GarmentDetectionResult
from app.main import create_app
from app.migrations import LATEST_SCHEMA_VERSION, get_schema_version, run_migrations
from app.security import hash_password
from app.seed_data import cleanup_expired_demo_sessions
from fastapi.testclient import TestClient
from PIL import Image

FIXTURES_DIR = Path(__file__).resolve().parent / "fixtures"


def _load_sample_garment_bytes() -> bytes:
    override = os.environ.get("WARDIQ_TEST_GARMENT_PATH", "").strip()
    if override:
        p = Path(override).expanduser()
        if p.is_file():
            return p.read_bytes()
    return _seed_photo_bytes("tariq_top_grey_knit.jpg")


def _seed_photo_bytes(filename: str, *, as_format: str | None = None) -> bytes:
    path = SEED_ASSETS_DIR / filename
    if not as_format:
        return path.read_bytes()
    with Image.open(path) as img:
        buf = io.BytesIO()
        img.convert("RGB").save(buf, format=as_format)
        return buf.getvalue()


def _csrf_headers(csrf_token: str) -> dict[str, str]:
    return {"X-CSRF-Token": csrf_token}


@pytest.fixture()
def app_factory(tmp_path: Path):
    db_path = tmp_path / "studio_test.db"
    storage_dir = tmp_path / "uploads"

    def _build(
        *, security_settings: SecuritySettings | None = None, checkpoint_path: str | None = None
    ):
        settings = security_settings or SecuritySettings(
            session_secret="test-pepper-secret-do-not-use-in-prod",
            cookie_secure=False,
            cookie_samesite="lax",
            session_ttl_hours=24,
            demo_ttl_hours=4,
            login_rate_limit_max=3,
            login_rate_limit_window_seconds=300,
        )
        return create_app(
            db_path=db_path,
            storage_dir=storage_dir,
            checkpoint_path=checkpoint_path,
            security_settings=settings,
        )

    return _build, db_path, storage_dir


def _register_user(client: TestClient, name: str, email: str, password: str) -> dict:
    res = client.post(
        "/api/auth/register",
        json={"name": name, "email": email, "password": password},
    )
    assert res.status_code == 201, res.text
    return res.json()


def test_garment_detector_preview_and_save_enforcement(app_factory) -> None:
    """Verify real CLIP garment screening on hoodie, garments, sky, pet, screenshot, uncertain, and
    invalid files.
    """
    build, _db_path, storage_dir = app_factory
    app = build()

    with TestClient(app) as client:
        reg = _register_user(
            client, "Detector Tester", "detector@example.com", "garment detector passphrase 2026"
        )
        csrf = reg["csrf_token"]

        # 1. Real garment photo -> accepted on preview AND final save
        hoodie_bytes = _load_sample_garment_bytes()
        inspect_hoodie = client.post(
            "/api/uploads/inspect",
            files={"file": ("black_hoodie.jpg", hoodie_bytes, "image/jpeg")},
            headers=_csrf_headers(csrf),
        )
        assert inspect_hoodie.status_code == 200, inspect_hoodie.text
        assert inspect_hoodie.json()["garment_check_status"] == "accepted"
        assert inspect_hoodie.json()["garment_confidence"] >= 0.72

        save_hoodie = client.post(
            "/api/wardrobe/items",
            files={"file": ("black_hoodie.jpg", hoodie_bytes, "image/jpeg")},
            data={"name": "Black Hoodie", "category": "top", "style_tags": "casual,relaxed"},
            headers=_csrf_headers(csrf),
        )
        assert save_hoodie.status_code == 201, save_hoodie.text
        assert save_hoodie.json()["name"] == "Black Hoodie"

        # 2. Other real clothing photos -> accepted on preview
        for garment_file in (
            "nadia_top_white_tee.jpg",
            "nadia_shoe_white_sneakers.jpg",
            "layla_dress_emerald_midi.jpg",
        ):
            res = client.post(
                "/api/uploads/inspect",
                files={"file": (garment_file, _seed_photo_bytes(garment_file), "image/jpeg")},
                headers=_csrf_headers(csrf),
            )
            assert res.status_code == 200, f"{garment_file}: {res.text}"
            assert res.json()["garment_check_status"] == "accepted"

        # 3. Clearly non-clothing photos (sky, pet, screenshot) -> rejected on BOTH preview AND
        # direct final save
        non_clothing_cases = [
            ("sample_sky.jpg", "image/jpeg"),
            ("sample_pet.jpg", "image/jpeg"),
            ("sample_screenshot.png", "image/png"),
        ]
        for fname, mime in non_clothing_cases:
            fpath = FIXTURES_DIR / fname
            assert fpath.is_file(), f"Missing non-clothing fixture {fpath}"
            raw = fpath.read_bytes()

            preview_res = client.post(
                "/api/uploads/inspect",
                files={"file": (fname, raw, mime)},
                headers=_csrf_headers(csrf),
            )
            assert preview_res.status_code == 422, (
                f"Expected 422 for {fname}, got {preview_res.status_code}: {preview_res.text}"
            )
            assert preview_res.json()["detail"] == REJECTED_MESSAGE

            # Direct save (skipping preview) MUST enforce the exact same rejection!
            save_res = client.post(
                "/api/wardrobe/items",
                files={"file": (fname, raw, mime)},
                data={"name": "Fake Clothing", "category": "top"},
                headers=_csrf_headers(csrf),
            )
            assert save_res.status_code == 422, f"Direct save must reject {fname}: {save_res.text}"
            assert save_res.json()["detail"] == REJECTED_MESSAGE

        # 4. Uncertain garment image -> returns 422 asking for a clearer photo on both preview &
        # save
        uncertain_res = GarmentDetectionResult(
            decision="uncertain",
            garment_confidence=0.52,
            top_label="a fashion product photograph",
            message=UNCERTAIN_MESSAGE,
            model_id="openai/clip-vit-base-patch32",
            mode="clip_zero_shot",
        )
        with (
            patch.object(app.state.adapter, "detect_garment", return_value=uncertain_res),
            patch.object(
                app.state.adapter,
                "detect_garment_and_embed",
                return_value=(uncertain_res, [0.0] * 512, "mock"),
            ),
        ):
            u_preview = client.post(
                "/api/uploads/inspect",
                files={"file": ("blurry.jpg", hoodie_bytes, "image/jpeg")},
                headers=_csrf_headers(csrf),
            )
            assert u_preview.status_code == 422
            assert "clearer photo" in u_preview.json()["detail"].lower()

            u_save = client.post(
                "/api/wardrobe/items",
                files={"file": ("blurry.jpg", hoodie_bytes, "image/jpeg")},
                data={"name": "Blurry Item", "category": "top"},
                headers=_csrf_headers(csrf),
            )
            assert u_save.status_code == 422
            assert "clearer photo" in u_save.json()["detail"].lower()

        # 5. Invalid non-image file -> rejected with 400
        invalid_res = client.post(
            "/api/uploads/inspect",
            files={
                "file": (
                    "not_an_image.jpg",
                    b"plain text masquerading as a photo " * 15,
                    "image/jpeg",
                )
            },
            headers=_csrf_headers(csrf),
        )
        assert invalid_res.status_code == 400

        # Confirm ONLY the 1 accepted black hoodie was saved to DB and storage
        items = client.get("/api/wardrobe/items").json()
        assert len(items) == 1
        assert items[0]["name"] == "Black Hoodie"
        saved_files = list((storage_dir / "users" / reg["user"]["id"]).glob("*.jpg"))
        assert len(saved_files) == 1


def test_registration_duplicate_email_long_passphrase_and_login(app_factory) -> None:
    build, _db_path, _storage_dir = app_factory
    app = build()

    with TestClient(app) as client:
        short_res = client.post(
            "/api/auth/register",
            json={"name": "Alice", "email": "alice@example.com", "password": "short"},
        )
        assert short_res.status_code == 400

        long_passphrase = (
            "my very long editorial wardrobe passphrase with spaces and punctuation 2026! "
            "#wardiq-studio-secure"
        )
        reg = _register_user(client, "Alice Designer", "  Alice@Example.com ", long_passphrase)
        assert reg["user"]["role"] == "user"
        assert reg["user"]["email"] == "Alice@Example.com"
        assert reg["csrf_token"]

        dup_res = client.post(
            "/api/auth/register",
            json={
                "name": "Alice 2",
                "email": "alice@example.com",
                "password": "another valid passphrase",
            },
        )
        assert dup_res.status_code == 409

        bad_email = client.post(
            "/api/auth/login",
            json={"email": "nobody@example.com", "password": "some random passphrase"},
        )
        bad_pw = client.post(
            "/api/auth/login",
            json={"email": "alice@example.com", "password": "wrong passphrase here"},
        )
        assert bad_email.status_code == 401
        assert bad_pw.status_code == 401
        assert bad_email.json()["detail"] == bad_pw.json()["detail"] == "Invalid email or password."

        old_cookie = client.cookies.get("wardiq_session")
        login_res = client.post(
            "/api/auth/login",
            json={"email": "ALICE@EXAMPLE.COM", "password": long_passphrase},
        )
        assert login_res.status_code == 200
        new_cookie = client.cookies.get("wardiq_session")
        assert new_cookie and new_cookie != old_cookie


def test_session_persistence_expiration_logout_and_csrf(app_factory) -> None:
    build, db_path, _storage_dir = app_factory
    app = build()

    with TestClient(app) as client:
        reg = _register_user(client, "Maya", "maya@example.com", "correct horse battery staple")
        csrf = reg["csrf_token"]
        session_cookie = client.cookies.get("wardiq_session")
        assert session_cookie

        no_csrf = client.patch("/api/account", json={"name": "Maya Updated"})
        assert no_csrf.status_code == 403
        bad_csrf = client.patch(
            "/api/account",
            json={"name": "Maya Updated"},
            headers=_csrf_headers("wrong-csrf-token"),
        )
        assert bad_csrf.status_code == 403

        ok_patch = client.patch(
            "/api/account",
            json={"name": "Maya Updated"},
            headers=_csrf_headers(csrf),
        )
        assert ok_patch.status_code == 200
        assert ok_patch.json()["name"] == "Maya Updated"

    restarted_app = build()
    with TestClient(restarted_app) as client:
        client.cookies.set("wardiq_session", session_cookie)
        me = client.get("/api/auth/me")
        assert me.status_code == 200
        assert me.json()["user"]["name"] == "Maya Updated"

        out = client.post("/api/auth/logout", headers=_csrf_headers(me.json()["csrf_token"]))
        assert out.status_code == 200
        client.cookies.set("wardiq_session", session_cookie)
        assert client.get("/api/auth/me").status_code == 401

        relogin = client.post(
            "/api/auth/login",
            json={"email": "maya@example.com", "password": "correct horse battery staple"},
        )
        assert relogin.status_code == 200
        past = (datetime.now(timezone.utc) - timedelta(hours=2)).isoformat(timespec="microseconds")
        with sqlite3.connect(db_path) as conn:
            conn.execute("UPDATE sessions SET expires_at = ?", (past,))
        assert client.get("/api/auth/me").status_code == 401


def test_password_change_revokes_other_sessions(app_factory) -> None:
    build, _db_path, _storage_dir = app_factory
    app = build()

    with TestClient(app) as client_a, TestClient(app) as client_b:
        reg = _register_user(client_a, "Samir", "samir@example.com", "initial passphrase 123")
        csrf_a = reg["csrf_token"]

        login_b = client_b.post(
            "/api/auth/login",
            json={"email": "samir@example.com", "password": "initial passphrase 123"},
        )
        assert login_b.status_code == 200

        ch = client_a.post(
            "/api/account/change-password",
            json={
                "current_password": "initial passphrase 123",
                "new_password": "brand new passphrase 456",
            },
            headers=_csrf_headers(csrf_a),
        )
        assert ch.status_code == 200
        assert ch.json()["other_sessions_revoked"] >= 1

        assert client_a.get("/api/auth/me").status_code == 200
        assert client_b.get("/api/auth/me").status_code == 401


def test_user_ownership_isolation_saved_outfits_and_account_deletion_cleanup(app_factory) -> None:
    build, _db_path, storage_dir = app_factory
    app = build()

    with TestClient(app) as client_a, TestClient(app) as client_b:
        reg_a = _register_user(client_a, "User A", "usera@example.com", "user a passphrase 101")
        csrf_a = reg_a["csrf_token"]
        reg_b = _register_user(client_b, "User B", "userb@example.com", "user b passphrase 202")
        csrf_b = reg_b["csrf_token"]

        # Real garment photos in JPEG, PNG, and WebP formats
        top_a = client_a.post(
            "/api/wardrobe/items",
            files={"file": ("top.jpg", _seed_photo_bytes("nadia_top_white_tee.jpg"), "image/jpeg")},
            data={"name": "A Crisp Tee", "category": "top", "style_tags": "casual,minimalist"},
            headers=_csrf_headers(csrf_a),
        ).json()
        bottom_a = client_a.post(
            "/api/wardrobe/items",
            files={
                "file": (
                    "bottom.png",
                    _seed_photo_bytes("nadia_bottom_black_trousers.jpg", as_format="PNG"),
                    "image/png",
                )
            },
            data={
                "name": "A Navy Trousers",
                "category": "bottom",
                "style_tags": "tailored,smart_casual",
            },
            headers=_csrf_headers(csrf_a),
        ).json()
        shoe_a = client_a.post(
            "/api/wardrobe/items",
            files={
                "file": (
                    "shoe.webp",
                    _seed_photo_bytes("nadia_shoe_white_sneakers.jpg", as_format="WEBP"),
                    "image/webp",
                )
            },
            data={
                "name": "A Leather Loafers",
                "category": "footwear",
                "style_tags": "smart_casual",
            },
            headers=_csrf_headers(csrf_a),
        ).json()

        assert bottom_a["id"] and shoe_a["id"]

        assert client_a.get(top_a["photo_url"]).status_code == 200
        assert client_b.get(top_a["photo_url"]).status_code in (403, 404)
        with TestClient(app) as anon:
            assert anon.get(top_a["photo_url"]).status_code == 401

        assert client_b.get("/api/wardrobe/items").json() == []
        assert (
            client_b.patch(
                f"/api/wardrobe/items/{top_a['id']}",
                json={"name": "Hacked"},
                headers=_csrf_headers(csrf_b),
            ).status_code
            == 404
        )
        assert (
            client_b.delete(
                f"/api/wardrobe/items/{top_a['id']}",
                headers=_csrf_headers(csrf_b),
            ).status_code
            == 404
        )

        recs_a = client_a.get("/api/recommendations?occasion=smart_casual").json()
        assert len(recs_a["outfits"]) == 1
        outfit_id = recs_a["outfits"][0]["outfit_id"]
        saved = client_a.post(
            "/api/saved-outfits",
            json={"outfit_id": outfit_id, "occasion": "smart_casual", "name": "Studio Favorite"},
            headers=_csrf_headers(csrf_a),
        )
        assert saved.status_code == 201
        assert saved.json()["has_missing_items"] is False

        del_top = client_a.delete(
            f"/api/wardrobe/items/{top_a['id']}", headers=_csrf_headers(csrf_a)
        )
        assert del_top.status_code == 200
        saved_after = client_a.get("/api/saved-outfits").json()
        assert len(saved_after) == 1
        assert saved_after[0]["has_missing_items"] is True
        assert "A Crisp Tee" in saved_after[0]["missing_item_names"]

        user_a_files_before = list((storage_dir / "users" / reg_a["user"]["id"]).glob("*.jpg"))
        assert len(user_a_files_before) == 2

        bad_del = client_a.post(
            "/api/account/delete",
            json={"password": "user a passphrase 101", "confirmation_text": "nope"},
            headers=_csrf_headers(csrf_a),
        )
        assert bad_del.status_code == 400

        ok_del = client_a.post(
            "/api/account/delete",
            json={"password": "user a passphrase 101", "confirmation_text": "DELETE"},
            headers=_csrf_headers(csrf_a),
        )
        assert ok_del.status_code == 200
        assert ok_del.json()["removed_photos"] == 2
        assert not (storage_dir / "users" / reg_a["user"]["id"]).exists()
        assert client_a.get("/api/auth/me").status_code == 401


def test_admin_permissions_readonly_inspection_disable_audit_and_last_admin_guard(
    app_factory,
) -> None:
    build, db_path, _storage_dir = app_factory
    app = build()

    db = StudioDatabase(db_path=db_path, auto_migrate=True)
    admin_user = db.create_user(
        user_id="usr_admin_001",
        name="Lead Admin",
        email_normalized="admin@wardiq.local",
        email_display="admin@wardiq.local",
        password_hash=hash_password("admin master passphrase 99"),
        role="admin",
        account_kind="registered",
    )

    with TestClient(app) as user_client, TestClient(app) as admin_client:
        member = _register_user(
            user_client, "Hana Member", "hana@example.com", "hana passphrase 888"
        )
        csrf_u = member["csrf_token"]
        member_id = member["user"]["id"]

        item = user_client.post(
            "/api/wardrobe/items",
            files={
                "file": ("coat.jpg", _seed_photo_bytes("layla_outer_trench_coat.jpg"), "image/jpeg")
            },
            data={"name": "Hana Coat", "category": "outerwear"},
            headers=_csrf_headers(csrf_u),
        ).json()

        assert user_client.get("/api/admin/users").status_code == 403
        assert user_client.get("/api/admin/audit").status_code == 403
        assert (
            user_client.post(
                f"/api/admin/users/{member_id}/disable",
                json={"reason": "attempt"},
                headers=_csrf_headers(csrf_u),
            ).status_code
            == 403
        )

        adm_login = admin_client.post(
            "/api/auth/login",
            json={"email": "admin@wardiq.local", "password": "admin master passphrase 99"},
        )
        assert adm_login.status_code == 200
        csrf_a = adm_login.json()["csrf_token"]

        users = admin_client.get("/api/admin/users?q=hana").json()
        assert len(users) == 1 and users[0]["id"] == member_id
        detail = admin_client.get(f"/api/admin/users/{member_id}").json()
        assert detail["user"]["wardrobe_count"] == 1
        assert detail["wardrobe_items"][0]["name"] == "Hana Coat"
        assert admin_client.get(item["photo_url"]).status_code == 200

        last_adm = admin_client.post(
            f"/api/admin/users/{admin_user['id']}/disable",
            json={"reason": "self disable test"},
            headers=_csrf_headers(csrf_a),
        )
        assert last_adm.status_code == 400
        assert "last active administrator" in last_adm.json()["detail"].lower()

        dis = admin_client.post(
            f"/api/admin/users/{member_id}/disable",
            json={"reason": "Demo policy test disable"},
            headers=_csrf_headers(csrf_a),
        )
        assert dis.status_code == 200
        assert dis.json()["status"] == "disabled"

        revoked_me = user_client.get("/api/auth/me")
        assert revoked_me.status_code == 403
        assert "disabled" in revoked_me.json()["detail"].lower()

        blocked_login = user_client.post(
            "/api/auth/login",
            json={"email": "hana@example.com", "password": "hana passphrase 888"},
        )
        assert blocked_login.status_code == 403

        react = admin_client.post(
            f"/api/admin/users/{member_id}/reactivate",
            json={"reason": "Review completed"},
            headers=_csrf_headers(csrf_a),
        )
        assert react.status_code == 200
        assert react.json()["status"] == "active"

        audit = admin_client.get("/api/admin/audit").json()
        actions = [a["action"] for a in audit]
        assert "disable_account" in actions
        assert "reactivate_account" in actions

        relogin = user_client.post(
            "/api/auth/login",
            json={"email": "hana@example.com", "password": "hana passphrase 888"},
        )
        assert relogin.status_code == 200


def test_login_rate_limiting(app_factory) -> None:
    build, _db_path, _storage_dir = app_factory
    app = build()

    with TestClient(app) as client:
        for _ in range(3):
            res = client.post(
                "/api/auth/login",
                json={"email": "rate@example.com", "password": "wrong password 123"},
            )
            assert res.status_code == 401

        limited = client.post(
            "/api/auth/login",
            json={"email": "rate@example.com", "password": "wrong password 123"},
        )
        assert limited.status_code == 429
        assert "Retry-After" in limited.headers


def test_isolated_demo_sessions_reset_guard_and_expiration_cleanup(app_factory) -> None:
    build, db_path, storage_dir = app_factory
    app = build()

    with TestClient(app) as demo1, TestClient(app) as demo2, TestClient(app) as reg_client:
        reg = _register_user(reg_client, "Real User", "real@example.com", "real account passphrase")
        csrf_reg = reg["csrf_token"]
        reg_item = reg_client.post(
            "/api/wardrobe/items",
            files={"file": ("tee.jpg", _seed_photo_bytes("nadia_top_white_tee.jpg"), "image/jpeg")},
            data={"name": "My Private Shirt", "category": "top"},
            headers=_csrf_headers(csrf_reg),
        ).json()

        assert (
            reg_client.post("/api/demo/reset", headers=_csrf_headers(csrf_reg)).status_code == 403
        )

        from app.seed_data import TEMPLATE_ITEMS

        expected_nadia = len(TEMPLATE_ITEMS["nadia_capsule"])
        d1 = demo1.post("/api/demo/start", json={"template_id": "nadia_capsule"}).json()
        d2 = demo2.post("/api/demo/start", json={"template_id": "nadia_capsule"}).json()
        assert d1["user"]["id"] != d2["user"]["id"]
        csrf_d1 = d1["csrf_token"]

        uploaded_d1 = demo1.post(
            "/api/wardrobe/items",
            files={
                "file": ("coat.jpg", _seed_photo_bytes("layla_outer_trench_coat.jpg"), "image/jpeg")
            },
            data={"name": "Demo 1 Only Coat", "category": "outerwear"},
            headers=_csrf_headers(csrf_d1),
        ).json()
        assert len(demo1.get("/api/wardrobe/items").json()) == expected_nadia + 1
        assert len(demo2.get("/api/wardrobe/items").json()) == expected_nadia
        assert demo2.get(uploaded_d1["photo_url"]).status_code in (403, 404)

        reset_d1 = demo1.post("/api/demo/reset", headers=_csrf_headers(csrf_d1))
        assert reset_d1.status_code == 200
        assert len(demo1.get("/api/wardrobe/items").json()) == expected_nadia
        assert len(reg_client.get("/api/wardrobe/items").json()) == 1
        assert reg_client.get(reg_item["photo_url"]).status_code == 200

        past = (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat(timespec="microseconds")
        with sqlite3.connect(db_path) as conn:
            conn.execute("UPDATE users SET expires_at = ? WHERE id = ?", (past, d2["user"]["id"]))
        cleaned = cleanup_expired_demo_sessions(app.state.db, app.state.storage)
        assert cleaned["removed_demo_accounts"] == 1
        assert cleaned["removed_photo_files"] == expected_nadia
        assert not (storage_dir / "demos" / d2["user"]["id"]).exists()


def test_legacy_v1_schema_migration_preserves_existing_data(tmp_path: Path) -> None:
    legacy_db = tmp_path / "legacy_v1.db"
    conn = sqlite3.connect(legacy_db)
    conn.executescript(
        """
        CREATE TABLE profiles (
            id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            subtitle TEXT NOT NULL,
            persona_note TEXT NOT NULL,
            default_occasion TEXT NOT NULL,
            accent_hint TEXT NOT NULL,
            sort_order INTEGER NOT NULL DEFAULT 0
        );
        CREATE TABLE wardrobe_items (
            id TEXT PRIMARY KEY,
            profile_id TEXT NOT NULL,
            name TEXT NOT NULL,
            category TEXT NOT NULL,
            style_tags_json TEXT NOT NULL,
            photo_rel_path TEXT NOT NULL,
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
        CREATE TABLE feedback_events (
            event_id TEXT PRIMARY KEY,
            profile_id TEXT NOT NULL,
            target_type TEXT NOT NULL,
            target_id TEXT NOT NULL,
            action TEXT NOT NULL,
            occurred_at TEXT NOT NULL,
            source TEXT NOT NULL DEFAULT 'explicit_user'
        );
        """
    )
    conn.execute(
        "INSERT INTO profiles VALUES "
        "('nadia_capsule','Nadia','Minimalist','Note','smart_casual','Hint',1)"
    )
    conn.execute(
        """
        INSERT INTO wardrobe_items VALUES (
            'nadia_tee','nadia_capsule','White Tee','top',
            '["casual"]','nadia_capsule/nadia_tee.jpg',
            'White','#ffffff','[]','wardiq.color.v1','seeded_curated',NULL,NULL,300,300,
            '2026-11-20T10:00:00+00:00','2026-11-20T10:00:00+00:00'
        )
        """
    )
    conn.execute(
        """
        INSERT INTO feedback_events VALUES (
            'fb_1','nadia_capsule','outfit','cand_123','like','2026-11-20T11:00:00+00:00','explicit_user'
        )
        """
    )
    conn.commit()
    conn.close()

    applied = run_migrations(legacy_db)
    assert len(applied) == LATEST_SCHEMA_VERSION
    assert get_schema_version(legacy_db) == LATEST_SCHEMA_VERSION
    assert run_migrations(legacy_db) == []

    db = StudioDatabase(db_path=legacy_db, auto_migrate=False)
    archived = db.get_user_by_id("legacy_v1_nadia_capsule")
    assert archived is not None
    assert archived["account_kind"] == "legacy_archive"
    assert archived["status"] == "disabled"
    assert len(db.list_items("legacy_v1_nadia_capsule")) == 1
    assert len(db.list_feedback_events("legacy_v1_nadia_capsule")) == 1


def test_wardiq_ml_pipeline_context_null_rerank_and_wus(app_factory) -> None:
    """Verify real WARDIQ ContextScorer null preservation, M4 rerank, pair_features, and WUS
    integration.
    """
    build, _db_path, _storage_dir = app_factory
    app = build()

    with TestClient(app) as client:
        reg = _register_user(
            client, "Pipeline Verifier", "pipeline@example.com", "pipeline verifier passphrase"
        )
        csrf = reg["csrf_token"]

        # Upload 3 garments WITH NO style_tags -> ContextScorer MUST return explicit null (no
        # fabricated score)
        uploads = [
            ("nadia_top_white_tee.jpg", "Plain Tee", "top"),
            ("nadia_bottom_black_trousers.jpg", "Plain Trousers", "bottom"),
            ("nadia_shoe_white_sneakers.jpg", "Plain Sneakers", "footwear"),
        ]
        created_ids: list[str] = []
        for fname, label, cat in uploads:
            res = client.post(
                "/api/wardrobe/items",
                files={"file": (fname, _seed_photo_bytes(fname), "image/jpeg")},
                data={"name": label, "category": cat, "style_tags": ""},
                headers=_csrf_headers(csrf),
            )
            assert res.status_code == 201, res.text
            created_ids.append(res.json()["id"])

        rec_no_tags = client.get("/api/recommendations?occasion=smart_casual").json()
        assert rec_no_tags["returned_count"] == 1
        outfit = rec_no_tags["outfits"][0]
        # Missing context evidence AND missing preference evidence MUST stay null (None)
        assert outfit["scores"]["context"] is None
        assert outfit["scores"]["context_status"] == "unavailable"
        assert outfit["scores"]["preference"] is None
        assert outfit["scores"]["weights_used"] == {"compatibility": 1.0}
        assert "wardiq.personalization.rerank" in outfit["scores"]["final_source"]
        assert "wardiq.personalization.context" in outfit["scores"]["context_source"]
        # Uploaded items have verified 512-d CLIP embeddings -> must NOT use legacy demo fallback
        assert "demo fallback" not in outfit["scores"]["compatibility_source"].lower()
        # Gap analysis + WUS evidence must be populated
        gap = rec_no_tags["gap"]
        assert gap["has_gap"] is True
        assert gap["wus_score"] is not None
        assert gap["wus_config_ref"] and gap["wus_config_ref"].startswith("configs/m4/wus.json@")
        assert gap["wus_status"] in {"partial", "complete"}

        # Add explicit style_tags to one item -> ContextScorer now returns a real [0, 1] score
        patch_res = client.patch(
            f"/api/wardrobe/items/{created_ids[0]}",
            json={"style_tags": ["smart_casual", "tailored"]},
            headers=_csrf_headers(csrf),
        )
        assert patch_res.status_code == 200
        rec_with_tags = client.get("/api/recommendations?occasion=smart_casual").json()
        scored_outfit = rec_with_tags["outfits"][0]
        assert scored_outfit["scores"]["context"] is not None
        assert 0.0 <= scored_outfit["scores"]["context"] <= 1.0
        assert "context" in scored_outfit["scores"]["weights_used"]

        # Verify Project Status reflects live connected modules
        status_res = client.get("/api/status")
        assert status_res.status_code == 200
        status_json = status_res.json()
        assert status_json["schema_version"] == LATEST_SCHEMA_VERSION
        cap_ids = {c["id"]: c["status"] for c in status_json["capabilities"]}
        assert cap_ids["m4_context"] == "connected_wardiq"
        assert cap_ids["m4_rerank"] == "connected_wardiq"
        assert cap_ids["m4_gap_wus"] == "connected_wardiq"


def test_prepared_wardrobe_fixture_replay() -> None:
    """Run the reproducible prepared-wardrobe fixture replay end-to-end."""
    from app.replay_fixture import run_fixture_replay

    report = run_fixture_replay()
    assert report["uploaded_item_count"] == 7
    assert report["total_valid_candidates"] >= 8
    assert report["before_feedback_top3"][0]["preference"] is None
    # Disliked #1 moves down and Liked #last moves up
    assert report["rank_movements"]["disliked_outfit"]["rank_after"] > 1
    assert report["rank_movements"]["liked_outfit"]["delta"] > 0
    assert report["wardrobe_gap_with_wus"]["has_gap"] is True
    gap = report["wardrobe_gap_with_wus"]
    assert gap["recommended_category"] == "outerwear"
    assert gap["baseline_combinations"] == 16
    assert gap["unlocked_combinations"] == 8
    assert gap["projected_combinations"] == 24
    records = gap["product_matching_records"]
    assert records and all(r["is_synthetic_candidate"] is True for r in records)
    assert report["wardrobe_gap_with_wus"]["wus_score"] is not None
    assert report["wardrobe_gap_with_wus"]["wus_config_ref"].startswith("configs/m4/wus.json@")


def test_upload_validation_rejects_oversized_unsupported_tiny_and_corrupt(app_factory) -> None:
    """Regression: oversized (>8MB), unsupported formats (BMP/GIF), tiny dimensions,
    and corrupt bytes fail on preview and save.
    """
    from app.config import MAX_UPLOAD_BYTES

    build, _db_path, _storage_dir = app_factory
    app = build()

    with TestClient(app) as client:
        reg = _register_user(
            client, "Validator", "validator@example.com", "upload validation passphrase"
        )
        csrf = reg["csrf_token"]

        # 1. Oversized file (> 8 MB) rejected without full buffering
        oversized = b"\xff\xd8\xff" + (b"\x00" * (MAX_UPLOAD_BYTES + 1024))
        for endpoint, extra in [
            ("/api/uploads/inspect", {}),
            ("/api/wardrobe/items", {"name": "Too Big", "category": "top"}),
        ]:
            res = client.post(
                endpoint,
                files={"file": ("huge.jpg", oversized, "image/jpeg")},
                data=extra,
                headers=_csrf_headers(csrf),
            )
            assert res.status_code == 400
            assert "too large" in res.json()["detail"].lower()

        # 2. Unsupported format (BMP)
        bmp_buf = io.BytesIO()
        Image.new("RGB", (200, 200), (40, 80, 120)).save(bmp_buf, format="BMP")
        bmp_bytes = bmp_buf.getvalue()
        for endpoint, extra in [
            ("/api/uploads/inspect", {}),
            ("/api/wardrobe/items", {"name": "Bmp Item", "category": "top"}),
        ]:
            res = client.post(
                endpoint,
                files={"file": ("item.bmp", bmp_bytes, "image/bmp")},
                data=extra,
                headers=_csrf_headers(csrf),
            )
            assert res.status_code == 400
            assert "unsupported image format" in res.json()["detail"].lower()

        # 3. Tiny image (< 64x64)
        tiny_buf = io.BytesIO()
        Image.new("RGB", (32, 32), (100, 100, 100)).save(tiny_buf, format="PNG")
        res_tiny = client.post(
            "/api/uploads/inspect",
            files={"file": ("tiny.png", tiny_buf.getvalue(), "image/png")},
            headers=_csrf_headers(csrf),
        )
        assert res_tiny.status_code == 400
        assert "too small" in res_tiny.json()["detail"].lower()

        # 4. Corrupt bytes on direct save
        res_corrupt = client.post(
            "/api/wardrobe/items",
            files={"file": ("corrupt.jpg", b"\xff\xd8\xff\xe0corruptpayload" * 30, "image/jpeg")},
            data={"name": "Corrupt", "category": "top"},
            headers=_csrf_headers(csrf),
        )
        assert res_corrupt.status_code == 400
        assert "decode" in res_corrupt.json()["detail"].lower()


def test_whitespace_names_and_audited_admin_deletion_guard(app_factory) -> None:
    """Regression: reject whitespace-only names on PATCH/feedback and guard admin deletion when
    referenced in audit log.
    """
    build, db_path, _storage_dir = app_factory
    app = build()

    db = StudioDatabase(db_path=db_path, auto_migrate=True)
    db.create_user(
        user_id="usr_adm_a",
        name="Admin A",
        email_normalized="admina@wardiq.local",
        email_display="admina@wardiq.local",
        password_hash=hash_password("admin a passphrase 123"),
        role="admin",
        account_kind="registered",
    )
    db.create_user(
        user_id="usr_adm_b",
        name="Admin B",
        email_normalized="adminb@wardiq.local",
        email_display="adminb@wardiq.local",
        password_hash=hash_password("admin b passphrase 456"),
        role="admin",
        account_kind="registered",
    )

    with TestClient(app) as user_client, TestClient(app) as admin_a:
        reg = _register_user(
            user_client, "Member", "member-ws@example.com", "member whitespace passphrase"
        )
        csrf_u = reg["csrf_token"]

        # Blank account display name rejected
        assert (
            user_client.patch(
                "/api/account", json={"name": "   "}, headers=_csrf_headers(csrf_u)
            ).status_code
            == 400
        )

        # Blank outfit_id in feedback rejected
        assert (
            user_client.post(
                "/api/feedback",
                json={"outfit_id": "   ", "action": "like"},
                headers=_csrf_headers(csrf_u),
            ).status_code
            == 400
        )

        # Upload 3 items so we can test item PATCH & saved outfit PATCH blank names
        top = user_client.post(
            "/api/wardrobe/items",
            files={"file": ("t.jpg", _seed_photo_bytes("nadia_top_white_tee.jpg"), "image/jpeg")},
            data={"name": "Clean Tee", "category": "top"},
            headers=_csrf_headers(csrf_u),
        ).json()
        user_client.post(
            "/api/wardrobe/items",
            files={
                "file": (
                    "b.jpg",
                    _seed_photo_bytes("nadia_bottom_black_trousers.jpg"),
                    "image/jpeg",
                )
            },
            data={"name": "Clean Trousers", "category": "bottom"},
            headers=_csrf_headers(csrf_u),
        )
        user_client.post(
            "/api/wardrobe/items",
            files={
                "file": ("s.jpg", _seed_photo_bytes("nadia_shoe_white_sneakers.jpg"), "image/jpeg")
            },
            data={"name": "Clean Sneakers", "category": "footwear"},
            headers=_csrf_headers(csrf_u),
        )

        assert (
            user_client.patch(
                f"/api/wardrobe/items/{top['id']}",
                json={"name": "   "},
                headers=_csrf_headers(csrf_u),
            ).status_code
            == 400
        )

        recs = user_client.get("/api/recommendations?occasion=casual").json()
        saved = user_client.post(
            "/api/saved-outfits",
            json={
                "outfit_id": recs["outfits"][0]["outfit_id"],
                "occasion": "casual",
                "name": "Look 1",
            },
            headers=_csrf_headers(csrf_u),
        ).json()
        assert (
            user_client.patch(
                f"/api/saved-outfits/{saved['id']}",
                json={"name": "   "},
                headers=_csrf_headers(csrf_u),
            ).status_code
            == 400
        )

        # Admin A creates an audit log entry by disabling member, then tries deleting Admin A ->
        # clean 400 (not 500)
        login_a = admin_a.post(
            "/api/auth/login",
            json={"email": "admina@wardiq.local", "password": "admin a passphrase 123"},
        ).json()
        csrf_a = login_a["csrf_token"]
        assert (
            admin_a.post(
                f"/api/admin/users/{reg['user']['id']}/disable",
                json={"reason": "Audit foreign key regression test"},
                headers=_csrf_headers(csrf_a),
            ).status_code
            == 200
        )
        del_a = admin_a.post(
            "/api/account/delete",
            json={"password": "admin a passphrase 123", "confirmation_text": "DELETE"},
            headers=_csrf_headers(csrf_a),
        )
        assert del_a.status_code == 400
        assert "audit log" in del_a.json()["detail"].lower()


def test_empty_upload_style_tags_yields_null_context_while_explicit_tag_scores(app_factory) -> None:
    """Uploading without explicit context tags must leave context_score=None downstream.

    Explicitly tagging a garment must activate WARDIQ M4 ContextScorer, and curated demo
    seed profiles must preserve their intentional seed tags.
    """
    build, _db_path, _storage_dir = app_factory
    app = build()
    with TestClient(app) as client, TestClient(app) as demo_client:
        reg = client.post(
            "/api/auth/register",
            json={
                "name": "No Tag User",
                "email": "notags@example.com",
                "password": "no tags passphrase 2026",
            },
        ).json()
        csrf = reg["csrf_token"]

        top = client.post(
            "/api/wardrobe/items",
            files={"file": ("top.jpg", _seed_photo_bytes("nadia_top_white_tee.jpg"), "image/jpeg")},
            data={"name": "Plain White Tee", "category": "top", "style_tags": "[]"},
            headers=_csrf_headers(csrf),
        )
        assert top.status_code == 201
        assert top.json()["style_tags"] == []

        bottom = client.post(
            "/api/wardrobe/items",
            files={
                "file": (
                    "bottom.jpg",
                    _seed_photo_bytes("nadia_bottom_black_trousers.jpg"),
                    "image/jpeg",
                )
            },
            data={"name": "Plain Black Trousers", "category": "bottom", "style_tags": ""},
            headers=_csrf_headers(csrf),
        )
        assert bottom.status_code == 201
        assert bottom.json()["style_tags"] == []

        shoe = client.post(
            "/api/wardrobe/items",
            files={
                "file": (
                    "shoe.jpg",
                    _seed_photo_bytes("nadia_shoe_black_loafers.jpg"),
                    "image/jpeg",
                )
            },
            data={"name": "Plain Loafers", "category": "footwear"},
            headers=_csrf_headers(csrf),
        )
        assert shoe.status_code == 201
        assert shoe.json()["style_tags"] == []

        # Default occasion / user preferences must NOT become silent garment context evidence
        recs_untagged = client.get("/api/recommendations?occasion=smart_casual")
        assert recs_untagged.status_code == 200
        outfits_untagged = recs_untagged.json()["outfits"]
        assert len(outfits_untagged) == 1
        assert outfits_untagged[0]["scores"]["context"] is None
        assert outfits_untagged[0]["scores"]["context_status"] == "unavailable"
        assert "context" not in outfits_untagged[0]["scores"]["weights_used"]

        # Explicitly selecting a style tag activates ContextScorer for that occasion
        patched = client.patch(
            f"/api/wardrobe/items/{top.json()['id']}",
            json={"style_tags": ["smart_casual"]},
            headers=_csrf_headers(csrf),
        )
        assert patched.status_code == 200
        assert patched.json()["style_tags"] == ["smart_casual"]

        recs_tagged = client.get("/api/recommendations?occasion=smart_casual")
        assert recs_tagged.status_code == 200
        outfits_tagged = recs_tagged.json()["outfits"]
        assert len(outfits_tagged) == 1
        assert isinstance(outfits_tagged[0]["scores"]["context"], float)
        assert 0.0 <= outfits_tagged[0]["scores"]["context"] <= 1.0
        assert outfits_tagged[0]["scores"]["context_status"] == "available"
        assert "context" in outfits_tagged[0]["scores"]["weights_used"]

        # Curated demo seed items preserve their intentional seed tags
        demo_start = demo_client.post("/api/demo/start", json={"template_id": "nadia_capsule"})
        assert demo_start.status_code == 201
        demo_items = demo_client.get("/api/wardrobe/items").json()
        assert len(demo_items) >= 12
        assert all(len(item["style_tags"]) > 0 for item in demo_items)


def test_expanded_personas_more_variety_preserves_ml_scores_and_deliberate_gaps(
    app_factory,
) -> None:
    """Verify expanded 12-13 item personas, deliberate gaps, and Studio-only More variety mode."""
    build, _db_path, _storage_dir = app_factory
    app = build()
    expected_gaps = {
        "nadia_capsule": ("outerwear", 12),
        "tariq_utility": ("bag", 12),
        "layla_editorial": ("bottom", 13),
    }

    for tpl_id, (expected_gap_cat, expected_count) in expected_gaps.items():
        with TestClient(app) as client:
            started = client.post("/api/demo/start", json={"template_id": tpl_id})
            assert started.status_code == 201
            def_occ = started.json()["user"]["default_occasion"]
            items = client.get("/api/wardrobe/items").json()
            assert len(items) == expected_count

            # Invalid view_mode rejected cleanly
            bad_mode = client.get(f"/api/recommendations?occasion={def_occ}&view_mode=invented")
            assert bad_mode.status_code == 400

            model_recs = client.get(
                f"/api/recommendations?occasion={def_occ}&limit=12&view_mode=model_rank"
            ).json()
            variety_recs = client.get(
                f"/api/recommendations?occasion={def_occ}&limit=12&view_mode=more_variety"
            ).json()

            assert model_recs["gap"]["recommended_category"] == expected_gap_cat
            assert model_recs["total_valid_candidates"] >= 40
            assert model_recs["display_mode"] == "model_rank"
            assert variety_recs["display_mode"] == "more_variety"

            # Every outfit shown in More variety must be an existing valid candidate with untouched
            # ML rank & score
            full_pool = client.get(
                f"/api/recommendations?occasion={def_occ}&limit=30&view_mode=model_rank"
            ).json()
            by_id = {o["outfit_id"]: o for o in full_pool["outfits"]}
            seen_ids: set[str] = set()
            for idx, outfit in enumerate(variety_recs["outfits"], start=1):
                assert outfit["display_rank"] == idx
                assert outfit["model_rank"] == outfit["rank"]
                assert outfit["outfit_id"] not in seen_ids
                seen_ids.add(outfit["outfit_id"])
                if outfit["outfit_id"] in by_id:
                    orig = by_id[outfit["outfit_id"]]
                    assert outfit["rank"] == orig["rank"]
                    assert outfit["scores"]["final"] == orig["scores"]["final"]
                    assert outfit["scores"]["compatibility"] == orig["scores"]["compatibility"]

            # More variety must reduce or maintain Jaccard overlap and improve/maintain garment
            # coverage
            assert (
                variety_recs["variety_metrics"]["avg_jaccard_overlap"]
                <= model_recs["variety_metrics"]["avg_jaccard_overlap"]
            )


def test_sample_gallery_endpoints_and_sole_owner_admin_server_side_role(app_factory) -> None:
    """Verify curated sample-gallery endpoints pass real CLIP screening
    and registration never grants admin by email.
    """
    build, db_path, _storage_dir = app_factory
    app = build()
    with TestClient(app) as anon, TestClient(app) as owner:
        assert anon.get("/api/uploads/samples").status_code == 401
        assert anon.get("/api/uploads/samples/sample_wide_trousers/image").status_code == 401

        # Registering with the intended owner's email MUST create an ordinary user (never
        # auto-admin!)
        reg = owner.post(
            "/api/auth/register",
            json={
                "name": "Eyad Temp Test",
                "email": "amireyad93@gmail.com",
                "password": "temp owner test passphrase 2026",
            },
        )
        assert reg.status_code == 201
        assert reg.json()["user"]["role"] == "user"
        assert owner.get("/api/admin/users").status_code == 403
        csrf = reg.json()["csrf_token"]

        # Sample gallery returns curated items and streams real JPEG bytes through normal inspect +
        # save
        samples_res = owner.get("/api/uploads/samples")
        assert samples_res.status_code == 200
        samples = samples_res.json()
        assert len(samples) == 6
        assert all(s["is_sample"] is True for s in samples)
        assert owner.get("/api/uploads/samples/nonexistent_sample/image").status_code == 404

        img_res = owner.get("/api/uploads/samples/sample_wide_trousers/image")
        assert img_res.status_code == 200
        assert img_res.headers["content-type"] == "image/jpeg"

        insp = owner.post(
            "/api/uploads/inspect",
            files={"file": ("tailored_wide_trousers.jpg", img_res.content, "image/jpeg")},
            headers=_csrf_headers(csrf),
        )
        assert insp.status_code == 200
        assert insp.json()["garment_check_status"] == "accepted"

        # Explicit server-side admin promotion grants admin role on ordinary login
        db = StudioDatabase(db_path=db_path, auto_migrate=True)
        db.promote_user_to_admin(reg.json()["user"]["id"])
        login = owner.post(
            "/api/auth/login",
            json={"email": "amireyad93@gmail.com", "password": "temp owner test passphrase 2026"},
        )
        assert login.status_code == 200
        assert login.json()["user"]["role"] == "admin"
        assert owner.get("/api/admin/users").status_code == 200


def test_smart_features_today_wear_log_anchor_trip_and_onboarding(app_factory) -> None:
    """Verify all 4 smart feature pillars end-to-end against real WARDIQ M3/M4 modules."""
    build, _db_path, _storage_dir = app_factory
    app = build()
    with TestClient(app) as reg_client, TestClient(app) as demo_client:
        # Pillar 4: Newly registered user starts with onboarding_completed=False and saves Style
        # Quiz
        reg = _register_user(
            reg_client, "Quiz User", "quiz@example.com", "quiz user passphrase 2026"
        )
        assert reg["user"]["onboarding_completed"] is False
        reg_csrf = reg["csrf_token"]

        ob = reg_client.post(
            "/api/account/onboarding",
            json={
                "default_occasion": "work_formal",
                "preferred_occasions": ["work_formal", "smart_casual"],
                "style_preferences": ["tailored", "minimalist"],
                "avoided_colors": ["Yellow"],
                "skipped": False,
            },
            headers=_csrf_headers(reg_csrf),
        )
        assert ob.status_code == 200, ob.text
        ob_user = ob.json()
        assert ob_user["onboarding_completed"] is True
        assert ob_user["default_occasion"] == "work_formal"
        assert ob_user["avoided_colors"] == ["Yellow"]

        # Start Layla demo (13 garments with seeded season tags)
        demo_start = demo_client.post("/api/demo/start", json={"template_id": "layla_editorial"})
        assert demo_start.status_code == 201
        demo_csrf = demo_start.json()["csrf_token"]

        # Pillar 2a: Inspect returns heuristic name & style/season tag suggestions
        insp = demo_client.post(
            "/api/uploads/inspect",
            files={
                "file": (
                    "tailored_black_blazer.jpg",
                    _seed_photo_bytes("layla_outer_black_blazer.jpg"),
                    "image/jpeg",
                )
            },
            headers=_csrf_headers(demo_csrf),
        )
        assert insp.status_code == 200
        insp_data = insp.json()
        assert insp_data["suggested_name"]
        assert "tailored" in insp_data["suggested_style_tags"]
        assert "cool" in insp_data["suggested_season_tags"]

        # Pillar 1: Generate Today's Outfit + Wear Log + No-Repeat Memory + Shuffle
        today1 = demo_client.post(
            "/api/recommendations/today",
            json={"occasion": "evening", "weather": "cool"},
            headers=_csrf_headers(demo_csrf),
        )
        assert today1.status_code == 200, today1.text
        t1 = today1.json()
        assert t1["outfit"] is not None
        assert t1["weather"] == "cool"
        assert t1["weather_note"] is not None
        first_outfit_id = t1["outfit"]["outfit_id"]

        wear_res = demo_client.post(
            "/api/wear-logs",
            json={"outfit_id": first_outfit_id, "occasion": "evening", "weather_condition": "cool"},
            headers=_csrf_headers(demo_csrf),
        )
        assert wear_res.status_code == 201, wear_res.text
        wear_id = wear_res.json()["id"]

        summary_res = demo_client.get("/api/wear-logs")
        assert summary_res.status_code == 200
        summary = summary_res.json()
        assert summary["total_logs"] == 1
        assert summary["worn_today_outfit_id"] == first_outfit_id
        assert len(summary["most_worn"]) >= 2

        # Next generation skips the outfit worn today
        today2 = demo_client.post(
            "/api/recommendations/today",
            json={"occasion": "evening", "weather": "cool", "avoid_recent_days": 3},
            headers=_csrf_headers(demo_csrf),
        )
        assert today2.status_code == 200
        t2 = today2.json()
        assert t2["outfit"] is not None
        assert t2["outfit"]["outfit_id"] != first_outfit_id
        assert t2["avoided_recent_count"] >= 1

        # Deleting wear log works
        del_wear = demo_client.delete(f"/api/wear-logs/{wear_id}", headers=_csrf_headers(demo_csrf))
        assert del_wear.status_code == 200

        # Pillar 2b: Style This Piece (anchor_item_id filter + cross-user isolation)
        demo_items = demo_client.get("/api/wardrobe/items").json()
        dress_item = next(i for i in demo_items if i["category"] == "one_piece")
        anchor_res = demo_client.get(
            f"/api/recommendations?occasion=evening&anchor_item_id={dress_item['id']}"
        )
        assert anchor_res.status_code == 200
        anchor_data = anchor_res.json()
        assert anchor_data["anchor_item_id"] == dress_item["id"]
        assert len(anchor_data["outfits"]) >= 1
        assert all(
            any(p["id"] == dress_item["id"] for p in o["pieces"]) for o in anchor_data["outfits"]
        )
        # Smarter gap color advice present
        assert len(anchor_data["gap"]["recommended_colors"]) >= 1
        assert anchor_data["gap"]["pairing_insight"]

        # Another user cannot anchor on Layla's item
        assert (
            reg_client.get(f"/api/recommendations?anchor_item_id={dress_item['id']}").status_code
            == 404
        )

        # Pillar 3: Trip / Packing Capsule Planner (Layla has 3 dresses & 0 bottoms, so 4 days
        # without laundry honestly returns 3/4 incomplete; enabling mid-trip laundry covers 4/4)
        trip_no_laundry = demo_client.post(
            "/api/planner/trip",
            json={"days": 4, "occasions": ["evening", "smart_casual"], "weather": "cool"},
            headers=_csrf_headers(demo_csrf),
        )
        assert trip_no_laundry.status_code == 200, trip_no_laundry.text
        t_nl = trip_no_laundry.json()
        assert t_nl["status"] == "incomplete"
        assert t_nl["total_outfits_planned"] == 3
        assert t_nl["uncovered_days"] == [4]

        trip_res = demo_client.post(
            "/api/planner/trip",
            json={
                "days": 4,
                "occasions": ["evening", "smart_casual"],
                "weather": "cool",
                "laundry_available": True,
                "laundry_after_day": 2,
            },
            headers=_csrf_headers(demo_csrf),
        )
        assert trip_res.status_code == 200, trip_res.text
        trip = trip_res.json()
        assert trip["status"] == "complete"
        assert trip["total_outfits_planned"] == 4
        assert trip["total_packing_items"] >= 2
        assert trip["reuse_ratio"] >= 1.0
        assert len(trip["daily_plan"]) == 4


def test_wear_dates_and_lifetime_statistics_are_not_truncated(app_factory) -> None:
    build, db_path, _storage_dir = app_factory
    app = build()
    with TestClient(app) as client:
        session = client.post("/api/demo/start", json={"template_id": "nadia_capsule"}).json()
        user_id = session["user"]["id"]
        headers = _csrf_headers(session["csrf_token"])
        items = client.get("/api/wardrobe/items").json()
        rec = client.get("/api/recommendations").json()["outfits"][0]
        invalid = client.post(
            "/api/wear-logs",
            json={
                "outfit_id": rec["outfit_id"],
                "occasion": "smart_casual",
                "worn_date": "2026-02-30garbage",
            },
            headers=headers,
        )
        assert invalid.status_code == 422
        db = StudioDatabase(db_path=db_path, auto_migrate=True)
        pieces = rec["pieces"]
        recent_ids = {p["id"] for p in pieces}
        old_item = next(item for item in items if item["id"] not in recent_ids)
        db.create_wear_log(
            user_id=user_id,
            outfit_id="old_test_outfit",
            worn_date="2020-01-01",
            occasion="smart_casual",
            weather_condition=None,
            pieces=[old_item],
        )
        for _ in range(51):
            db.create_wear_log(
                user_id=user_id,
                outfit_id=rec["outfit_id"],
                worn_date="2025-01-01",
                occasion="smart_casual",
                weather_condition=None,
                pieces=pieces,
            )
        result = client.get("/api/wear-logs").json()
        assert len(result["logs"]) == 50
        assert result["total_logs"] == 52
        assert result["most_worn"][0]["wear_count"] == 51
        assert result["never_worn_count"] == len(items) - len(recent_ids) - 1


def test_schema_three_upgrade_preserves_existing_login_and_preferences(app_factory) -> None:
    build, db_path, _storage_dir = app_factory
    app = build()
    with TestClient(app) as client:
        original = _register_user(
            client, "Existing Account", "upgrade@example.com", "upgrade passphrase 2026"
        )
        user_id = original["user"]["id"]
        client.patch(
            "/api/account",
            json={"style_preferences": ["minimalist"]},
            headers=_csrf_headers(original["csrf_token"]),
        )
    db = StudioDatabase(db_path=db_path, auto_migrate=True)
    before = db.get_user_by_id(user_id)
    with sqlite3.connect(db_path) as conn:
        conn.execute("DROP TABLE wear_logs")
        conn.execute("ALTER TABLE users DROP COLUMN onboarding_completed")
        conn.execute("ALTER TABLE users DROP COLUMN avoided_colors_json")
        conn.execute("ALTER TABLE user_wardrobe_items DROP COLUMN season_tags_json")
        conn.execute("DELETE FROM schema_migrations WHERE version >= 4")
    assert get_schema_version(db_path) == 3
    upgraded = build()
    assert get_schema_version(db_path) == LATEST_SCHEMA_VERSION
    after = StudioDatabase(db_path=db_path).get_user_by_id(user_id)
    assert after["password_hash"] == before["password_hash"]
    assert after["style_preferences"] == ["minimalist"]
    assert after["onboarding_completed"] is True
    with TestClient(upgraded) as client:
        res = client.post(
            "/api/auth/login",
            json={"email": "upgrade@example.com", "password": "upgrade passphrase 2026"},
        )
        assert res.status_code == 200
        assert res.json()["user"]["id"] == user_id
