"""Backend tests for Workstream 2: Realistic, constraint-based Studio trip planning."""

from __future__ import annotations

from pathlib import Path

import pytest
from app.config import SecuritySettings
from app.main import create_app
from app.security import utc_now_iso
from fastapi.testclient import TestClient


def _csrf(token: str) -> dict[str, str]:
    return {"X-CSRF-Token": token}


@pytest.fixture()
def isolated_app(tmp_path: Path):
    settings = SecuritySettings(
        session_secret="trip-planner-test-secret-0123456789",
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
    return create_app(
        db_path=tmp_path / "trip_test.db",
        storage_dir=tmp_path / "uploads",
        security_settings=settings,
    )


def _insert_synthetic_wardrobe(
    app,
    user_id: str,
    specs: list[tuple[str, str, str, str, list[str], list[str]]],
) -> dict[str, str]:
    """Insert (key, name, cat, availability, style_tags, season_tags)
    for deterministic trip tests.
    """
    db = app.state.db
    now = utc_now_iso()
    palette_by_idx = [
        ("#1c1c1c", "Black", 15.0, 0.0, 0.0),
        ("#f4f4f2", "White", 95.0, 0.0, 0.0),
        ("#1e2e4a", "Navy", 22.0, 2.0, -14.0),
        ("#d4bc96", "Sand", 76.0, 4.0, 18.0),
        ("#5f683a", "Olive", 42.0, -8.0, 18.0),
        ("#6b1f2e", "Burgundy", 26.0, 26.0, 8.0),
    ]
    created: dict[str, str] = {}
    for idx, (key, name, cat, avail, stags, seasons) in enumerate(specs):
        hx, cname, L, a, b = palette_by_idx[idx % len(palette_by_idx)]
        rec = db.insert_item(
            {
                "id": f"item_tp_{key}",
                "user_id": user_id,
                "name": name,
                "category": cat,
                "subcategory": None,
                "availability": avail,
                "style_tags": stags,
                "season_tags": seasons,
                "storage_key": f"test/{key}.jpg",
                "storage_backend": "local",
                "dominant_color_name": cname,
                "dominant_color_hex": hx,
                "color_palette": [
                    {"L": L, "a": a, "b": b, "proportion": 1.0, "hex": hx, "name": cname}
                ],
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


def test_five_day_balanced_trip_avoids_top_reuse_and_beats_old_repetitive_capsule(
    isolated_app,
) -> None:
    """Reproduces the 5-day Nadia failure: with 5 tops/dresses, 0 top reuse
    and 5 distinct core looks.
    """
    with TestClient(isolated_app) as client:
        demo = client.post("/api/demo/start", json={"template_id": "nadia_capsule"})
        assert demo.status_code == 201
        csrf = _csrf(demo.json()["csrf_token"])

        resp = client.post(
            "/api/planner/trip",
            json={
                "days": 5,
                "occasions": ["smart_casual", "casual"],
                "packing_mode": "balanced",
                "laundry_available": False,
            },
            headers=csrf,
        )
        assert resp.status_code == 200
        plan = resp.json()
        assert plan["status"] == "complete"
        assert plan["total_outfits_planned"] == 5
        assert plan["uncovered_days"] == []
        metrics = plan["diversity_metrics"]
        assert metrics["top_dress_reuses"] == 0
        assert metrics["consecutive_top_repeats"] == 0
        assert metrics["exact_outfit_repeats"] == 0
        assert metrics["unique_core_outfits"] == 5
        assert len(plan["garment_usage"]) == plan["total_packing_items"]
        assert any("planning assumption" in a.lower() for a in plan["planning_assumptions"])

        # "Generate another plan" produces a distinct valid 5-day itinerary when alternatives exist
        alt = client.post(
            "/api/planner/trip",
            json={
                "days": 5,
                "occasions": ["smart_casual", "casual"],
                "packing_mode": "balanced",
                "laundry_available": False,
                "plan_seed": 1,
                "avoid_plan_signature": plan["plan_signature"],
            },
            headers=csrf,
        )
        assert alt.status_code == 200
        alt_plan = alt.json()
        assert alt_plan["status"] == "complete"
        assert alt_plan["plan_signature"] != plan["plan_signature"]
        assert alt_plan["diversity_metrics"]["top_dress_reuses"] == 0


def test_sparse_three_item_wardrobe_is_honestly_incomplete_and_laundry_or_relaxation_unlocks_days(
    isolated_app,
) -> None:
    """A 3-item wardrobe on a 5-day trip MUST be marked incomplete (1/5 days),
    not 5 repeated days.
    """
    with TestClient(isolated_app) as client:
        reg = client.post(
            "/api/auth/register",
            json={
                "name": "Sparse Trip User",
                "email": "sparse-trip@example.com",
                "password": "TripTestPassword123!",
            },
        )
        assert reg.status_code == 201
        csrf = _csrf(reg.json()["csrf_token"])
        uid = reg.json()["user"]["id"]

        _insert_synthetic_wardrobe(
            isolated_app,
            uid,
            [
                ("t1", "White Tee", "top", "available", ["casual"], ["warm"]),
                ("b1", "Navy Chinos", "bottom", "available", ["casual"], ["warm"]),
                ("s1", "White Sneakers", "footwear", "available", ["casual"], ["warm"]),
            ],
        )

        # Without laundry or top reuse: honestly covers Day 1 only and flags Days 2-5 uncovered!
        inc = client.post(
            "/api/planner/trip",
            json={"days": 5, "occasions": ["casual"], "laundry_available": False},
            headers=csrf,
        ).json()
        assert inc["status"] == "incomplete"
        assert inc["total_outfits_planned"] == 1
        assert inc["uncovered_days"] == [2, 3, 4, 5]
        assert inc["missing_requirements"]
        actions = {r["action"] for r in inc["relaxation_options"]}
        assert "enable_laundry" in actions and "allow_top_reuse" in actions

        # With laundry after Day 2: covers 2 days cleanly (Day 1 pre-laundry, Day 3 post-laundry)
        laundry = client.post(
            "/api/planner/trip",
            json={
                "days": 5,
                "occasions": ["casual"],
                "laundry_available": True,
                "laundry_after_day": 2,
            },
            headers=csrf,
        ).json()
        assert laundry["status"] == "incomplete"
        assert laundry["total_outfits_planned"] == 2
        assert laundry["laundry_after_day"] == 2
        days_planned = [d["day"] for d in laundry["daily_plan"]]
        assert days_planned == [1, 3]

        # With BOTH laundry + explicit allow_top_reuse: covers 4 days (2 pre + 2 post)
        relaxed = client.post(
            "/api/planner/trip",
            json={
                "days": 5,
                "occasions": ["casual"],
                "laundry_available": True,
                "laundry_after_day": 2,
                "allow_top_reuse": True,
            },
            headers=csrf,
        ).json()
        assert relaxed["total_outfits_planned"] == 4


def test_trip_hard_constraints_must_pack_exclusions_unavailable_weather_and_dress_wardrobe(
    isolated_app,
) -> None:
    """Verify must-pack, exclusions, laundry/unavailable items, weather preference,
    and dress wardrobes.
    """
    with TestClient(isolated_app) as client:
        reg = client.post(
            "/api/auth/register",
            json={
                "name": "Constraint Trip User",
                "email": "constraint-trip@example.com",
                "password": "TripTestPassword456!",
            },
        )
        assert reg.status_code == 201
        csrf = _csrf(reg.json()["csrf_token"])
        uid = reg.json()["user"]["id"]

        ids = _insert_synthetic_wardrobe(
            isolated_app,
            uid,
            [
                ("d1", "Emerald Silk Dress", "one_piece", "available", ["evening"], ["warm"]),
                ("d2", "Black Knit Dress", "one_piece", "available", ["smart_casual"], ["cool"]),
                ("d3", "Navy Linen Dress", "one_piece", "available", ["casual"], ["warm"]),
                ("d4", "Laundry Dress", "one_piece", "laundry", ["casual"], ["cool"]),
                (
                    "s1",
                    "Leather Loafers",
                    "footwear",
                    "available",
                    ["smart_casual"],
                    ["cool", "warm"],
                ),
                ("s2", "Strappy Sandals", "footwear", "available", ["evening"], ["warm"]),
                ("j1", "Wool Coat", "outerwear", "available", ["smart_casual"], ["cool"]),
                ("bag1", "Tote Bag", "bag", "available", ["casual"], ["warm", "cool"]),
                ("scarf1", "Silk Scarf", "scarf", "available", ["casual"], ["cool"]),
            ],
        )

        # 1. 3-day dress-based trip with must-pack Wool Coat and excluded Strappy Sandals
        ok = client.post(
            "/api/planner/trip",
            json={
                "days": 3,
                "occasions": ["smart_casual", "evening"],
                "weather": "cool",
                "must_pack_item_ids": [ids["j1"]],
                "excluded_item_ids": [ids["s2"]],
            },
            headers=csrf,
        ).json()
        assert ok["status"] == "complete"
        assert ok["total_outfits_planned"] == 3
        packed_ids = {it["id"] for it in ok["packing_items"]}
        assert ids["j1"] in packed_ids
        assert ids["s2"] not in packed_ids
        assert ids["d4"] not in packed_ids  # Laundry item strictly excluded!
        assert ok["diversity_metrics"]["top_dress_reuses"] == 0

        # 2. Must-pack a LAUNDRY item -> explicit conflict (never silently dropped!)
        bad_laundry = client.post(
            "/api/planner/trip",
            json={"days": 3, "occasions": ["casual"], "must_pack_item_ids": [ids["d4"]]},
            headers=csrf,
        ).json()
        assert bad_laundry["status"] == "conflict"
        assert "laundry" in bad_laundry["coverage_note"].lower()

        # 3. Must-pack + excluded contradiction -> explicit conflict
        contradiction = client.post(
            "/api/planner/trip",
            json={
                "days": 3,
                "occasions": ["casual"],
                "must_pack_item_ids": [ids["d1"]],
                "excluded_item_ids": [ids["d1"]],
            },
            headers=csrf,
        ).json()
        assert contradiction["status"] == "conflict"

        # 4. Non-template accessory must-pack -> explicit conflict
        bad_acc = client.post(
            "/api/planner/trip",
            json={"days": 3, "occasions": ["casual"], "must_pack_item_ids": [ids["scarf1"]]},
            headers=csrf,
        ).json()
        assert bad_acc["status"] == "conflict"

        # 5. Invalid laundry_after_day >= days -> 400
        bad_day = client.post(
            "/api/planner/trip",
            json={
                "days": 3,
                "occasions": ["casual"],
                "laundry_available": True,
                "laundry_after_day": 3,
            },
            headers=csrf,
        )
        assert bad_day.status_code == 400
