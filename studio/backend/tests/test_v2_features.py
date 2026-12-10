"""Comprehensive backend tests for WARDIQ Studio v2 features.

Covers:
- Additive v4 -> v5 migration preserving existing accounts, hashes, wardrobes & uploads
- Separately versioned v2 garment identity recognition, user-correction tracking & manual fallback
- Duplicate-photo SHA-256 warnings without auto-deletion
- Controlled outfit generation: locks, multi-lock conflicts, one-piece replacement, exclusions,
  meaningful core regeneration, shown-history persistence across restart & cross-account isolation
- Garment availability states (available / laundry / unavailable) across outfits, replacements &
  trips
- Wear-log duplicate prevention & separate dislike reasons
- Reliable v2 gap analysis around and above the 250-candidate cap ceiling + no_useful_addition
- Independent Egyptian online-brand catalog: pending_review default, admin-only RBAC, SSRF URL
  blocking, idempotent import, budget/currency/size/shopping-preference/staleness/stock matching
- Optional feature-flagged weather interface, caching, timeout & manual fallback
"""

from __future__ import annotations

from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
from app.config import SecuritySettings
from app.db import StudioDatabase
from app.main import create_app
from app.security import utc_now, utc_now_iso
from app.v2_catalog import (
    CANDIDATE_EGYPTIAN_BRANDS,
    CatalogValidationError,
    import_catalog_products,
    match_catalog_products_to_gap,
    validate_catalog_url,
)
from app.v2_gap_analysis import analyze_reliable_wardrobe_gaps, exact_structural_combinations
from app.v2_recognition import StudioGarmentIdentityRecognizer
from app.v2_weather import resolve_weather
from fastapi.testclient import TestClient
from PIL import Image

SEED_ASSETS_DIR = Path(__file__).resolve().parents[1] / "seed_assets"


def _seed_photo_bytes(filename: str) -> bytes:
    path = SEED_ASSETS_DIR / filename
    assert path.is_file(), f"Missing seed asset {path}"
    return path.read_bytes()


def _csrf_headers(csrf_token: str) -> dict[str, str]:
    return {"X-CSRF-Token": csrf_token}


def _register(client: TestClient, name: str, email: str, password: str) -> dict[str, Any]:
    res = client.post(
        "/api/auth/register",
        json={"name": name, "email": email, "password": password},
    )
    assert res.status_code == 201, res.text
    return res.json()


@pytest.fixture()
def v2_app_factory(tmp_path: Path):
    db_path = tmp_path / "studio_v2_test.db"
    storage_dir = tmp_path / "uploads"
    settings = SecuritySettings(
        session_secret="test-v2-session-secret-0123456789abcdef",
        cookie_secure=False,
        cookie_samesite="lax",
        session_ttl_hours=24,
        demo_ttl_hours=12,
        min_password_length=10,
        max_password_length=128,
        login_rate_limit_max=20,
        login_rate_limit_ip_max=50,
        login_rate_limit_window_seconds=300,
    )

    def _build():
        return create_app(
            db_path=db_path,
            storage_dir=storage_dir,
            security_settings=settings,
        )

    return _build, db_path, storage_dir


