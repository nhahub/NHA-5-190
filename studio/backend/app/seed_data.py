"""Curated demo templates and isolated per-session demo provisioning & cleanup."""

from __future__ import annotations

import secrets
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from uuid import uuid4

from PIL import Image

from app.config import SEED_ASSETS_DIR
from app.db import StudioDatabase
from app.image_service import encode_garment_jpeg
from app.pipeline_adapter import WardiqPipelineAdapter
from app.security import future_utc_iso, hash_password
from app.storage import PhotoStorage

DEMO_TEMPLATES: list[dict[str, Any]] = [
    {
        "id": "nadia_capsule",
        "name": "Nadia",
        "subtitle": "Minimalist Capsule",
        "persona_note": (
            "Clean neutrals, crisp shirting, knitwear, and tailored staples with zero outerwear — "
            "starts with no feedback to show explicit null preference evidence and live reranking."
        ),
        "default_occasion": "smart_casual",
        "accent_hint": "Tailored neutrals · Missing outerwear",
    },
    {
        "id": "tariq_utility",
        "name": "Tariq",
        "subtitle": "Weekend Utility",
        "persona_note": (
            "Relaxed knitwear, denim, khaki chinos, olive layering, and utility jackets with no "
            "bag — "
            "includes preloaded feedback events to illustrate preference-driven reranking."
        ),
        "default_occasion": "casual",
        "accent_hint": "Earthy layers · Missing bag · Preloaded preferences",
    },
    {
        "id": "layla_editorial",
        "name": "Layla",
        "subtitle": "Studio Editorial",
        "persona_note": (
            "Dress-forward evening and studio wardrobe across three dresses, tailored outerwear, "
            "and "
            "three footwear options, plus three tops waiting for a bottom to unlock separates."
        ),
        "default_occasion": "evening",
        "accent_hint": "Dress-forward editorial · Missing bottom",
    },
]

DEMO_TEMPLATE_BY_ID = {t["id"]: t for t in DEMO_TEMPLATES}

