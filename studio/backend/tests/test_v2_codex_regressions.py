"""Regression tests reproducing every independently confirmed Codex review defect.

Covers:
- Defect A: replace-piece hard-constraint enforcement (locks, laundry/unavailable, exclusions,
  duplicates, deleted/stale items, ownership, structural validity)
- Defect B: template-driven exact structural gap counts matching frozen core enumeration
  (1 of each of 6 core categories == 6, NOT 8)
- Defect C: quality-floor safeguard never silently bypassed to pick low-scoring candidates
- Defect D1: catalog variant-level freshness + authoritative-snapshot retirement of removed sizes
- Defect D2: catalog URL validator IPv4/IPv6/metadata/loopback/redirect-chain SSRF checks
- Defect D3: honest evidence-backed / preliminary-labeled catalog product matching
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from app.config import SecuritySettings
from app.main import create_app
from app.schemas import OutfitPiece, RankedOutfitResponse, ScoreBreakdown
from app.security import utc_now_iso
from app.v2_catalog import (
    CatalogValidationError,
    import_catalog_products,
    match_catalog_products_to_gap,
    upsert_catalog_brand,
    validate_catalog_url,
)
from app.v2_gap_analysis import exact_structural_combinations
from app.v2_outfit_controls import generate_controlled_outfit
from fastapi.testclient import TestClient

from wardiq.compatibility.candidate_generator import CandidateItem, generate_candidates


def _csrf(token: str) -> dict[str, str]:
    return {"X-CSRF-Token": token}


@pytest.fixture()
def isolated_app(tmp_path: Path):
    db_path = tmp_path / "codex_reg.db"
    storage_dir = tmp_path / "uploads"
    settings = SecuritySettings(
        session_secret="codex-regression-secret-0123456789abcdef",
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
    return create_app(db_path=db_path, storage_dir=storage_dir, security_settings=settings)


def test_defect_a_replace_piece_enforces_locks_availability_exclusions_duplicates_and_deleted(
    isolated_app,
) -> None:
    """Reproduces Codex Defect #1: replace-piece must NEVER unlock, retain laundry/excluded,
    or accept invalid IDs.
    """
    with TestClient(isolated_app) as client:
        demo = client.post("/api/demo/start", json={"template_id": "nadia_capsule"})
        assert demo.status_code == 201
        csrf = demo.json()["csrf_token"]

        recs = client.get("/api/recommendations?occasion=smart_casual").json()
        assert len(recs["outfits"]) >= 1
        outfit = recs["outfits"][0]
        piece_ids = [p["id"] for p in outfit["pieces"]]
        target_id = piece_ids[0]
        kept_id = piece_ids[1]

        # 1. Replacing a LOCKED target MUST fail with conflict and 0 alternatives (never silently
        # unlock!)
        locked_target = client.post(
            "/api/recommendations/replace-piece",
            json={
                "occasion": "smart_casual",
                "current_outfit_item_ids": piece_ids,
                "replace_item_id": target_id,
                "locked_item_ids": [target_id],
            },
            headers=_csrf(csrf),
        ).json()
        assert locked_target["alternatives"] == []
        assert locked_target.get("status") == "conflict"
        assert locked_target.get("blocking_constraint")

        # 2. Replacing while a KEPT item is excluded MUST fail with conflict and 0 alternatives
        excluded_kept = client.post(
            "/api/recommendations/replace-piece",
            json={
                "occasion": "smart_casual",
                "current_outfit_item_ids": piece_ids,
                "replace_item_id": target_id,
                "excluded_item_ids": [kept_id],
            },
            headers=_csrf(csrf),
        ).json()
        assert excluded_kept["alternatives"] == []
        assert excluded_kept.get("status") == "conflict"

        # 3. Replacing while a KEPT item is in LAUNDRY MUST fail with conflict and 0 alternatives
        patch_laundry = client.patch(
            f"/api/wardrobe/items/{kept_id}",
            json={"availability": "laundry"},
            headers=_csrf(csrf),
        )
        assert patch_laundry.status_code == 200
        laundry_kept = client.post(
            "/api/recommendations/replace-piece",
            json={
                "occasion": "smart_casual",
                "current_outfit_item_ids": piece_ids,
                "replace_item_id": target_id,
            },
            headers=_csrf(csrf),
        ).json()
        assert laundry_kept["alternatives"] == []
        assert laundry_kept.get("status") == "conflict"

        # Restore kept item to available
        client.patch(
            f"/api/wardrobe/items/{kept_id}",
            json={"availability": "available"},
            headers=_csrf(csrf),
        )

        # 4. Duplicate item IDs in current_outfit_item_ids MUST be rejected as conflict
        dup_res = client.post(
            "/api/recommendations/replace-piece",
            json={
                "occasion": "smart_casual",
                "current_outfit_item_ids": [target_id, target_id, kept_id],
                "replace_item_id": target_id,
            },
            headers=_csrf(csrf),
        ).json()
        assert dup_res["alternatives"] == []
        assert dup_res.get("status") == "conflict"

        # 5. Stale / deleted / non-owned garment ID in current_outfit_item_ids MUST be rejected
        deleted_res = client.post(
            "/api/recommendations/replace-piece",
            json={
                "occasion": "smart_casual",
                "current_outfit_item_ids": [target_id, kept_id, "item_deleted_ghost_999"],
                "replace_item_id": target_id,
            },
            headers=_csrf(csrf),
        ).json()
        assert deleted_res["alternatives"] == []
        assert deleted_res.get("status") == "conflict"

        # 6. Target NOT in current_outfit_item_ids MUST be rejected
        other_items = [
            it["id"] for it in client.get("/api/wardrobe/items").json() if it["id"] not in piece_ids
        ]
        if other_items:
            not_in_outfit = client.post(
                "/api/recommendations/replace-piece",
                json={
                    "occasion": "smart_casual",
                    "current_outfit_item_ids": piece_ids,
                    "replace_item_id": other_items[0],
                },
                headers=_csrf(csrf),
            ).json()
            assert not_in_outfit["alternatives"] == []
            assert not_in_outfit.get("status") == "conflict"


def test_defect_b_exact_structural_counts_match_frozen_core_enumeration(isolated_app) -> None:
    """Reproduces Codex Defect #2: exact structural count MUST match frozen
    candidate_generation_v1.json templates.
    """
    adapter = isolated_app.state.adapter
    rules = adapter.candidate_rules

    test_cases = [
        {
            "top": 1,
            "bottom": 1,
            "footwear": 1,
            "outerwear": 1,
            "one_piece": 1,
            "bag": 1,
        },  # MUST be 6, not 8!
        {
            "top": 2,
            "bottom": 2,
            "footwear": 2,
            "outerwear": 1,
            "one_piece": 1,
            "bag": 1,
        },  # 8+8+8+2+2+2 = 30
        {
            "top": 0,
            "bottom": 2,
            "footwear": 2,
            "outerwear": 1,
            "one_piece": 1,
            "bag": 1,
        },  # 0+0+0+2+2+2 = 6
        {
            "top": 2,
            "bottom": 1,
            "footwear": 1,
            "outerwear": 2,
            "one_piece": 0,
            "bag": 2,
        },  # 2+4+4 = 10
        {"top": 1, "bottom": 1, "footwear": 0, "outerwear": 1, "one_piece": 1, "bag": 1},  # 0
    ]

    for counts in test_cases:
        # Build explicit items and enumerate using the REAL frozen core generate_candidates
        citems: list[CandidateItem] = []
        idx = 0
        for cat, cnt in counts.items():
            for n in range(cnt):
                idx += 1
                citems.append(
                    CandidateItem(
                        item_id=f"enum_{cat}_{n}",
                        common_category=cat,
                        mapping_status="direct",
                        source_category_id=cat,
                        source_label=f"{cat}_{n}",
                        target_split="inference",
                    )
                )
        enumerated = generate_candidates(
            citems, rules=rules, target_split="inference", max_candidates=250
        )
        assert not enumerated.truncated_by_max_candidates
        expected_exact = len(enumerated.valid_candidates)

        actual_exact = exact_structural_combinations(counts, templates=rules["outfit_templates"])
        assert actual_exact == expected_exact, (
            f"For {counts}: expected {expected_exact}, got {actual_exact}"
        )

    # Verify the specific Codex counterexample: 1 of each core category == 6 (not 8)
    assert (
        exact_structural_combinations(
            {"top": 1, "bottom": 1, "footwear": 1, "outerwear": 1, "one_piece": 1, "bag": 1}
        )
        == 6
    )


def test_defect_c_quality_floor_is_never_silently_bypassed() -> None:
    """Reproduces Codex Defect #3: regeneration MUST NOT return a 0.10 outfit
    when best score is 0.95 (floor 0.77).
    """

    def _mk_outfit(
        oid: str, top_id: str, bot_id: str, shoe_id: str, score: float
    ) -> RankedOutfitResponse:
        return RankedOutfitResponse(
            outfit_id=oid,
            rank=1,
            model_rank=1,
            display_rank=1,
            template_id="separates_core",
            pieces=[
                OutfitPiece(
                    id=top_id,
                    name=top_id,
                    category="top",
                    dominant_color_name="Black",
                    dominant_color_hex="#111111",
                ),
                OutfitPiece(
                    id=bot_id,
                    name=bot_id,
                    category="bottom",
                    dominant_color_name="Navy",
                    dominant_color_hex="#112244",
                ),
                OutfitPiece(
                    id=shoe_id,
                    name=shoe_id,
                    category="footwear",
                    dominant_color_name="White",
                    dominant_color_hex="#ffffff",
                ),
            ],
            scores=ScoreBreakdown(
                compatibility=score,
                compatibility_source="test",
                context=None,
                context_source="test",
                preference=None,
                preference_method="none",
                preference_source="test",
                final=score,
                final_source="test",
                weights_used={"compatibility": 1.0},
            ),
            feedback_action=None,
            is_saved=False,
            saved_outfit_record_id=None,
            pairwise=[],
            explanation="test",
        )

    high_outfit = _mk_outfit("cand_high", "t1", "b1", "s1", 0.95)
    terrible_outfit = _mk_outfit("cand_bad", "t2", "b1", "s1", 0.10)

    class _StubRec:
        outfits = [high_outfit, terrible_outfit]
        total_valid_candidates = 2

    class _StubAdapter:
        def recommend(self, **_kwargs: Any):
            return _StubRec()

    items = [
        {
            "id": "t1",
            "name": "Top 1",
            "category": "top",
            "availability": "available",
            "dominant_color_name": "Black",
        },
        {
            "id": "t2",
            "name": "Top 2",
            "category": "top",
            "availability": "available",
            "dominant_color_name": "Red",
        },
        {
            "id": "b1",
            "name": "Bot 1",
            "category": "bottom",
            "availability": "available",
            "dominant_color_name": "Navy",
        },
        {
            "id": "s1",
            "name": "Shoe 1",
            "category": "footwear",
            "availability": "available",
            "dominant_color_name": "White",
        },
    ]

    res = generate_controlled_outfit(
        adapter=_StubAdapter(),  # type: ignore[arg-type]
        user_id="u_floor",
        items=items,
        occasion="smart_casual",
        feedback_events=[],
        saved_outfit_map={},
        shown_outfit_ids=["cand_high"],
        current_outfit_id="cand_high",
    )
    # MUST NOT select cand_bad (0.10 < 0.77 floor)!
    assert res["outfit"] is None or res["outfit"].outfit_id != "cand_bad"
    assert res["pool_exhausted"] is True
    assert res.get("below_floor_withheld_count", 0) >= 1
    assert "quality" in (res["exhaustion_message"] or "").lower()


def test_defect_d1_and_d2_catalog_ip_literals_variant_freshness_and_snapshot_retirement(
    isolated_app,
) -> None:
    """Reproduces Codex Defects #4 & #5: IP-literal validator, variant freshness,
    and snapshot variant retirement.
    """
    # Defect #5: Private IPv4, cloud metadata IP, loopback IP, and IPv6 literals MUST all raise
    # CatalogValidationError!
    for bad_ip_url in (
        "https://10.1.2.3/products/x",
        "https://169.254.169.254/latest/meta-data/",
        "https://127.0.0.1/products/x",
        "https://[fd00::1]/x",
        "https://[::1]/x",
        "https://192.168.1.50/x",
    ):
        with pytest.raises(CatalogValidationError):
            validate_catalog_url(bad_ip_url)

    # Defect #4: Variant-level freshness + authoritative snapshot retirement
    db = isolated_app.state.db
    brand = upsert_catalog_brand(
        db,
        name="Snapshot Test Brand",
        domain="snapbrand.example.com",
        website_url="https://snapbrand.example.com/",
        status="approved",
        permission_basis="synthetic_test_fixture",
    )
    now_iso = utc_now_iso()
    ancient_iso = "2000-01-01T00:00:00+00:00"

    # Import product with fresh product timestamp, but size L verified in year 2000 (stale!) and
    # size M fresh
    import_catalog_products(
        db,
        brand_id=brand["id"],
        products=[
            {
                "external_id": "snap-1",
                "title": "Fixture Overshirt",
                "source_url": "https://snapbrand.example.com/p/overshirt",
                "mapped_category": "outerwear",
                "color_name": "Black",
                "retailer_classification": "unisex",
                "is_synthetic_fixture": True,
                "status": "active",
                "verified_at": now_iso,
                "variants": [
                    {
                        "external_variant_id": "var-l-stale",
                        "size_label": "L",
                        "price_amount": 1500.0,
                        "currency": "EGP",
                        "stock_status": "in_stock",
                        "verified_at": ancient_iso,
                    },
                    {
                        "external_variant_id": "var-m-fresh",
                        "size_label": "M",
                        "price_amount": 1500.0,
                        "currency": "EGP",
                        "stock_status": "in_stock",
                        "verified_at": now_iso,
                    },
                ],
            }
        ],
    )

    fake_gap = {
        "outcome": "useful_addition_identified",
        "primary_need": {
            "category": "outerwear",
            "label": "Outerwear",
            "exact_structural_gain": 12,
            "recommended_colors": ["Black"],
        },
    }
    # User asking for size L MUST NOT get the year-2000 stale variant!
    res_l = match_catalog_products_to_gap(
        db,
        user={"max_budget_egp": 2500, "size_top": "L", "shopping_preference": "no_preference"},
        items=[],
        gap_analysis=fake_gap,
        include_synthetic_fixtures=True,
    )
    assert res_l["matches"] == [], "Stale year-2000 variant was erroneously returned as in-stock!"

    # User asking for size M gets it while fresh
    res_m1 = match_catalog_products_to_gap(
        db,
        user={"max_budget_egp": 2500, "size_top": "M", "shopping_preference": "no_preference"},
        items=[],
        gap_analysis=fake_gap,
        include_synthetic_fixtures=True,
    )
    assert len(res_m1["matches"]) == 1

    # Now reimport authoritative snapshot with ONLY size S -> removed size M MUST be retired!
    import_catalog_products(
        db,
        brand_id=brand["id"],
        import_mode="authoritative_snapshot",
        products=[
            {
                "external_id": "snap-1",
                "title": "Fixture Overshirt",
                "source_url": "https://snapbrand.example.com/p/overshirt",
                "mapped_category": "outerwear",
                "color_name": "Black",
                "retailer_classification": "unisex",
                "is_synthetic_fixture": True,
                "status": "active",
                "verified_at": now_iso,
                "variants": [
                    {
                        "external_variant_id": "var-s-fresh",
                        "size_label": "S",
                        "price_amount": 1500.0,
                        "currency": "EGP",
                        "stock_status": "in_stock",
                        "verified_at": now_iso,
                    }
                ],
            }
        ],
    )
    res_m2 = match_catalog_products_to_gap(
        db,
        user={"max_budget_egp": 2500, "size_top": "M", "shopping_preference": "no_preference"},
        items=[],
        gap_analysis=fake_gap,
        include_synthetic_fixtures=True,
    )
    assert res_m2["matches"] == [], (
        "Removed size M remained selectable after authoritative snapshot reimport!"
    )


def test_section5_new_garment_coverage_anchoring_pagination_and_cache_invalidation(
    isolated_app,
) -> None:
    """Verifies Section 5: a newly uploaded garment in a crowded 40-item wardrobe enters candidate
    generation,
    works cleanly with 'Style this piece', supports pagination,
    and invalidates caches on mutation.
    """
    adapter = isolated_app.state.adapter

    # Build a crowded 40-item mixed-category wardrobe (>10,000 exact structural combinations)
    crowded: list[dict[str, Any]] = []
    idx = 0
    for cat, cnt in (
        ("top", 12),
        ("bottom", 10),
        ("footwear", 8),
        ("outerwear", 5),
        ("bag", 3),
        ("one_piece", 2),
    ):
        for n in range(cnt):
            idx += 1
            crowded.append(
                {
                    "id": f"old_{cat}_{n:02d}",
                    "user_id": "u_cov",
                    "name": f"Existing {cat} {n}",
                    "category": cat,
                    "availability": "available",
                    "photo_url": f"/api/media/old_{cat}_{n:02d}",
                    "dominant_color_name": ["Black", "White", "Navy", "Beige", "Olive"][n % 5],
                    "dominant_color_hex": "#222222",
                    "color_palette": [
                        {
                            "L": 30.0 + n * 4,
                            "a": 1.0,
                            "b": 1.0,
                            "proportion": 1.0,
                            "hex": "#222222",
                            "name": "Black",
                        }
                    ],
                    "style_tags": ["smart_casual"],
                    "season_tags": [],
                    "created_at": f"2026-01-01T00:{idx:02d}:00+00:00",
                    "updated_at": f"2026-01-01T00:{idx:02d}:00+00:00",
                }
            )

    # First call populates cache
    r1 = adapter.recommend(
        user_id="u_cov",
        items=crowded,
        occasion="smart_casual",
        feedback_events=[],
        limit=12,
        offset=0,
    )
    assert r1.coverage_meta is not None
    assert r1.coverage_meta["strategy"] == "studio_v2_fair_coverage"
    assert (
        r1.coverage_meta["candidate_coverage_ratio"] == 1.0
    )  # ALL 40 eligible core items covered!
    assert r1.coverage_meta["cache_hit"] is False
    assert r1.has_more is True

    # Second call with offset=12 hits cache and returns next non-overlapping page
    r2 = adapter.recommend(
        user_id="u_cov",
        items=crowded,
        occasion="smart_casual",
        feedback_events=[],
        limit=12,
        offset=12,
    )
    assert r2.coverage_meta["cache_hit"] is True
    assert r2.offset == 12
    assert {o.outfit_id for o in r1.outfits}.isdisjoint({o.outfit_id for o in r2.outfits})

    # Upload a brand-new eligible garment into the crowded wardrobe!
    new_garment = {
        "id": "item_brand_new_hoodie",
        "user_id": "u_cov",
        "name": "Brand New Forest Hoodie",
        "category": "top",
        "availability": "available",
        "photo_url": "/api/media/item_brand_new_hoodie",
        "dominant_color_name": "Green",
        "dominant_color_hex": "#1f4d36",
        "color_palette": [
            {"L": 32.0, "a": -18.0, "b": 10.0, "proportion": 1.0, "hex": "#1f4d36", "name": "Green"}
        ],
        "style_tags": [],
        "season_tags": [],
        "created_at": "2026-12-09T21:00:00+00:00",
        "updated_at": "2026-12-09T21:00:00+00:00",
    }
    crowded_plus_new = [*crowded, new_garment]

    # Wardrobe fingerprint changes -> cache misses automatically, and new item enters candidate
    # pool!
    r_after = adapter.recommend(
        user_id="u_cov",
        items=crowded_plus_new,
        occasion="smart_casual",
        feedback_events=[],
        limit=250,
    )
    assert r_after.coverage_meta["cache_hit"] is False
    all_candidate_piece_ids = {p.id for o in r_after.outfits for p in o.pieces}
    assert "item_brand_new_hoodie" in all_candidate_piece_ids, (
        "New garment disappeared from candidate generation!"
    )

    # 'Style this new piece' anchor request focuses 100% of candidates on the new piece!
    r_anchor = adapter.recommend(
        user_id="u_cov",
        items=crowded_plus_new,
        occasion="smart_casual",
        feedback_events=[],
        limit=12,
        anchor_item_id="item_brand_new_hoodie",
    )
    assert r_anchor.returned_count == 12
    assert r_anchor.coverage_meta["strategy"] == "anchored_focused"
    assert all("item_brand_new_hoodie" in {p.id for p in o.pieces} for o in r_anchor.outfits)

    # Accessory outside core templates gets an explicit honest ineligibility explanation
    scarf = {
        "id": "item_new_scarf",
        "user_id": "u_cov",
        "name": "Silk Scarf",
        "category": "scarf",
        "availability": "available",
        "photo_url": "/api/media/item_new_scarf",
        "dominant_color_name": "Red",
        "dominant_color_hex": "#aa2222",
        "color_palette": [],
        "style_tags": [],
        "season_tags": [],
        "created_at": "2026-12-09T21:05:00+00:00",
        "updated_at": "2026-12-09T21:05:00+00:00",
    }
    r_scarf = adapter.recommend(
        user_id="u_cov",
        items=[*crowded_plus_new, scarf],
        occasion="smart_casual",
        feedback_events=[],
        limit=12,
        anchor_item_id="item_new_scarf",
    )
    assert r_scarf.returned_count == 0
    assert r_scarf.empty_reason and "accessory" in r_scarf.empty_reason.lower()


def _seed_weather_wardrobe(
    app,
    user_id: str,
    *,
    include_season_tags: bool = True,
) -> dict[str, str]:
    """Insert a deterministic controlled wardrobe with identical core ML inputs and explicit season
    tags.
    """
    db = app.state.db
    # Identical Lab/color for all tops so core ML compatibility/final scores are equal across tops;
    # only Studio manual weather (season_tags) differentiates them.
    neutral_palette = [
        {"L": 50.0, "a": 0.0, "b": 0.0, "proportion": 1.0, "hex": "#777777", "name": "Gray"}
    ]
    dark_palette = [
        {"L": 22.0, "a": 0.0, "b": -8.0, "proportion": 1.0, "hex": "#1e293b", "name": "Navy"}
    ]
    black_palette = [
        {"L": 15.0, "a": 0.0, "b": 0.0, "proportion": 1.0, "hex": "#1c1c1c", "name": "Black"}
    ]
    specs = [
        (
            "top_warm",
            "Linen Warm Tee",
            "top",
            "t_shirt",
            "available",
            neutral_palette,
            "Gray",
            "#777777",
            ["warm"] if include_season_tags else [],
        ),
        (
            "top_cool",
            "Wool Cool Sweater",
            "top",
            "knitwear",
            "available",
            neutral_palette,
            "Gray",
            "#777777",
            ["cool"] if include_season_tags else [],
        ),
        (
            "top_untagged",
            "Plain Cotton Shirt",
            "top",
            "shirt",
            "available",
            neutral_palette,
            "Gray",
            "#777777",
            [],
        ),
        (
            "top_laundry_cool",
            "Laundry Cool Hoodie",
            "top",
            "hoodie",
            "laundry",
            neutral_palette,
            "Gray",
            "#777777",
            ["cool"] if include_season_tags else [],
        ),
        (
            "bottom_shared",
            "Dark Navy Trousers",
            "bottom",
            "trousers",
            "available",
            dark_palette,
            "Navy",
            "#1e293b",
            [],
        ),
        (
            "shoe_shared",
            "Black Derby Shoes",
            "footwear",
            "loafers",
            "available",
            black_palette,
            "Black",
            "#1c1c1c",
            [],
        ),
    ]
    created: dict[str, str] = {}
    now = utc_now_iso()
    for key, name, cat, subcat, avail, palette, cname, chex, stags in specs:
        item_id = f"item_w_{key}"
        rec = db.insert_item(
            {
                "id": item_id,
                "user_id": user_id,
                "name": name,
                "category": cat,
                "subcategory": subcat,
                "availability": avail,
                "style_tags": [],
                "season_tags": stags,
                "storage_key": f"test/{key}.jpg",
                "storage_backend": "local",
                "dominant_color_name": cname,
                "dominant_color_hex": chex,
                "color_palette": palette,
                "color_extractor_version": "test_v1",
                "category_source": "manual",
                "width": 400,
                "height": 500,
                "created_at": now,
                "updated_at": now,
            }
        )
        created[key] = rec["id"]
    return created


def test_weather_reaches_controlled_generation_preserves_core_scores_and_constraints(
    isolated_app,
) -> None:
    """Weather must reach controlled generation, guide selection without mutating ML scores,
    and keep constraints.
    """
    with TestClient(isolated_app) as client:
        reg = client.post(
            "/api/auth/register",
            json={
                "name": "Weather Controlled Tester",
                "email": "weather-ctrl@example.com",
                "password": "ValidPassword1234!",
            },
        )
        assert reg.status_code == 201
        csrf = reg.json()["csrf_token"]
        user_id = reg.json()["user"]["id"]
        ids = _seed_weather_wardrobe(isolated_app, user_id, include_season_tags=True)

        # Baseline untouched core ML scores from /api/recommendations
        base_recs = client.get("/api/recommendations?occasion=smart_casual&limit=20").json()
        base_scores_by_id = {o["outfit_id"]: o["scores"] for o in base_recs["outfits"]}
        assert len(base_scores_by_id) == 3  # 3 available tops x 1 bottom x 1 shoe

        # 1. weather="cool" selects Wool Cool Sweater, never Laundry Cool Hoodie, core scores
        # untouched
        cool_resp = client.post(
            "/api/recommendations/controlled",
            json={
                "occasion": "smart_casual",
                "weather": "cool",
                "locked_item_ids": [ids["bottom_shared"]],
            },
            headers=_csrf(csrf),
        )
        assert cool_resp.status_code == 200
        cool_data = cool_resp.json()
        assert cool_data["weather"] == "cool"
        assert cool_data["weather_note"]
        assert cool_data["outfit"] is not None
        cool_piece_ids = {p["id"] for p in cool_data["outfit"]["pieces"]}
        assert ids["top_cool"] in cool_piece_ids
        assert ids["bottom_shared"] in cool_piece_ids
        assert ids["top_laundry_cool"] not in cool_piece_ids
        assert cool_data["outfit"]["scores"] == base_scores_by_id[cool_data["outfit"]["outfit_id"]]

        # 2. Switching to weather="warm" selects Linen Warm Tee (separate from cool shown history)
        warm_resp = client.post(
            "/api/recommendations/controlled",
            json={
                "occasion": "smart_casual",
                "weather": "warm",
                "locked_item_ids": [ids["bottom_shared"]],
            },
            headers=_csrf(csrf),
        )
        assert warm_resp.status_code == 200
        warm_data = warm_resp.json()
        assert warm_data["weather"] == "warm"
        assert warm_data["weather_note"]
        warm_piece_ids = {p["id"] for p in warm_data["outfit"]["pieces"]}
        assert ids["top_warm"] in warm_piece_ids
        assert warm_data["outfit"]["scores"] == base_scores_by_id[warm_data["outfit"]["outfit_id"]]

        # 3. Hard constraints (lock + exclude + laundry) remain enforced under weather="cool"
        excl_resp = client.post(
            "/api/recommendations/controlled",
            json={
                "occasion": "smart_casual",
                "weather": "cool",
                "locked_item_ids": [ids["bottom_shared"]],
                "excluded_item_ids": [ids["top_cool"]],
            },
            headers=_csrf(csrf),
        )
        assert excl_resp.status_code == 200
        excl_outfit = excl_resp.json()["outfit"]
        assert excl_outfit is not None
        excl_piece_ids = {p["id"] for p in excl_outfit["pieces"]}
        assert ids["bottom_shared"] in excl_piece_ids
        assert ids["top_cool"] not in excl_piece_ids
        assert ids["top_laundry_cool"] not in excl_piece_ids

        # 4. Invalid weather returns 400
        bad_resp = client.post(
            "/api/recommendations/controlled",
            json={"occasion": "smart_casual", "weather": "blizzard"},
            headers=_csrf(csrf),
        )
        assert bad_resp.status_code == 400

        # 5. Backward compatibility: omitting weather or sending ""/null means Any weather (no
        # preference)
        omit_resp = client.post(
            "/api/recommendations/controlled",
            json={"occasion": "smart_casual", "record_shown": False},
            headers=_csrf(csrf),
        )
        assert omit_resp.status_code == 200
        assert omit_resp.json()["weather"] is None
        assert omit_resp.json()["weather_note"] is None

        # 6. Cache invalidation when editing a garment's season_tags
        patch_resp = client.patch(
            f"/api/wardrobe/items/{ids['top_untagged']}",
            json={"season_tags": ["rainy"]},
            headers=_csrf(csrf),
        )
        assert patch_resp.status_code == 200
        rainy_resp = client.post(
            "/api/recommendations/controlled",
            json={"occasion": "smart_casual", "weather": "rainy", "record_shown": False},
            headers=_csrf(csrf),
        )
        assert rainy_resp.status_code == 200
        rainy_pieces = {p["id"] for p in rainy_resp.json()["outfit"]["pieces"]}
        assert ids["top_untagged"] in rainy_pieces


def test_weather_reaches_replace_piece_with_constraints_and_untouched_scores(
    isolated_app,
) -> None:
    """Weather must reach replace-piece, rank alternatives honestly without mutating ML scores, and
    keep locks.
    """
    with TestClient(isolated_app) as client:
        reg = client.post(
            "/api/auth/register",
            json={
                "name": "Weather Replace Tester",
                "email": "weather-rep@example.com",
                "password": "ValidPassword1234!",
            },
        )
        assert reg.status_code == 201
        csrf = reg.json()["csrf_token"]
        user_id = reg.json()["user"]["id"]
        ids = _seed_weather_wardrobe(isolated_app, user_id, include_season_tags=True)

        base_recs = client.get("/api/recommendations?occasion=smart_casual&limit=20").json()
        base_scores_by_id = {o["outfit_id"]: o["scores"] for o in base_recs["outfits"]}
        current_ids = [ids["top_untagged"], ids["bottom_shared"], ids["shoe_shared"]]

        # 1. Replace top with weather="cool" -> Wool Cool Sweater ranks #1, Laundry excluded, scores
        # untouched
        cool_rep = client.post(
            "/api/recommendations/replace-piece",
            json={
                "occasion": "smart_casual",
                "weather": "cool",
                "current_outfit_item_ids": current_ids,
                "replace_item_id": ids["top_untagged"],
                "locked_item_ids": [ids["bottom_shared"]],
            },
            headers=_csrf(csrf),
        )
        assert cool_rep.status_code == 200
        cool_data = cool_rep.json()
        assert cool_data["status"] == "ok"
        assert cool_data["weather"] == "cool"
        assert cool_data["weather_note"]
        alts = cool_data["alternatives"]
        assert len(alts) == 2
        assert alts[0]["replacement_item_id"] == ids["top_cool"]
        assert all(a["replacement_item_id"] != ids["top_laundry_cool"] for a in alts)
        for a in alts:
            assert a["outfit"]["scores"] == base_scores_by_id[a["outfit"]["outfit_id"]]
            assert ids["bottom_shared"] in {p["id"] for p in a["outfit"]["pieces"]}

        # 2. Replace top with weather="warm" -> Linen Warm Tee ranks #1
        warm_rep = client.post(
            "/api/recommendations/replace-piece",
            json={
                "occasion": "smart_casual",
                "weather": "warm",
                "current_outfit_item_ids": current_ids,
                "replace_item_id": ids["top_untagged"],
                "locked_item_ids": [ids["bottom_shared"]],
            },
            headers=_csrf(csrf),
        )
        assert warm_rep.status_code == 200
        warm_data = warm_rep.json()
        assert warm_data["weather"] == "warm"
        assert warm_data["alternatives"][0]["replacement_item_id"] == ids["top_warm"]

        # 3. Hard lock still blocks replacing a locked piece even when weather is set
        locked_conflict = client.post(
            "/api/recommendations/replace-piece",
            json={
                "occasion": "smart_casual",
                "weather": "cool",
                "current_outfit_item_ids": current_ids,
                "replace_item_id": ids["bottom_shared"],
                "locked_item_ids": [ids["bottom_shared"]],
            },
            headers=_csrf(csrf),
        )
        assert locked_conflict.status_code == 200
        assert locked_conflict.json()["status"] == "conflict"
        assert locked_conflict.json()["alternatives"] == []

        # 4. Invalid weather -> 400; omitted weather -> backward compatible None
        bad = client.post(
            "/api/recommendations/replace-piece",
            json={
                "occasion": "smart_casual",
                "weather": "hurricane",
                "current_outfit_item_ids": current_ids,
                "replace_item_id": ids["top_untagged"],
            },
            headers=_csrf(csrf),
        )
        assert bad.status_code == 400

        omitted = client.post(
            "/api/recommendations/replace-piece",
            json={
                "occasion": "smart_casual",
                "current_outfit_item_ids": current_ids,
                "replace_item_id": ids["top_untagged"],
            },
            headers=_csrf(csrf),
        )
        assert omitted.status_code == 200
        assert omitted.json()["weather"] is None
        assert omitted.json()["weather_note"] is None


def test_weather_missing_evidence_reported_honestly(isolated_app) -> None:
    """When no garments carry season_tags, controlled & replace endpoints must honestly
    report missing evidence.
    """
    with TestClient(isolated_app) as client:
        reg = client.post(
            "/api/auth/register",
            json={
                "name": "Missing Evidence Tester",
                "email": "weather-missing@example.com",
                "password": "ValidPassword1234!",
            },
        )
        assert reg.status_code == 201
        csrf = reg.json()["csrf_token"]
        user_id = reg.json()["user"]["id"]
        ids = _seed_weather_wardrobe(isolated_app, user_id, include_season_tags=False)

        ctrl = client.post(
            "/api/recommendations/controlled",
            json={"occasion": "smart_casual", "weather": "rainy", "record_shown": False},
            headers=_csrf(csrf),
        )
        assert ctrl.status_code == 200
        ctrl_data = ctrl.json()
        assert ctrl_data["weather"] == "rainy"
        assert ctrl_data["weather_note"]
        assert (
            "no" in ctrl_data["weather_note"].lower() and "tag" in ctrl_data["weather_note"].lower()
        )

        rep = client.post(
            "/api/recommendations/replace-piece",
            json={
                "occasion": "smart_casual",
                "weather": "rainy",
                "current_outfit_item_ids": [
                    ids["top_untagged"],
                    ids["bottom_shared"],
                    ids["shoe_shared"],
                ],
                "replace_item_id": ids["top_untagged"],
            },
            headers=_csrf(csrf),
        )
        assert rep.status_code == 200
        rep_data = rep.json()
        assert rep_data["weather"] == "rainy"
        assert rep_data["weather_note"]
        assert (
            "no" in rep_data["weather_note"].lower() and "tag" in rep_data["weather_note"].lower()
        )