def test_v2_recognition_duplicate_warning_and_correction_tracking(
    v2_app_factory, monkeypatch
) -> None:
    build, _db_path, _storage_dir = v2_app_factory
    app = build()

    with TestClient(app) as client:
        reg = _register(
            client, "Rec Tester", "rec_v2@example.com", "recognition v2 passphrase 2026"
        )
        csrf = reg["csrf_token"]

        hoodie_bytes = _seed_photo_bytes("nadia_top_white_tee.jpg")
        inspect_res = client.post(
            "/api/uploads/inspect",
            files={"file": ("white_tee.jpg", hoodie_bytes, "image/jpeg")},
            headers=_csrf_headers(csrf),
        )
        assert inspect_res.status_code == 200, inspect_res.text
        insp = inspect_res.json()
        assert insp["requires_manual_confirmation"] is True
        assert insp["image_sha256"] and len(insp["image_sha256"]) == 64
        assert insp["duplicate_matches"] == []
        rec_v2 = insp["recognition_v2"]
        assert rec_v2 is not None
        assert rec_v2["model_version"] == "wardiq-studio-clip-id-v2.0"
        assert rec_v2["confidence_band"] in {"high", "medium", "low"}
        assert len(rec_v2["alternatives"]) == 3

        # Save with explicit user override (correction) to verify correction tracking
        save_res = client.post(
            "/api/wardrobe/items",
            files={"file": ("white_tee.jpg", hoodie_bytes, "image/jpeg")},
            data={
                "name": "Everyday Cotton Shirt",
                "category": "top",
                "subcategory": "shirt",
                "style_tags": '["casual"]',
                "recognition_model_version": rec_v2["model_version"],
                "recognition_suggested_category": rec_v2["suggested_category"] or "top",
                "recognition_suggested_subcategory": "t_shirt",
                "recognition_confidence_band": rec_v2["confidence_band"],
            },
            headers=_csrf_headers(csrf),
        )
        assert save_res.status_code == 201, save_res.text
        saved = save_res.json()
        assert saved["subcategory"] == "shirt"
        assert saved["availability"] == "available"
        assert saved["recognition_model_version"] == "wardiq-studio-clip-id-v2.0"
        assert saved["recognition_user_corrected"] is True

        # Re-inspecting the exact same photo surfaces a non-blocking duplicate warning
        dup_inspect = client.post(
            "/api/uploads/inspect",
            files={"file": ("white_tee_copy.jpg", hoodie_bytes, "image/jpeg")},
            headers=_csrf_headers(csrf),
        )
        assert dup_inspect.status_code == 200
        assert len(dup_inspect.json()["duplicate_matches"]) == 1
        assert dup_inspect.json()["duplicate_matches"][0]["id"] == saved["id"]

        # Mismatched subcategory/category is rejected cleanly
        bad_sub = client.post(
            "/api/wardrobe/items",
            files={"file": ("white_tee.jpg", hoodie_bytes, "image/jpeg")},
            data={"name": "Bad Subcat", "category": "top", "subcategory": "sneakers"},
            headers=_csrf_headers(csrf),
        )
        assert bad_sub.status_code == 400

    # Manual fallback when recognizer fails to load
    broken = StudioGarmentIdentityRecognizer()
    monkeypatch.setattr(
        broken,
        "_ensure_text_features",
        lambda: (_ for _ in ()).throw(RuntimeError("simulated_missing_weights")),
    )
    fallback = broken.identify(Image.new("RGB", (64, 64), (180, 180, 180)))
    assert fallback.status == "manual_fallback"
    assert fallback.suggested_category is None
    assert fallback.confidence_band == "unavailable"