TEMPLATE_ITEMS: dict[str, list[dict[str, Any]]] = {
    "nadia_capsule": [
        {
            "slug": "top_white_tee",
            "name": "White Rolled-Sleeve Cotton Tee",
            "category": "top",
            "style_tags": ["casual", "minimalist"],
            "asset": "nadia_top_white_tee.jpg",
        },
        {
            "slug": "top_blue_oxford",
            "name": "Washed Blue Oxford Shirt",
            "category": "top",
            "style_tags": ["smart_casual", "tailored", "minimalist"],
            "asset": "nadia_top_blue_oxford.jpg",
        },
        {
            "slug": "top_cream_knit",
            "name": "Cream Ribbed Crewneck Sweater",
            "category": "top",
            "style_tags": ["smart_casual", "minimalist", "relaxed"],
            "asset": "nadia_top_cream_knit.jpg",
        },
        {
            "slug": "top_navy_silk_shirt",
            "name": "Navy Silk Button-Down Blouse",
            "category": "top",
            "style_tags": ["tailored", "structured", "evening"],
            "asset": "nadia_top_navy_silk_shirt.jpg",
        },
        {
            "slug": "bottom_black_trousers",
            "name": "Tailored Black Wool Trousers",
            "category": "bottom",
            "style_tags": ["tailored", "smart_casual", "structured"],
            "asset": "nadia_bottom_black_trousers.jpg",
        },
        {
            "slug": "bottom_indigo_jeans",
            "name": "Straight Indigo Denim Jeans",
            "category": "bottom",
            "style_tags": ["casual", "relaxed"],
            "asset": "nadia_bottom_indigo_jeans.jpg",
        },
        {
            "slug": "bottom_sand_chinos",
            "name": "Sand Pleated Wide Trousers",
            "category": "bottom",
            "style_tags": ["smart_casual", "tailored", "minimalist"],
            "asset": "nadia_bottom_sand_chinos.jpg",
        },
        {
            "slug": "dress_noir_column",
            "name": "Minimalist Noir Column Midi Dress",
            "category": "one_piece",
            "style_tags": ["evening", "minimalist", "tailored"],
            "asset": "layla_dress_noir_evening.jpg",
        },
        {
            "slug": "shoe_white_sneakers",
            "name": "White Leather Low Sneakers",
            "category": "footwear",
            "style_tags": ["casual", "minimalist"],
            "asset": "nadia_shoe_white_sneakers.jpg",
        },
        {
            "slug": "shoe_black_loafers",
            "name": "Black Slip-On Leather Loafers",
            "category": "footwear",
            "style_tags": ["smart_casual", "tailored", "minimalist"],
            "asset": "nadia_shoe_black_loafers.jpg",
        },
        {
            "slug": "bag_black_tote",
            "name": "Structured Black Pebbled Tote",
            "category": "bag",
            "style_tags": ["smart_casual", "structured", "tailored"],
            "asset": "nadia_bag_black_tote.jpg",
        },
        {
            "slug": "bag_minimal_crossbody",
            "name": "Structured Minimalist Crossbody Bag",
            "category": "bag",
            "style_tags": ["evening", "minimalist", "structured"],
            "asset": "layla_bag_saffiano_crossbody.jpg",
        },
    ],
    "tariq_utility": [
        {
            "slug": "top_grey_knit",
            "name": "Charcoal Roll-Neck Knit Sweater",
            "category": "top",
            "style_tags": ["smart_casual", "relaxed", "minimalist"],
            "asset": "tariq_top_grey_knit.jpg",
        },
        {
            "slug": "top_striped_tee",
            "name": "Spruce Striped Boat-Neck Tee",
            "category": "top",
            "style_tags": ["casual", "relaxed"],
            "asset": "tariq_top_striped_tee.jpg",
        },
        {
            "slug": "top_chambray_shirt",
            "name": "Indigo Chambray Work Shirt",
            "category": "top",
            "style_tags": ["casual", "relaxed", "smart_casual"],
            "asset": "tariq_top_chambray_shirt.jpg",
        },
        {
            "slug": "top_olive_polo",
            "name": "Olive Piqué Polo Shirt",
            "category": "top",
            "style_tags": ["smart_casual", "casual", "minimalist"],
            "asset": "tariq_top_olive_polo.jpg",
        },
        {
            "slug": "bottom_khaki_chinos",
            "name": "Tapered Khaki Cotton Chinos",
            "category": "bottom",
            "style_tags": ["smart_casual", "casual"],
            "asset": "tariq_bottom_khaki_chinos.jpg",
        },
        {
            "slug": "bottom_crop_denim",
            "name": "Dark Rinse Everyday Jeans",
            "category": "bottom",
            "style_tags": ["casual", "relaxed"],
            "asset": "tariq_bottom_crop_denim.jpg",
        },
        {
            "slug": "bottom_charcoal_trousers",
            "name": "Charcoal Twill Straight Trousers",
            "category": "bottom",
            "style_tags": ["tailored", "smart_casual", "structured"],
            "asset": "tariq_bottom_charcoal_trousers.jpg",
        },
        {
            "slug": "outer_army_jacket",
            "name": "Olive Utility Button Jacket",
            "category": "outerwear",
            "style_tags": ["casual", "relaxed", "structured"],
            "asset": "tariq_outer_army_jacket.jpg",
        },
        {
            "slug": "outer_denim_jacket",
            "name": "Washed Indigo Denim Trucker Jacket",
            "category": "outerwear",
            "style_tags": ["casual", "relaxed"],
            "asset": "tariq_outer_denim_jacket.jpg",
        },
        {
            "slug": "shoe_canvas_sneakers",
            "name": "Minimalist Canvas Low-Tops",
            "category": "footwear",
            "style_tags": ["casual", "minimalist"],
            "asset": "tariq_shoe_canvas_sneakers.jpg",
        },
        {
            "slug": "shoe_suede_boots",
            "name": "Suede Ankle Boots",
            "category": "footwear",
            "style_tags": ["smart_casual", "structured"],
            "asset": "tariq_shoe_suede_boots.jpg",
        },
        {
            "slug": "shoe_brown_derby",
            "name": "Cognac Leather Derby Shoes",
            "category": "footwear",
            "style_tags": ["tailored", "smart_casual", "evening"],
            "asset": "tariq_shoe_brown_derby.jpg",
        },
    ],
    "layla_editorial": [
        {
            "slug": "top_white_blouse",
            "name": "Tailored Ivory Poplin Blouse",
            "category": "top",
            "style_tags": ["tailored", "smart_casual", "minimalist"],
            "asset": "layla_top_white_blouse.jpg",
        },
        {
            "slug": "top_black_cashmere",
            "name": "Black Cashmere Turtleneck",
            "category": "top",
            "style_tags": ["minimalist", "evening", "tailored"],
            "asset": "layla_top_black_cashmere.jpg",
        },
        {
            "slug": "top_emerald_blouse",
            "name": "Emerald Draped Silk Blouse",
            "category": "top",
            "style_tags": ["evening", "tailored", "smart_casual"],
            "asset": "layla_top_emerald_blouse.jpg",
        },
        {
            "slug": "dress_emerald_midi",
            "name": "Forest Green Waisted Shirt Dress",
            "category": "one_piece",
            "style_tags": ["casual", "smart_casual", "structured"],
            "asset": "layla_dress_emerald_midi.jpg",
        },
        {
            "slug": "dress_noir_evening",
            "name": "Black Draped Satin Midi Dress",
            "category": "one_piece",
            "style_tags": ["evening", "tailored", "minimalist"],
            "asset": "layla_dress_noir_evening.jpg",
        },
        {
            "slug": "dress_burgundy_wrap",
            "name": "Burgundy Pleated Wrap Dress",
            "category": "one_piece",
            "style_tags": ["evening", "smart_casual", "structured"],
            "asset": "layla_dress_burgundy_wrap.jpg",
        },
        {
            "slug": "outer_trench_coat",
            "name": "Tailored Stone Trench Coat",
            "category": "outerwear",
            "style_tags": ["tailored", "structured", "smart_casual"],
            "asset": "layla_outer_trench_coat.jpg",
        },
        {
            "slug": "outer_black_blazer",
            "name": "Tailored Black Double-Breasted Blazer",
            "category": "outerwear",
            "style_tags": ["tailored", "structured", "evening"],
            "asset": "layla_outer_black_blazer.jpg",
        },
        {
            "slug": "shoe_heel_sandals",
            "name": "Black Leather Heel Sandals",
            "category": "footwear",
            "style_tags": ["evening", "tailored"],
            "asset": "layla_shoe_heel_sandals.jpg",
        },
        {
            "slug": "shoe_black_loafers",
            "name": "Black Slip-On Leather Loafers",
            "category": "footwear",
            "style_tags": ["smart_casual", "tailored", "minimalist"],
            "asset": "nadia_shoe_black_loafers.jpg",
        },
        {
            "slug": "shoe_white_sneakers",
            "name": "Crisp White Canvas Low-Tops",
            "category": "footwear",
            "style_tags": ["casual", "relaxed", "minimalist"],
            "asset": "layla_shoe_white_sneakers.jpg",
        },
        {
            "slug": "bag_saffiano_crossbody",
            "name": "Structured Leather Crossbody",
            "category": "bag",
            "style_tags": ["evening", "structured", "minimalist"],
            "asset": "layla_bag_saffiano_crossbody.jpg",
        },
        {
            "slug": "bag_black_tote",
            "name": "Structured Black Pebbled Tote",
            "category": "bag",
            "style_tags": ["smart_casual", "tailored", "structured"],
            "asset": "nadia_bag_black_tote.jpg",
        },
    ],
}

