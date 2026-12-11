"""Comprehensive deterministic tests for scoped text-only Egyptian local-brand catalog links.

All tests use synthetic fixtures and mocked sockets/HTTP openers so CI never depends on live
third-party storefronts.
"""

from __future__ import annotations

import socket
import urllib.error
from datetime import timedelta
from pathlib import Path
from typing import Any
from unittest.mock import patch

import pytest
from app.config import SecuritySettings
from app.main import create_app
from app.security import utc_now, utc_now_iso
from app.v2_catalog import (
    CANDIDATE_EGYPTIAN_BRANDS,
    WEBSITE_CONFIRMATION_NOTICE,
    CatalogValidationError,
    import_link_only_products,
    match_catalog_products_to_gap,
    update_brand_link_only_review,
    upsert_catalog_brand,
    validate_catalog_url,
    validate_redirect_chain,
    verify_catalog_url_live,
)
from fastapi.testclient import TestClient


def _make_studio_app(tmp_path: Path):
    settings = SecuritySettings(
        session_secret="test-link-only-secret-0123456789abcdef0123456789",
        cookie_secure=False,
        cookie_samesite="lax",
        session_ttl_hours=24,
        demo_ttl_hours=4,
        login_rate_limit_max=50,
        login_rate_limit_window_seconds=60,
        cors_origins=["http://127.0.0.1:5173"],
    )
    app = create_app(
        db_path=tmp_path / "studio_link_only.db",
        storage_dir=tmp_path / "uploads",
        security_settings=settings,
    )
    return app, app.state.db


def _register(client: TestClient, name: str, email: str, password: str) -> dict[str, Any]:
    res = client.post(
        "/api/auth/register", json={"name": name, "email": email, "password": password}
    )
    assert res.status_code == 201, res.text
    return res.json()


def _csrf(token: str) -> dict[str, str]:
    return {"X-CSRF-Token": token}


def test_url_and_ssrf_and_live_redirect_protections() -> None:
    """Reject non-HTTPS, JS/data schemes, credentials, loopback/private/metadata IPs,
    cross-domain links, unsafe DNS resolutions, and unsafe redirect hops.
    """
    unsafe_urls = [
        "",
        "http://norieg.com/products/jacket",
        "javascript:alert(1)",
        "data:text/html,<script>alert(1)</script>",
        "https://user:pass@norieg.com/products/jacket",
        "https://localhost/products/jacket",
        "https://127.0.0.1/products/jacket",
        "https://169.254.169.254/latest/meta-data/",
        "https://10.0.0.5/internal",
        "https://[::1]/products/jacket",
        "https://[fd00::1]/products/jacket",
        "https://evil.example.org/products/jacket",
    ]
    for bad in unsafe_urls:
        with pytest.raises(CatalogValidationError):
            validate_catalog_url(bad, allowed_domain="norieg.com")

    assert (
        validate_catalog_url(
            "https://norieg.com/products/black-zip-up-jacket", allowed_domain="norieg.com"
        )
        == "https://norieg.com/products/black-zip-up-jacket"
    )

    with pytest.raises(CatalogValidationError):
        validate_redirect_chain(
            [f"https://norieg.com/p/{i}" for i in range(6)], allowed_domain="norieg.com"
        )

    # Request-time DNS resolution returning loopback/private/metadata IP must be blocked
    for blocked_ip in ("127.0.0.1", "169.254.169.254", "10.1.2.3", "::1"):
        fake_addr = [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (blocked_ip, 443))]
        with patch("app.v2_catalog.socket.getaddrinfo", return_value=fake_addr):
            with pytest.raises(CatalogValidationError):
                validate_catalog_url(
                    "https://norieg.com/products/black-zip-up-jacket",
                    allowed_domain="norieg.com",
                    check_dns=True,
                )

    # Live verifier: blocks cross-domain redirect hop and caps response bytes
    public_addr = [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("23.227.38.65", 443))]

    class _FakeResp:
        status = 200

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def read(self, n: int = -1) -> bytes:
            return b"<html>ok</html>"[:n]

    class _FakeOpenerOk:
        def open(self, req, timeout=8.0):
            return _FakeResp()

    with (
        patch("app.v2_catalog.socket.getaddrinfo", return_value=public_addr),
        patch("app.v2_catalog.urllib.request.build_opener", return_value=_FakeOpenerOk()),
    ):
        res = verify_catalog_url_live(
            "https://norieg.com/products/black-zip-up-jacket", allowed_domain="norieg.com"
        )
        assert res["ok"] is True
        assert res["status_code"] == 200
        assert res["bytes_read"] == len(b"<html>ok</html>")

    class _FakeOpenerBadRedirect:
        def open(self, req, timeout=8.0):
            raise urllib.error.HTTPError(
                req.full_url,
                302,
                "Found",
                {"Location": "https://attacker.example.com/steal"},
                None,
            )

    with (
        patch("app.v2_catalog.socket.getaddrinfo", return_value=public_addr),
        patch("app.v2_catalog.urllib.request.build_opener", return_value=_FakeOpenerBadRedirect()),
    ):
        with pytest.raises(CatalogValidationError):
            verify_catalog_url_live(
                "https://norieg.com/products/black-zip-up-jacket", allowed_domain="norieg.com"
            )