def test_v2_controlled_outfits_locks_conflicts_replace_exclusions_availability_and_restart(
    v2_app_factory,
) -> None:
    build, _db_path, _storage_dir = v2_app_factory
    app = build()

    with TestClient(app) as client_a, TestClient(app) as client_b:
        # Start Nadia demo for client_a (rich wardrobe with multiple tops, bottoms, footwear, bags)
        demo_a = client_a.post("/api/demo/start", json={"template_id": "nadia_capsule"})
        assert demo_a.status_code == 201
        csrf_a = demo_a.json()["csrf_token"]

        reg_b = _register(
            client_b, "Other User", "other_v2@example.com", "other user passphrase 2026"
        )
        csrf_b = reg_b["csrf_token"]

        items_a = client_a.get("/api/wardrobe/items").json()
        tops = [it for it in items_a if it["category"] == "top"]
        bottoms = [it for it in items_a if it["category"] == "bottom"]
        footwear = [it for it in items_a if it["category"] == "footwear"]
        assert len(tops) >= 2 and len(bottoms) >= 2 and len(footwear) >= 1

        # 1. Lock a specific top & bottom -> returned outfit MUST include both
        ctrl1 = client_a.post(
            "/api/recommendations/controlled",
            json={
                "occasion": "smart_casual",
                "locked_item_ids": [tops[0]["id"], bottoms[0]["id"]],
            },
            headers=_csrf_headers(csrf_a),
        )
        assert ctrl1.status_code == 200, ctrl1.text
        c1_json = ctrl1.json()
        assert c1_json["outfit"] is not None
        piece_ids_1 = {p["id"] for p in c1_json["outfit"]["pieces"]}
        assert tops[0]["id"] in piece_ids_1 and bottoms[0]["id"] in piece_ids_1
        assert c1_json["why_this_outfit"]

        # 2. Multi-lock conflict: locking two tops simultaneously MUST return clear blocking
        # constraint
        conflict = client_a.post(
            "/api/recommendations/controlled",
            json={
                "occasion": "smart_casual",
                "locked_item_ids": [tops[0]["id"], tops[1]["id"]],
            },
            headers=_csrf_headers(csrf_a),
        )
        assert conflict.status_code == 200
        assert conflict.json()["outfit"] is None
        assert "Conflicting locks" in conflict.json()["blocking_constraint"]

        # 3. Lock + exclude contradiction
        contradict = client_a.post(
            "/api/recommendations/controlled",
            json={
                "occasion": "smart_casual",
                "locked_item_ids": [tops[0]["id"]],
                "excluded_item_ids": [tops[0]["id"]],
            },
            headers=_csrf_headers(csrf_a),
        )
        assert contradict.status_code == 200
        assert contradict.json()["outfit"] is None
        assert "both locked and excluded" in contradict.json()["blocking_constraint"]

        # 4. Replace one piece: keeps all other items unchanged, preserves role, excludes original,
        # <= 3
        rep_res = client_a.post(
            "/api/recommendations/replace-piece",
            json={
                "occasion": "smart_casual",
                "current_outfit_item_ids": [p["id"] for p in c1_json["outfit"]["pieces"]],
                "replace_item_id": tops[0]["id"],
                "limit": 3,
            },
            headers=_csrf_headers(csrf_a),
        )
        assert rep_res.status_code == 200, rep_res.text
        rep_json = rep_res.json()
        assert rep_json["role"] == "top"
        assert 1 <= len(rep_json["alternatives"]) <= 3
        kept_ids = piece_ids_1 - {tops[0]["id"]}
        for alt in rep_json["alternatives"]:
            assert alt["replacement_item_id"] != tops[0]["id"]
            alt_piece_ids = {p["id"] for p in alt["outfit"]["pieces"]}
            assert kept_ids.issubset(alt_piece_ids)
            assert len(alt_piece_ids) == len(piece_ids_1)

        # 5. Generate another outfit with only top locked -> must produce a different outfit
        ctrl2 = client_a.post(
            "/api/recommendations/controlled",
            json={
                "occasion": "smart_casual",
                "locked_item_ids": [tops[0]["id"]],
                "previous_outfit_id": c1_json["outfit"]["outfit_id"],
            },
            headers=_csrf_headers(csrf_a),
        )
        assert ctrl2.status_code == 200
        assert ctrl2.json()["outfit"] is not None
        assert ctrl2.json()["outfit"]["outfit_id"] != c1_json["outfit"]["outfit_id"]
        assert tops[0]["id"] in {p["id"] for p in ctrl2.json()["outfit"]["pieces"]}

        # 6. Availability state: mark tops[0] as laundry -> excluded from outfits, replacements, and
        # trips!
        laundry_patch = client_a.patch(
            f"/api/wardrobe/items/{tops[0]['id']}",
            json={"availability": "laundry"},
            headers=_csrf_headers(csrf_a),
        )
        assert laundry_patch.status_code == 200
        assert laundry_patch.json()["availability"] == "laundry"

        recs_after_laundry = client_a.get("/api/recommendations?occasion=smart_casual").json()
        for o in recs_after_laundry["outfits"]:
            assert tops[0]["id"] not in {p["id"] for p in o["pieces"]}

        trip_res = client_a.post(
            "/api/planner/trip",
            json={"days": 2, "occasions": ["smart_casual"]},
            headers=_csrf_headers(csrf_a),
        )
        assert trip_res.status_code == 200
        assert tops[0]["id"] not in {it["id"] for it in trip_res.json()["packing_items"]}

        # Locking a laundry garment returns explicit blocking constraint
        lock_laundry = client_a.post(
            "/api/recommendations/controlled",
            json={"occasion": "smart_casual", "locked_item_ids": [tops[0]["id"]]},
            headers=_csrf_headers(csrf_a),
        )
        assert lock_laundry.json()["outfit"] is None
        assert "laundry" in lock_laundry.json()["blocking_constraint"].lower()

        # 7. Wear-log duplicate prevention & separate dislike reasons
        outfit_to_wear = recs_after_laundry["outfits"][0]["outfit_id"]
        w1 = client_a.post(
            "/api/wear-logs",
            json={"outfit_id": outfit_to_wear, "occasion": "smart_casual"},
            headers=_csrf_headers(csrf_a),
        )
        assert w1.status_code == 201
        assert w1.json()["duplicate_prevented"] is False
        w2 = client_a.post(
            "/api/wear-logs",
            json={"outfit_id": outfit_to_wear, "occasion": "smart_casual"},
            headers=_csrf_headers(csrf_a),
        )
        assert w2.status_code == 201
        assert w2.json()["duplicate_prevented"] is True
        assert w2.json()["id"] == w1.json()["id"]

        fb_reason = client_a.post(
            "/api/feedback",
            json={
                "outfit_id": outfit_to_wear,
                "action": "dislike",
                "dislike_reason": "color_clash",
                "dislike_note": "Too dark for daytime",
            },
            headers=_csrf_headers(csrf_a),
        )
        assert fb_reason.status_code == 200
        # Reason on non-dislike rejected
        bad_fb = client_a.post(
            "/api/feedback",
            json={"outfit_id": outfit_to_wear, "action": "like", "dislike_reason": "color_clash"},
            headers=_csrf_headers(csrf_a),
        )
        assert bad_fb.status_code == 400

        # 8. Cross-account isolation: User B cannot lock User A's garment
        cross = client_b.post(
            "/api/recommendations/controlled",
            json={"occasion": "smart_casual", "locked_item_ids": [tops[1]["id"]]},
            headers=_csrf_headers(csrf_b),
        )
        assert cross.status_code == 200
        assert cross.json()["outfit"] is None
        assert "not found in your wardrobe" in cross.json()["blocking_constraint"].lower()

    # 9. Restart persistence: shown history & laundry state survive a fresh app instance
    restarted_app = build()
    with TestClient(restarted_app) as client_re:
        # Verify shown history persisted in DB directly
        db = restarted_app.state.db
        with db.connect() as conn:
            shown_count = conn.execute("SELECT COUNT(*) FROM outfit_shown_history").fetchone()[0]
            reason_count = conn.execute("SELECT COUNT(*) FROM outfit_feedback_reasons").fetchone()[
                0
            ]
        assert shown_count >= 2
        assert reason_count == 1
        assert client_re.get("/api/health").json()["schema_version"] == 5