_SEED_ASSET_CACHE: dict[
    str, tuple[bytes, int, int, dict[str, Any], list[float] | None, str | None]
] = {}


def list_demo_template_summaries() -> list[dict[str, Any]]:
    return [
        {
            **tpl,
            "item_count": len(TEMPLATE_ITEMS.get(tpl["id"], [])),
        }
        for tpl in DEMO_TEMPLATES
    ]


def _load_seed_asset(
    asset_name: str,
    adapter: WardiqPipelineAdapter,
    seed_assets_dir: Path = SEED_ASSETS_DIR,
) -> tuple[bytes, int, int, dict[str, Any], list[float] | None, str | None]:
    src_path = (seed_assets_dir / asset_name).resolve()
    key = str(src_path)
    if key in _SEED_ASSET_CACHE:
        return _SEED_ASSET_CACHE[key]
    if not src_path.is_file():
        raise FileNotFoundError(f"Missing seed asset: {src_path}")
    with Image.open(src_path) as raw_img:
        rgb = raw_img.convert("RGB")
        jpeg_bytes, width, height = encode_garment_jpeg(rgb)
        color_info = adapter.extract_color_features(rgb, use_ml_segmentation=False)
        clip_embedding, clip_model_version = adapter.extract_clip_embedding(rgb)
    result = (jpeg_bytes, width, height, color_info, clip_embedding, clip_model_version)
    _SEED_ASSET_CACHE[key] = result
    return result