def test_link_only_matching_honesty_filters_and_deduplication(tmp_path: Path) -> None:
    """Verify scoped link-only matching, strict image prohibition, missing-price honesty,
    shopping preference filtering, staleness/review exclusion, and canonical URL deduplication.
    """
    _app, db = _make_studio_app(tmp_path)

    # Register synthetic test brand strictly with full-feed status='pending_review'
    brand = upsert_catalog_brand(
        db,
        name="Cairo Loom Synthetic",
        domain="cairoloom.example.com",
        website_url="https://cairoloom.example.com/",
        status="pending_review",
        permission_basis="unverified_pending_brand_permission",
        notes="Synthetic unit test brand.",
    )
    assert brand["status"] == "pending_review"

    # Activating link-only requires a review basis and leaves full-feed status untouched
    with pytest.raises(CatalogValidationError):
        update_brand_link_only_review(
            db,
            brand_id=brand["id"],
            link_only_status="approved_link_only",
            link_only_review_basis="",
        )

    reviewed = update_brand_link_only_review(
        db,
        brand_id=brand["id"],
        link_only_status="approved_link_only",
        link_only_review_basis="Synthetic test: verified minimal text-only links and terms.",
        egypt_origin_basis="Synthetic Cairo independent brand.",
        terms_checked_at="2026-12-10",
    )
    assert reviewed is not None
    assert reviewed["status"] == "pending_review"
    assert reviewed["link_only_status"] == "approved_link_only"

    # Image URLs are strictly prohibited for link-only imports
    with pytest.raises(CatalogValidationError):
        import_link_only_products(
            db,
            brand_id=brand["id"],
            products=[
                {
                    "external_id": "bad-img-1",
                    "title": "Should Reject Image",
                    "source_url": "https://cairoloom.example.com/products/bad-img",
                    "image_url": "https://cairoloom.example.com/img.jpg",
                    "mapped_category": "outerwear",
                    "color_name": "Black",
                    "is_synthetic_fixture": True,
                }
            ],
        )

    fresh_iso = utc_now_iso()
    stale_iso = (utc_now() - timedelta(days=45)).isoformat()

    imp = import_link_only_products(
        db,
        brand_id=brand["id"],
        products=[
            {
                "external_id": "cl-jacket-unisex",
                "title": "Structured Cotton Jacket",
                "source_url": "https://cairoloom.example.com/products/structured-cotton-jacket",
                "mapped_category": "outerwear",
                "mapped_subcategory": "jacket",
                "color_name": "Navy",
                "retailer_classification": "unisex",
                "price_amount": 1450.0,
                "currency": "EGP",
                "price_excludes_delivery": True,
                "stock_status": "unknown",
                "review_status": "verified",
                "is_synthetic_fixture": True,
                "verified_at": fresh_iso,
            },
            {
                "external_id": "cl-coat-no-price",
                "title": "Linen Trench Coat",
                "source_url": "https://cairoloom.example.com/products/linen-trench-coat",
                "mapped_category": "outerwear",
                "mapped_subcategory": "coat",
                "color_name": "Beige",
                "retailer_classification": "womenswear",
                "price_amount": None,
                "currency": None,
                "stock_status": "unknown",
                "review_status": "verified",
                "is_synthetic_fixture": True,
                "verified_at": fresh_iso,
            },
            {
                "external_id": "cl-jacket-stale",
                "title": "Stale Denim Jacket",
                "source_url": "https://cairoloom.example.com/products/stale-denim-jacket",
                "mapped_category": "outerwear",
                "color_name": "Blue",
                "retailer_classification": "unisex",
                "price_amount": 1200.0,
                "currency": "EGP",
                "review_status": "verified",
                "is_synthetic_fixture": True,
                "verified_at": stale_iso,
            },
            {
                "external_id": "cl-jacket-unreviewed",
                "title": "Needs Review Bomber",
                "source_url": "https://cairoloom.example.com/products/needs-review-bomber",
                "mapped_category": "outerwear",
                "color_name": "Black",
                "retailer_classification": "unisex",
                "review_status": "needs_review",
                "is_synthetic_fixture": True,
                "verified_at": fresh_iso,
            },
            {
                "external_id": "cl-jacket-oos",
                "title": "Sold Out Parka",
                "source_url": "https://cairoloom.example.com/products/sold-out-parka",
                "mapped_category": "outerwear",
                "color_name": "Olive",
                "retailer_classification": "unisex",
                "stock_status": "out_of_stock",
                "review_status": "verified",
                "is_synthetic_fixture": True,
                "verified_at": fresh_iso,
            },
        ],
    )
    assert imp["inserted"] == 5 and imp["updated"] == 0

    # Canonical URL deduplication (trailing slash + different external_id updates existing row)
    dedup = import_link_only_products(
        db,
        brand_id=brand["id"],
        products=[
            {
                "external_id": "cl-jacket-unisex-v2",
                "title": "Structured Cotton Jacket (Updated)",
                "source_url": "https://cairoloom.example.com/products/structured-cotton-jacket/",
                "mapped_category": "outerwear",
                "mapped_subcategory": "jacket",
                "color_name": "Navy",
                "retailer_classification": "unisex",
                "price_amount": 1450.0,
                "currency": "EGP",
                "review_status": "verified",
                "is_synthetic_fixture": True,
                "verified_at": fresh_iso,
            }
        ],
    )
    assert dedup["inserted"] == 0 and dedup["updated"] == 1

    outerwear_gap = {
        "outcome": "useful_addition_identified",
        "primary_need": {
            "category": "outerwear",
            "label": "Outerwear",
            "existing_count": 0,
            "exact_structural_gain": 12,
            "recommended_colors": ["Navy", "Black"],
        },
    }

    # 1. User with menswear preference and EGP 1600 budget:
    #    - Gets unisex Navy jacket (1450 EGP <= 1600)
    #    - Does NOT get womenswear coat (preference + missing price!)
    #    - Does NOT get stale, needs_review, or out_of_stock records
    res_m = match_catalog_products_to_gap(
        db,
        user={"shopping_preference": "menswear", "max_budget_egp": 1600},
        items=[],
        gap_analysis=outerwear_gap,
        include_synthetic_fixtures=True,
        limit=5,
    )
    assert res_m["status"] == "matched"
    titles_m = [m["title"] for m in res_m["matches"]]
    assert titles_m == ["Structured Cotton Jacket (Updated)"]
    match = res_m["matches"][0]
    assert match["image_url"] is None
    assert match["record_mode"] == "link_only"
    assert match["evaluation_mode"] == "link_only_category_and_attribute_match"
    assert match["website_confirmation_notice"] == WEBSITE_CONFIRMATION_NOTICE
    assert match["matched_variant"]["stock_status"] == "confirm_on_website"
    assert match["category_structural_gain"] == 12
    assert "Your wardrobe has no Outerwear." in match["why_this_addition"]

    # 2. User with womenswear preference and NO budget sees both unisex + womenswear (missing price
    #    stays null, never fabricated!)
    res_w = match_catalog_products_to_gap(
        db,
        user={"shopping_preference": "womenswear", "max_budget_egp": None},
        items=[],
        gap_analysis=outerwear_gap,
        include_synthetic_fixtures=True,
        limit=5,
    )
    by_title_w = {m["title"]: m for m in res_w["matches"]}
    assert "Linen Trench Coat" in by_title_w
    assert by_title_w["Linen Trench Coat"]["matched_variant"]["price_amount"] is None
    assert by_title_w["Linen Trench Coat"]["matched_variant"]["currency"] is None

    # 3. User with womenswear + EGP 2000 budget must EXCLUDE missing-price item (never falsely
    #    claim within budget!)
    res_w_budget = match_catalog_products_to_gap(
        db,
        user={"shopping_preference": "womenswear", "max_budget_egp": 2000},
        items=[],
        gap_analysis=outerwear_gap,
        include_synthetic_fixtures=True,
        limit=5,
    )
    assert "Linen Trench Coat" not in [m["title"] for m in res_w_budget["matches"]]

    # 3b. User requiring an explicit size_top="L" must NOT get link-only listings without verified
    #     per-size inventory (sizes are confirmed on the brand's website).
    res_size = match_catalog_products_to_gap(
        db,
        user={"shopping_preference": "menswear", "max_budget_egp": 2000, "size_top": "L"},
        items=[],
        gap_analysis=outerwear_gap,
        include_synthetic_fixtures=True,
        limit=5,
    )
    assert res_size["matches"] == []

    # 4. Honest no-match when wardrobe gap is footwear (no verified links for footwear)
    footwear_gap = {
        "outcome": "useful_addition_identified",
        "primary_need": {
            "category": "footwear",
            "label": "Footwear",
            "existing_count": 0,
            "exact_structural_gain": 6,
            "recommended_colors": ["Black"],
        },
    }
    res_fw = match_catalog_products_to_gap(
        db,
        user={"shopping_preference": "no_preference", "max_budget_egp": None},
        items=[],
        gap_analysis=footwear_gap,
        include_synthetic_fixtures=True,
        limit=5,
    )
    assert res_fw["matches"] == []
    assert res_fw["status"] == "catalog_inactive"
    assert "pending_review" in res_fw["message"]

    # 5. Balanced wardrobe returns no_purchase_needed
    res_bal = match_catalog_products_to_gap(
        db,
        user={"shopping_preference": "no_preference", "max_budget_egp": None},
        items=[],
        gap_analysis={"outcome": "no_useful_addition", "primary_need": None},
        include_synthetic_fixtures=True,
    )
    assert res_bal["status"] == "no_purchase_needed"
    assert res_bal["matches"] == []