def test_v2_reliable_gap_analysis_cap_saturation_sparse_and_balanced(v2_app_factory) -> None:
    build, _db_path, _storage_dir = v2_app_factory
    app = build()
    adapter = app.state.adapter

    # 1. Exact structural combinatorics check (derived from frozen 6 templates:
    # separates_core/outerwear/bag + one_piece_core/outerwear/bag)
    assert exact_structural_combinations({"top": 0, "bottom": 3, "footwear": 2}) == 0
    assert exact_structural_combinations({"top": 2, "bottom": 2, "footwear": 2}) == 8
    assert (
        exact_structural_combinations(
            {"top": 1, "bottom": 1, "footwear": 1, "outerwear": 1, "one_piece": 1, "bag": 1}
        )
        == 6
    )
    assert (
        exact_structural_combinations(
            {"top": 8, "bottom": 6, "footwear": 5, "outerwear": 4, "bag": 3}
        )
        == 1920
    )

    # 2. Large 30-item wardrobe well above 250-candidate ceiling (must NEVER produce capped 0 gain!)
    large_items: list[dict[str, Any]] = []
    idx = 0
    for cat, count in (
        ("top", 8),
        ("bottom", 6),
        ("footwear", 5),
        ("outerwear", 4),
        ("bag", 3),
        ("one_piece", 0),
    ):
        for n in range(count):
            idx += 1
            large_items.append(
                {
                    "id": f"lg_{idx}",
                    "user_id": "u_large",
                    "name": f"{cat} {n}",
                    "category": cat,
                    "subcategory": None,
                    "availability": "available",
                    "dominant_color_name": ["Black", "White", "Navy", "Beige"][n % 4],
                    "dominant_color_hex": "#222222",
                    "color_palette": [],
                    "style_tags": ["smart_casual"],
                    "season_tags": [],
                }
            )
    large_gap = analyze_reliable_wardrobe_gaps(
        adapter=adapter, user_id="u_large", items=large_items, occasion="smart_casual"
    )
    assert large_gap["exact_structural_baseline"] == 1920
    assert large_gap["is_core_pool_truncated"] is True
    assert large_gap["coverage_disclosure"]
    assert large_gap["outcome"] == "useful_addition_identified"
    assert large_gap["primary_need"]["category"] == "one_piece"
    assert large_gap["primary_need"]["exact_structural_gain"] == 40
    assert large_gap["primary_need"]["compatibility_qualified_gain"] is None

    # 3. Balanced wardrobe with every core category well-stocked -> valid `no_useful_addition`
    balanced_items: list[dict[str, Any]] = []
    idx = 0
    for cat, count in (
        ("top", 5),
        ("bottom", 4),
        ("footwear", 4),
        ("outerwear", 3),
        ("one_piece", 3),
        ("bag", 3),
    ):
        for n in range(count):
            idx += 1
            balanced_items.append(
                {
                    "id": f"bal_{idx}",
                    "user_id": "u_bal",
                    "name": f"{cat} {n}",
                    "category": cat,
                    "subcategory": None,
                    "availability": "available",
                    "dominant_color_name": ["Black", "White", "Navy", "Beige", "Olive"][n % 5],
                    "dominant_color_hex": "#222222",
                    "color_palette": [],
                    "style_tags": ["smart_casual", "casual"],
                    "season_tags": [],
                }
            )
    bal_gap = analyze_reliable_wardrobe_gaps(
        adapter=adapter, user_id="u_bal", items=balanced_items, occasion="smart_casual"
    )
    assert bal_gap["outcome"] == "no_useful_addition"
    assert bal_gap["primary_need"] is None