def _default_demo_season_tags(name: str, category: str) -> list[str]:
    lower = name.lower()
    if category == "outerwear" or any(k in lower for k in ("coat", "trench", "jacket", "blazer")):
        if "trench" in lower or "utility" in lower:
            return ["mild", "cool", "rainy"]
        return ["mild", "cool"]
    if any(k in lower for k in ("sweater", "knit", "cashmere", "wool", "boots")):
        return ["cool", "rainy"] if "boots" in lower else ["mild", "cool"]
    if any(k in lower for k in ("sandal", "tee", "polo", "shirt dress")):
        return ["warm", "mild"]
    if category == "bag":
        return ["warm", "mild", "cool", "rainy"]
    if category == "footwear":
        return ["warm", "mild", "cool"]
    return ["warm", "mild", "cool"]


def populate_demo_wardrobe_for_user(
    db: StudioDatabase,
    storage: PhotoStorage,
    adapter: WardiqPipelineAdapter,
    *,
    demo_user_id: str,
    template_id: str,
    seed_assets_dir: Path = SEED_ASSETS_DIR,
) -> dict[str, Any]:
    """Populate an isolated copy of a sample template into a temporary demo account."""
    if template_id not in DEMO_TEMPLATE_BY_ID:
        raise ValueError(f"Unknown demo template: {template_id}")

    template = DEMO_TEMPLATE_BY_ID[template_id]
    specs = TEMPLATE_ITEMS[template_id]
    base_time = datetime(2026, 11, 20, 10, 0, 0, tzinfo=timezone.utc)
    slug_to_item_id: dict[str, str] = {}
    written_keys: list[str] = []

    try:
        for idx, spec in enumerate(specs):
            jpeg_bytes, width, height, color_info, clip_embedding, clip_model_version = (
                _load_seed_asset(spec["asset"], adapter, seed_assets_dir=seed_assets_dir)
            )
            item_id = f"{demo_user_id}_{spec['slug']}"
            storage_key = storage.generate_key("demos", demo_user_id, "jpg")
            storage.put_bytes(storage_key, jpeg_bytes, content_type="image/jpeg")
            written_keys.append(storage_key)

            ts = (base_time + timedelta(minutes=idx * 3)).isoformat(timespec="microseconds")
            db.insert_item(
                {
                    "id": item_id,
                    "user_id": demo_user_id,
                    "name": spec["name"],
                    "category": spec["category"],
                    "style_tags": list(spec["style_tags"]),
                    "season_tags": list(
                        spec.get("season_tags")
                        or _default_demo_season_tags(spec["name"], spec["category"])
                    ),
                    "storage_key": storage_key,
                    "storage_backend": storage.backend_name,
                    "dominant_color_name": color_info["dominant_color_name"],
                    "dominant_color_hex": color_info["dominant_color_hex"],
                    "color_palette": color_info["color_palette"],
                    "color_extractor_version": color_info["color_extractor_version"],
                    "color_region_method": color_info.get(
                        "color_region_method", "border_foreground_v1"
                    ),
                    "color_selection_mode": color_info.get(
                        "color_selection_mode", "auto_border_foreground"
                    ),
                    "color_warnings": color_info.get("color_warnings", []),
                    "color_secondary": color_info.get("color_secondary", []),
                    "color_is_multicolour": bool(color_info.get("color_is_multicolour", False)),
                    "color_crop_box": color_info.get("color_crop_box"),
                    "category_source": "seeded_demo_copy",
                    "predicted_category": None,
                    "prediction_confidence": None,
                    "clip_embedding": clip_embedding,
                    "clip_model_version": clip_model_version,
                    "width": width,
                    "height": height,
                    "created_at": ts,
                    "updated_at": ts,
                }
            )
            slug_to_item_id[spec["slug"]] = item_id

        # Preload isolated baseline feedback for Tariq's demo template
        if template_id == "tariq_utility":
            from wardiq.compatibility.candidate_generator import compute_stable_outfit_id

            cfg_ver = str(adapter.candidate_rules["config_version"])
            liked_outfit = compute_stable_outfit_id(
                [
                    slug_to_item_id["top_grey_knit"],
                    slug_to_item_id["bottom_khaki_chinos"],
                    slug_to_item_id["outer_army_jacket"],
                    slug_to_item_id["shoe_suede_boots"],
                ],
                cfg_ver,
            )
            disliked_outfit = compute_stable_outfit_id(
                [
                    slug_to_item_id["top_striped_tee"],
                    slug_to_item_id["bottom_crop_denim"],
                    slug_to_item_id["shoe_canvas_sneakers"],
                ],
                cfg_ver,
            )
            db.record_feedback(
                event_id=f"{demo_user_id}_seed_like_01",
                user_id=demo_user_id,
                target_type="outfit",
                target_id=liked_outfit,
                action="like",
                occurred_at=(base_time + timedelta(hours=2)).isoformat(timespec="microseconds"),
                source="explicit_user",
            )
            db.record_feedback(
                event_id=f"{demo_user_id}_seed_dislike_01",
                user_id=demo_user_id,
                target_type="outfit",
                target_id=disliked_outfit,
                action="dislike",
                occurred_at=(base_time + timedelta(hours=2, minutes=5)).isoformat(
                    timespec="microseconds"
                ),
                source="explicit_user",
            )
    except Exception:
        for key in written_keys:
            storage.delete(key)
        raise

    return template