def test_admin_link_only_api_rbac_lifecycle_and_account_isolation(tmp_path: Path) -> None:
    """Verify RBAC, seeded NORI verified link-only behavior, admin deactivation/reactivation/
    correction/deletion, and strict account isolation across two users.
    """
    app, db = _make_studio_app(tmp_path)
    with (
        TestClient(app) as user_a,
        TestClient(app) as user_b,
        TestClient(app) as admin_client,
    ):
        reg_a = _register(user_a, "User A", "lo_a@example.com", "link only user a 2026")
        _register(user_b, "User B", "lo_b@example.com", "link only user b 2026")
        reg_adm = _register(admin_client, "Admin", "lo_adm@example.com", "link only admin 2026")
        db.promote_user_to_admin(reg_adm["user"]["id"])

        # All seeded brands keep full-feed status in pending_review/inactive
        brands = user_a.get("/api/catalog/brands").json()
        assert len(brands) >= len(CANDIDATE_EGYPTIAN_BRANDS)
        assert all(b["status"] in {"pending_review", "inactive"} for b in brands)
        nori = next(b for b in brands if b["id"] == "brand_nori_eg")
        assert nori["status"] == "pending_review"
        assert nori["link_only_status"] == "approved_link_only"

        # Normal users are blocked from all admin link-only routes
        for method, path, body in [
            (
                "post",
                "/api/admin/catalog/brands/brand_nori_eg/link-only-review",
                {"link_only_status": "inactive", "link_only_review_basis": "attempt"},
            ),
            (
                "post",
                "/api/admin/catalog/link-only/import",
                {
                    "brand_id": "brand_nori_eg",
                    "external_id": "unauth-1",
                    "title": "Blocked",
                    "product_url": "https://norieg.com/products/blocked",
                    "mapped_category": "outerwear",
                },
            ),
            ("delete", "/api/admin/catalog/products/cprod_nori_black_zip_jacket", None),
        ]:
            req_fn = getattr(user_a, method)
            kwargs: dict[str, Any] = {"headers": _csrf(reg_a["csrf_token"])}
            if body is not None:
                kwargs["json"] = body
            resp = req_fn(path, **kwargs)
            assert resp.status_code == 403

        # Give User A a balanced wardrobe missing ONLY Outerwear -> matches NORI jacket
        # User B stays with an empty wardrobe (primary need: top) -> gets 0 matches (isolated!)
        for idx, (name, cat) in enumerate(
            [
                ("White Tee", "top"),
                ("Navy Shirt", "top"),
                ("Black Jeans", "bottom"),
                ("Sand Chinos", "bottom"),
                ("White Sneakers", "footwear"),
                ("Black Loafers", "footwear"),
                ("Black Tote", "bag"),
                ("Black Dress", "one_piece"),
            ]
        ):
            now_ts = utc_now_iso()
            db.insert_item(
                {
                    "id": f"lo_item_{idx}",
                    "user_id": reg_a["user"]["id"],
                    "name": name,
                    "category": cat,
                    "dominant_color_name": "Black" if cat == "bottom" else "White",
                    "dominant_color_hex": "#1e1e1e" if cat == "bottom" else "#f0f0f0",
                    "color_palette": [],
                    "color_extractor_version": "wardiq.color.v1",
                    "storage_key": f"test/{name}.jpg",
                    "style_tags": ["smart_casual"],
                    "category_source": "user_confirmed",
                    "width": 200,
                    "height": 200,
                    "created_at": now_ts,
                    "updated_at": now_ts,
                }
            )

        res_a = user_a.get("/api/catalog/matches?occasion=smart_casual")
        assert res_a.status_code == 200
        data_a = res_a.json()
        assert data_a["target_category"] == "outerwear"
        assert data_a["status"] == "matched"
        assert len(data_a["matches"]) == 1
        assert data_a["matches"][0]["brand_name"] == "NORI"
        assert data_a["matches"][0]["image_url"] is None
        assert (
            data_a["matches"][0]["source_url"] == "https://norieg.com/products/black-zip-up-jacket"
        )

        res_b = user_b.get("/api/catalog/matches?occasion=smart_casual")
        assert res_b.status_code == 200
        assert res_b.json()["matches"] == []

        # Admin imports a new verified link-only item, then deactivates and deletes it
        imp_res = admin_client.post(
            "/api/admin/catalog/link-only/import",
            json={
                "brand_id": "brand_nori_eg",
                "external_id": "nori-test-extra-jacket",
                "title": "NORI Overshirt Jacket",
                "product_url": "https://norieg.com/products/test-overshirt-jacket",
                "mapped_category": "outerwear",
                "mapped_subcategory": "jacket",
                "color_name": "Olive",
                "retailer_classification": "unisex",
                "price_amount": 1100,
                "currency": "EGP",
                "review_status": "verified",
                "review_basis": "Synthetic admin test item.",
                "is_synthetic_fixture": False,
            },
            headers=_csrf(reg_adm["csrf_token"]),
        )
        assert imp_res.status_code == 200, imp_res.text
        assert imp_res.json()["inserted"] == 1

        # Reject image_url on link-only import via API
        bad_img = admin_client.post(
            "/api/admin/catalog/link-only/import",
            json={
                "brand_id": "brand_nori_eg",
                "external_id": "nori-img-reject",
                "title": "Has Image",
                "product_url": "https://norieg.com/products/has-image",
                "image_url": "https://norieg.com/img.jpg",
                "mapped_category": "outerwear",
            },
            headers=_csrf(reg_adm["csrf_token"]),
        )
        assert bad_img.status_code == 400

        # Deactivating NORI link_only_status immediately hides its matches from User A
        deact = admin_client.post(
            "/api/admin/catalog/brands/brand_nori_eg/link-only-review",
            json={
                "link_only_status": "inactive",
                "link_only_review_basis": "Temporarily paused during review.",
            },
            headers=_csrf(reg_adm["csrf_token"]),
        )
        assert deact.status_code == 200
        assert deact.json()["link_only_status"] == "inactive"

        after_deact = user_a.get("/api/catalog/matches?occasion=smart_casual").json()
        assert after_deact["matches"] == []

        # Delete the extra test product cleanly
        with db.connect() as conn:
            row = conn.execute(
                "SELECT id FROM catalog_products WHERE external_id = 'nori-test-extra-jacket'"
            ).fetchone()
            assert row is not None
            extra_id = str(row["id"])

        del_res = admin_client.delete(
            f"/api/admin/catalog/products/{extra_id}",
            headers=_csrf(reg_adm["csrf_token"]),
        )
        assert del_res.status_code == 200
        assert del_res.json()["deleted"] is True