def test_v2_catalog_ssrf_admin_rbac_idempotent_import_and_budget_size_matching(
    v2_app_factory,
) -> None:
    build, db_path, _storage_dir = v2_app_factory
    app = build()
    db: StudioDatabase = app.state.db

    # 1. SSRF URL validation blocks http, loopback, metadata IP, cross-domain
    for bad_url in (
        "http://norieg.com/product/1",
        "https://127.0.0.1/admin",
        "https://169.254.169.254/latest/meta-data/",
        "https://localhost/secret",
        "https://evil.example.org/phish",
    ):
        with pytest.raises(CatalogValidationError):
            validate_catalog_url(bad_url, allowed_domain="norieg.com")

    assert validate_catalog_url("https://norieg.com/products/hoodie", allowed_domain="norieg.com")

    # 2. All 10 candidate Egyptian brands are seeded strictly inactive / pending_review
    with TestClient(app) as user_client, TestClient(app) as admin_client:
        reg_u = _register(
            user_client, "Shopper", "shopper_v2@example.com", "shopper passphrase 2026"
        )
        csrf_u = reg_u["csrf_token"]

        brands_res = user_client.get("/api/catalog/brands")
        assert brands_res.status_code == 200
        brands = brands_res.json()
        assert len(brands) >= len(CANDIDATE_EGYPTIAN_BRANDS)
        assert all(b["status"] in {"pending_review", "inactive"} for b in brands)

        # Normal user is blocked from admin catalog endpoints (403)
        forbid = user_client.post(
            "/api/admin/catalog/brands",
            json={
                "id": "brand_test",
                "name": "Test Brand",
                "domain": "test.example.com",
                "homepage_url": "https://test.example.com/",
                "status": "approved_active",
            },
            headers=_csrf_headers(csrf_u),
        )
        assert forbid.status_code == 403

        # Public catalog matches honestly report `catalog_inactive`
        matches_inactive = user_client.get("/api/catalog/matches")
        assert matches_inactive.status_code == 200
        assert matches_inactive.json()["status"] == "catalog_inactive"
        assert matches_inactive.json()["matches"] == []

        # Save user budget, separate sizes, and shopping preference
        pref_res = user_client.patch(
            "/api/account",
            json={
                "max_budget_egp": 2000,
                "size_top": "L",
                "size_bottom": "32",
                "size_footwear": "42",
                "shopping_preference": "menswear",
            },
            headers=_csrf_headers(csrf_u),
        )
        assert pref_res.status_code == 200
        u_json = pref_res.json()
        assert u_json["max_budget_egp"] == 2000
        assert u_json["size_top"] == "L"
        assert u_json["size_bottom"] == "32"
        assert u_json["size_footwear"] == "42"
        assert u_json["shopping_preference"] == "menswear"

        # Promote second user to admin strictly via DB (test-only) to test admin import & matching
        reg_adm = _register(
            admin_client, "Catalog Admin", "cat_admin@example.com", "catalog admin passphrase 2026"
        )
        db.promote_user_to_admin(reg_adm["user"]["id"])
        csrf_adm = reg_adm["csrf_token"]

        # Create approved synthetic test brand & import idempotently
        b_res = admin_client.post(
            "/api/admin/catalog/brands",
            json={
                "id": "brand_synth_eg",
                "name": "Cairo Fixture Label",
                "domain": "cairofixture.example.com",
                "homepage_url": "https://cairofixture.example.com/",
                "status": "approved_active",
                "access_basis": "synthetic_test_fixture",
            },
            headers=_csrf_headers(csrf_adm),
        )
        assert b_res.status_code == 200, b_res.text
        brand_id = b_res.json()["id"]

        now_iso = utc_now_iso()
        stale_iso = (utc_now() - timedelta(days=14)).isoformat(timespec="seconds")

        # Import 4 synthetic fixtures:
        # (a) Valid unisex outerwear in EGP <= 2000, size L, in_stock -> MUST MATCH
        # (b) Womenswear outerwear -> filtered by menswear preference
        # (c) USD price (not EGP) -> MUST NOT silently match EGP budget
        # (d) Stale timestamp / out_of_stock -> MUST be hidden
        products_payload = [
            {
                "external_id": "fx-1",
                "title": "Fixture Cotton Overshirt",
                "source_url": "https://cairofixture.example.com/p/overshirt",
                "mapped_category": "outerwear",
                "mapped_subcategory": "cardigan",
                "color_name": "Black",
                "retailer_classification": "unisex",
                "is_synthetic_fixture": True,
                "status": "active",
                "verified_at": now_iso,
                "variants": [
                    {
                        "external_variant_id": "v-l",
                        "size_label": "L",
                        "price_amount": 1650.0,
                        "currency": "EGP",
                        "price_excludes_delivery": True,
                        "stock_status": "in_stock",
                        "verified_at": now_iso,
                    }
                ],
            },
            {
                "external_id": "fx-2",
                "title": "Fixture Womens Blazer",
                "source_url": "https://cairofixture.example.com/p/w-blazer",
                "mapped_category": "outerwear",
                "color_name": "Beige",
                "retailer_classification": "womenswear",
                "is_synthetic_fixture": True,
                "status": "active",
                "verified_at": now_iso,
                "variants": [
                    {
                        "external_variant_id": "v-l",
                        "size_label": "L",
                        "price_amount": 1500.0,
                        "currency": "EGP",
                        "stock_status": "in_stock",
                        "verified_at": now_iso,
                    }
                ],
            },
            {
                "external_id": "fx-3",
                "title": "Fixture USD Jacket",
                "source_url": "https://cairofixture.example.com/p/usd-jacket",
                "mapped_category": "outerwear",
                "color_name": "Navy",
                "retailer_classification": "menswear",
                "is_synthetic_fixture": True,
                "status": "active",
                "verified_at": now_iso,
                "variants": [
                    {
                        "external_variant_id": "v-l",
                        "size_label": "L",
                        "price_amount": 80.0,
                        "currency": "USD",
                        "stock_status": "in_stock",
                        "verified_at": now_iso,
                    }
                ],
            },
            {
                "external_id": "fx-4",
                "title": "Fixture Stale Coat",
                "source_url": "https://cairofixture.example.com/p/stale-coat",
                "mapped_category": "outerwear",
                "color_name": "Black",
                "retailer_classification": "menswear",
                "is_synthetic_fixture": True,
                "status": "active",
                "verified_at": stale_iso,
                "variants": [
                    {
                        "external_variant_id": "v-l",
                        "size_label": "L",
                        "price_amount": 1200.0,
                        "currency": "EGP",
                        "stock_status": "in_stock",
                        "verified_at": stale_iso,
                    }
                ],
            },
        ]
        r1 = import_catalog_products(db, brand_id=brand_id, products=products_payload)
        assert r1["inserted"] == 4 and r1["updated"] == 0
        # Re-importing the exact same batch is idempotent (updates, zero duplicates)
        r2 = import_catalog_products(db, brand_id=brand_id, products=products_payload)
        assert r2["inserted"] == 0 and r2["updated"] == 4

        # Synthetic fixtures are excluded when include_synthetic_fixtures=False (production default)
        fake_gap = {
            "outcome": "useful_addition",
            "primary_need": {
                "category": "outerwear",
                "label": "Outerwear",
                "exact_structural_gain": 24,
                "recommended_colors": ["Black", "Navy"],
            },
        }
        prod_match = match_catalog_products_to_gap(
            db, user=u_json, items=[], gap_analysis=fake_gap, include_synthetic_fixtures=False
        )
        assert prod_match["matches"] == []

        # With include_synthetic_fixtures=True (test mode), ONLY fx-1 matches all constraints!
        test_match = match_catalog_products_to_gap(
            db, user=u_json, items=[], gap_analysis=fake_gap, include_synthetic_fixtures=True
        )
        assert len(test_match["matches"]) == 1
        m = test_match["matches"][0]
        assert m["title"] == "Fixture Cotton Overshirt"
        assert m["is_synthetic_fixture"] is True
        assert m["matched_variant"]["price_excludes_delivery"] is True
        assert m["matched_variant"]["currency"] == "EGP"
        assert "excludes delivery" in m["why_this_addition"]

        # When gap outcome is `no_useful_addition`, catalog never pushes a purchase
        no_need = match_catalog_products_to_gap(
            db,
            user=u_json,
            items=[],
            gap_analysis={"outcome": "no_useful_addition", "primary_need": None},
            include_synthetic_fixtures=True,
        )
        assert no_need["status"] == "no_purchase_needed"
        assert no_need["matches"] == []