def create_isolated_demo_user(
    db: StudioDatabase,
    storage: PhotoStorage,
    adapter: WardiqPipelineAdapter,
    *,
    template_id: str,
    ttl_hours: int,
    seed_assets_dir: Path = SEED_ASSETS_DIR,
) -> dict[str, Any]:
    """Create a brand-new temporary demo account populated from the chosen template."""
    if template_id not in DEMO_TEMPLATE_BY_ID:
        raise ValueError(f"Unsupported demo template '{template_id}'.")
    template = DEMO_TEMPLATE_BY_ID[template_id]
    demo_user_id = f"demo_{uuid4().hex[:12]}"
    email = f"{demo_user_id}@demo.wardiq.local"
    locked_hash = hash_password(secrets.token_urlsafe(24))
    expires_at = future_utc_iso(hours=ttl_hours)

    db.create_user(
        user_id=demo_user_id,
        name=f"{template['name']} (Demo)",
        email_normalized=email.lower(),
        email_display=email,
        password_hash=locked_hash,
        role="user",
        account_kind="demo",
        default_occasion=template["default_occasion"],
        preferred_occasions=[template["default_occasion"], "casual"],
        style_preferences=[],
        demo_template_id=template_id,
        expires_at=expires_at,
    )

    try:
        populate_demo_wardrobe_for_user(
            db,
            storage,
            adapter,
            demo_user_id=demo_user_id,
            template_id=template_id,
            seed_assets_dir=seed_assets_dir,
        )
    except Exception:
        keys = db.delete_user_and_collect_storage_keys(demo_user_id)
        for key in keys:
            storage.delete(key)
        raise

    user = db.get_user_by_id(demo_user_id)
    assert user is not None
    return user


def reset_or_switch_demo_user(
    db: StudioDatabase,
    storage: PhotoStorage,
    adapter: WardiqPipelineAdapter,
    *,
    demo_user_id: str,
    template_id: str,
    seed_assets_dir: Path = SEED_ASSETS_DIR,
) -> dict[str, Any]:
    """Reset or switch ONLY this single temporary demo account without touching any other user."""
    if template_id not in DEMO_TEMPLATE_BY_ID:
        raise ValueError(f"Unsupported demo template '{template_id}'.")
    template = DEMO_TEMPLATE_BY_ID[template_id]

    old_keys = db.clear_user_wardrobe_and_feedback_collect_keys(demo_user_id)
    for key in old_keys:
        storage.delete(key)

    db.update_user_profile(
        demo_user_id,
        name=f"{template['name']} (Demo)",
        default_occasion=template["default_occasion"],
        preferred_occasions=[template["default_occasion"], "casual"],
        demo_template_id=template_id,
    )
    populate_demo_wardrobe_for_user(
        db,
        storage,
        adapter,
        demo_user_id=demo_user_id,
        template_id=template_id,
        seed_assets_dir=seed_assets_dir,
    )
    user = db.get_user_by_id(demo_user_id)
    assert user is not None
    return user


def cleanup_expired_demo_sessions(db: StudioDatabase, storage: PhotoStorage) -> dict[str, int]:
    """Delete expired temporary demo accounts and remove their stored photos."""
    expired = db.list_expired_demo_users()
    removed_users = 0
    removed_files = 0
    for row in expired:
        keys = db.delete_user_and_collect_storage_keys(row["id"])
        removed_users += 1
        for key in keys:
            if storage.delete(key):
                removed_files += 1
    return {"removed_demo_accounts": removed_users, "removed_photo_files": removed_files}