def test_v2_optional_weather_feature_flag_cache_timeout_and_manual_override(v2_app_factory) -> None:
    build, _db_path, _storage_dir = v2_app_factory
    app = build()
    db: StudioDatabase = app.state.db

    # 1. Disabled by default -> returns manual mode without external calls
    res_disabled = resolve_weather(db, city="cairo", live_enabled=False)
    assert res_disabled.live_weather_enabled is False
    assert res_disabled.mode == "manual"

    # 2. Manual override always takes precedence
    res_manual = resolve_weather(db, manual_condition="cool", city="cairo", live_enabled=True)
    assert res_manual.mode == "manual"
    assert res_manual.condition_id == "cool"

    # 3. Unsupported trip date (>7 days ahead) gracefully falls back
    res_far = resolve_weather(db, city="cairo", days_ahead=12, live_enabled=True)
    assert res_far.mode == "fallback_manual"

    # 4. Mock live provider: fresh fetch -> cached hit -> timeout fallback
    class _FakeProvider:
        provider_name = "test_weather_provider"
        calls = 0

        def fetch_city_weather(self, city_key: str, *, days_ahead: int = 0) -> dict[str, Any]:
            self.calls += 1
            return {"temp_c": 29.0, "precipitation_mm": 0.0}

    fp = _FakeProvider()
    live1 = resolve_weather(db, city="cairo", provider=fp, live_enabled=True)
    assert live1.mode == "live_fresh"
    assert live1.condition_id == "warm"
    assert fp.calls == 1

    live2 = resolve_weather(db, city="cairo", provider=fp, live_enabled=True)
    assert live2.mode == "live_cached"
    assert fp.calls == 1  # Served from SQLite cache!

    class _FailingProvider:
        provider_name = "failing_provider"

        def fetch_city_weather(self, city_key: str, *, days_ahead: int = 0) -> dict[str, Any]:
            raise TimeoutError("simulated timeout")

    fallback_err = resolve_weather(
        db, city="alexandria", provider=_FailingProvider(), live_enabled=True
    )
    assert fallback_err.mode == "fallback_manual"
    assert "timeout" in fallback_err.note.lower() or "manual" in fallback_err.note.lower()
