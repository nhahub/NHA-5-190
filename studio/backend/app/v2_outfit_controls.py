"""Studio v2 controlled outfit generation, locking, one-piece replacement, exclusions, and diversity
safeguards.

Operates strictly at the Studio layer on top of untouched WARDIQ M3/M4 candidate
generation and scoring (`WardiqPipelineAdapter`). Never mutates core ML weights,
never violates hard constraints (ownership, availability, locks, exclusions), and
always preserves untouched original model ranks and scores alongside display ordering.
"""

from __future__ import annotations

from typing import Any

from app.pipeline_adapter import CATEGORY_LABELS, OCCASION_LABELS, WardiqPipelineAdapter
from app.schemas import RankedOutfitResponse

CORE_ROLES: frozenset[str] = frozenset({"top", "bottom", "one_piece", "footwear", "outerwear"})
BODY_CORE_ROLES: frozenset[str] = frozenset({"top", "bottom", "one_piece"})
TEMPLATE_ACTIVE_ROLES: frozenset[str] = frozenset(
    {"top", "bottom", "one_piece", "footwear", "outerwear", "bag"}
)
STUDIO_WEATHER_BONUS = 0.14


def _clean_weather(weather: str | None) -> str | None:
    if weather is None:
        return None
    cleaned = weather.strip().lower()
    return cleaned or None


def _outfit_weather_stats(
    outfit: RankedOutfitResponse,
    items_by_id: dict[str, dict[str, Any]],
    weather: str | None,
) -> tuple[float | None, int, int]:
    """Return (match_ratio, matched_count, mismatch_count) for an outfit under manual weather.

    Returns (None, 0, 0) when weather is unset or none of the outfit's garments carry season tags.
    """
    if not weather:
        return None, 0, 0
    tagged_pieces = [
        items_by_id[p.id]
        for p in outfit.pieces
        if p.id in items_by_id and items_by_id[p.id].get("season_tags")
    ]
    if not tagged_pieces:
        return None, 0, 0
    matched = sum(1 for it in tagged_pieces if weather in (it.get("season_tags") or []))
    mismatched = len(tagged_pieces) - matched
    return matched / len(tagged_pieces), matched, mismatched


def _build_controlled_weather_note(
    weather: str | None,
    eligible_items: list[dict[str, Any]],
    picked_ratio: float | None,
) -> str | None:
    if not weather:
        return None
    tagged_total = sum(1 for it in eligible_items if it.get("season_tags"))
    if tagged_total == 0:
        return (
            f"Weather set to {weather.title()}, but none of your eligible garments have season "
            "tags yet — add Warm/Mild/Cool/Rainy tags in Wardrobe to prioritize by weather."
        )
    if picked_ratio is None:
        return (
            f"Weather set to {weather.title()}, but garments in this outfit have no season tags "
            f"yet ({tagged_total}/{len(eligible_items)} eligible items tagged; "
            "WARDIQ ML scores untouched)."
        )
    return (
        f"Studio weather preference ({weather.title()}): {round(picked_ratio * 100)}% match "
        f"across tagged pieces ({tagged_total}/{len(eligible_items)} eligible items tagged; "
        "WARDIQ ML scores untouched)."
    )


def validate_hard_constraints(
    *,
    items_by_id: dict[str, dict[str, Any]],
    locked_item_ids: list[str],
    excluded_item_ids: list[str],
) -> tuple[str | None, list[str]]:
    """Validate hard constraints and return (blocking_constraint, relaxation_options)."""
    locked = list(dict.fromkeys(locked_item_ids))
    excluded = set(excluded_item_ids)

    # 1. Ownership / existence
    for lid in locked:
        if lid not in items_by_id:
            return (
                f"Locked garment '{lid}' was not found in your wardrobe.",
                ["Clear invalid lock"],
            )

    # 2. Locked + excluded contradiction
    overlap = [lid for lid in locked if lid in excluded]
    if overlap:
        names = ", ".join(items_by_id[lid]["name"] for lid in overlap)
        return (
            f"Conflict: {names} is both locked and excluded for this session.",
            ["Clear exclusions", "Unlock conflicting piece"],
        )

    # 3. Locked item is in laundry / unavailable
    unavail = [
        lid for lid in locked if items_by_id[lid].get("availability", "available") != "available"
    ]
    if unavail:
        names = ", ".join(
            f"{items_by_id[lid]['name']} ({items_by_id[lid].get('availability')})"
            for lid in unavail
        )
        return (
            f"Locked garment is currently unavailable: {names}. Unavailable or laundry items are "
            "excluded from outfits.",
            ["Mark garment available in Wardrobe", "Unlock unavailable piece"],
        )

    # 4. Non-template accessory locked
    non_template = [
        lid for lid in locked if items_by_id[lid]["category"] not in TEMPLATE_ACTIVE_ROLES
    ]
    if non_template:
        names = ", ".join(
            f"{items_by_id[lid]['name']} "
            f"({CATEGORY_LABELS.get(items_by_id[lid]['category'], items_by_id[lid]['category'])})"
            for lid in non_template
        )
        return (
            f"Cannot lock {names} because WARDIQ outfit templates only assemble core categories "
            "(Top, Bottom, One-Piece, Footwear, Outerwear, Bag).",
            ["Unlock accessory piece"],
        )

    # 5. Structural slot conflicts among locked pieces
    locked_by_cat: dict[str, list[dict[str, Any]]] = {}
    for lid in locked:
        it = items_by_id[lid]
        locked_by_cat.setdefault(it["category"], []).append(it)

    for cat, group in locked_by_cat.items():
        if len(group) > 1:
            cat_label = CATEGORY_LABELS.get(cat, cat)
            names = " and ".join(g["name"] for g in group[:2])
            return (
                f"Conflicting locks: only one {cat_label} can appear in an outfit ({names} are "
                "both locked).",
                [f"Unlock one {cat_label}"],
            )

    if "one_piece" in locked_by_cat and ("top" in locked_by_cat or "bottom" in locked_by_cat):
        return (
            "Conflicting locks: a One-Piece / Dress cannot be combined with a locked Top or "
            "Bottom in WARDIQ templates.",
            ["Unlock the One-Piece / Dress", "Unlock the Top / Bottom"],
        )

    # 6. Check remaining available items can satisfy mandatory footwear + body
    avail_items = [
        it
        for iid, it in items_by_id.items()
        if it.get("availability", "available") == "available" and iid not in excluded
    ]
    avail_cats = {it["category"] for it in avail_items}
    if "footwear" not in avail_cats:
        return (
            "No available Footwear remains after availability and session exclusions. Every "
            "outfit requires footwear.",
            ["Clear exclusions", "Mark footwear available in Wardrobe"],
        )
    has_separates = "top" in avail_cats and "bottom" in avail_cats
    has_one_piece = "one_piece" in avail_cats
    if "one_piece" in locked_by_cat and not has_one_piece:
        return ("No available One-Piece remains.", ["Clear exclusions"])
    if ("top" in locked_by_cat or "bottom" in locked_by_cat) and not has_separates:
        missing = "Bottom" if "bottom" not in avail_cats else "Top"
        return (
            f"No available {missing} remains to pair with your locked piece.",
            ["Clear exclusions", f"Mark a {missing} available or upload one"],
        )
    if not has_separates and not has_one_piece:
        return (
            "Not enough available garments remain (need either a Top + Bottom or a One-Piece / "
            "Dress, plus Footwear).",
            ["Clear exclusions", "Check Laundry / Unavailable items in Wardrobe"],
        )

    return None, []


def generate_controlled_outfit(
    *,
    adapter: WardiqPipelineAdapter,
    user_id: str,
    items: list[dict[str, Any]],
    occasion: str,
    feedback_events: list[dict[str, Any]],
    saved_outfit_map: dict[str, str],
    locked_item_ids: list[str] | None = None,
    excluded_item_ids: list[str] | None = None,
    shown_outfit_ids: list[str] | None = None,
    recent_worn_outfit_ids: list[str] | None = None,
    current_outfit_id: str | None = None,
    weather: str | None = None,
    avoided_colors: list[str] | None = None,
    limit_alternatives: int = 6,
) -> dict[str, Any]:
    """Generate a controlled outfit respecting hard locks/exclusions/availability with
    quality-safeguarded diversity.
    """
    occasion_label = OCCASION_LABELS.get(occasion, occasion)
    clean_weather = _clean_weather(weather)
    items_by_id = {it["id"]: it for it in items}
    locked = list(dict.fromkeys(locked_item_ids or []))
    excluded = set(excluded_item_ids or [])
    shown = set(shown_outfit_ids or [])
    recent_worn = set(recent_worn_outfit_ids or [])

    blocking, relaxations = validate_hard_constraints(
        items_by_id=items_by_id,
        locked_item_ids=locked,
        excluded_item_ids=list(excluded),
    )
    if blocking:
        return {
            "outfit": None,
            "alternatives": [],
            "occasion": occasion,
            "occasion_label": occasion_label,
            "weather": clean_weather,
            "weather_note": _build_controlled_weather_note(clean_weather, [], None),
            "selection_policy_label": (
                "Studio v2 Controlled Regeneration (WARDIQ M3/M4 scores untouched)"
            ),
            "why_this_outfit": None,
            "pool_exhausted": False,
            "exhaustion_message": None,
            "blocking_constraint": blocking,
            "relaxation_options": relaxations,
            "locked_item_ids": locked,
            "excluded_item_ids": sorted(excluded),
            "candidate_pool_meta": {
                "available_items": sum(
                    1 for it in items if it.get("availability", "available") == "available"
                ),
                "eligible_candidates": 0,
                "pool_cap": 250,
                "is_pool_capped": False,
            },
        }

    # Filter wardrobe strictly by hard constraints: availability == 'available' and not excluded
    eligible_items = [
        it
        for it in items
        if it.get("availability", "available") == "available" and it["id"] not in excluded
    ]

    # Run untouched WARDIQ M3/M4 pipeline on eligible items with Studio fair-coverage pinned locks
    rec = adapter.recommend(
        user_id=user_id,
        items=eligible_items,
        occasion=occasion,
        feedback_events=feedback_events,
        saved_outfit_map=saved_outfit_map,
        limit=250,
        view_mode="model_rank",
        locked_item_ids=locked if locked else None,
        include_gap=False,
    )

    locked_set = set(locked)
    eligible_outfits = [o for o in rec.outfits if locked_set.issubset({p.id for p in o.pieces})]
    is_capped = rec.total_valid_candidates >= 250

    if not eligible_outfits:
        return {
            "outfit": None,
            "alternatives": [],
            "occasion": occasion,
            "occasion_label": occasion_label,
            "weather": clean_weather,
            "weather_note": _build_controlled_weather_note(clean_weather, eligible_items, None),
            "selection_policy_label": (
                "Studio v2 Controlled Regeneration (WARDIQ M3/M4 scores untouched)"
            ),
            "why_this_outfit": None,
            "pool_exhausted": False,
            "exhaustion_message": None,
            "blocking_constraint": (
                "No valid outfit satisfies all active locks and exclusions within the evaluated "
                "candidate pool."
            ),
            "relaxation_options": ["Unlock one or more pieces", "Clear session exclusions"],
            "locked_item_ids": locked,
            "excluded_item_ids": sorted(excluded),
            "candidate_pool_meta": {
                "available_items": len(eligible_items),
                "eligible_candidates": 0,
                "pool_cap": 250,
                "is_pool_capped": is_capped,
            },
        }

    # Check if every piece of the current outfit is locked (nothing can change!)
    current_outfit = next((o for o in eligible_outfits if o.outfit_id == current_outfit_id), None)
    if current_outfit is not None:
        current_ids = {p.id for p in current_outfit.pieces}
        if current_ids.issubset(locked_set) and len(eligible_outfits) == 1:
            curr_ratio, _, _ = _outfit_weather_stats(current_outfit, items_by_id, clean_weather)
            return {
                "outfit": current_outfit,
                "alternatives": [],
                "occasion": occasion,
                "occasion_label": occasion_label,
                "weather": clean_weather,
                "weather_note": _build_controlled_weather_note(
                    clean_weather, eligible_items, curr_ratio
                ),
                "selection_policy_label": (
                    "Studio v2 Controlled Regeneration (WARDIQ M3/M4 scores untouched)"
                ),
                "why_this_outfit": "All garments in this outfit are locked, so nothing can change.",
                "pool_exhausted": True,
                "exhaustion_message": (
                    "Every garment in the current outfit is locked. Unlock at least one piece to "
                    "regenerate."
                ),
                "blocking_constraint": None,
                "relaxation_options": ["Unlock one or more pieces"],
                "locked_item_ids": locked,
                "excluded_item_ids": sorted(excluded),
                "candidate_pool_meta": {
                    "available_items": len(eligible_items),
                    "eligible_candidates": len(eligible_outfits),
                    "pool_cap": 250,
                    "is_pool_capped": is_capped,
                },
            }

    # Identify core pieces of current outfit so regeneration seeks meaningful unlocked core changes
    current_core_ids: set[str] = set()
    if current_outfit is not None:
        current_core_ids = {p.id for p in current_outfit.pieces if p.category in CORE_ROLES}

    # Quality-safeguarded diversity selection (keeps untouched ML score within a sensible floor)
    best_ml_score = max(float(o.scores.final) for o in eligible_outfits)
    quality_floor = max(0.0, best_ml_score - 0.18)

    # Compute exposure counts from previously shown & recently worn outfits
    exposure_counts: dict[str, int] = {}
    for o in eligible_outfits:
        if o.outfit_id in shown or o.outfit_id in recent_worn:
            for p in o.pieces:
                if p.id not in locked_set:
                    exposure_counts[p.id] = exposure_counts.get(p.id, 0) + 1

    avoided_lower = {c.strip().lower() for c in (avoided_colors or []) if c.strip()}

    unseen = [
        o for o in eligible_outfits if o.outfit_id not in shown and o.outfit_id != current_outfit_id
    ]
    qualified_unseen = [o for o in unseen if float(o.scores.final) >= quality_floor]
    below_floor_withheld = len(unseen) - len(qualified_unseen)
    pool_exhausted = False
    exhaustion_message: str | None = None

    # STRICT quality safeguard: NEVER silently bypass quality_floor to select a poor outfit!
    if not qualified_unseen:
        pool_exhausted = True
        if below_floor_withheld > 0:
            exhaustion_message = (
                "No remaining unseen outfits meet the quality safeguard floor "
                f"({round(quality_floor * 100)}%; "
                f"{below_floor_withheld} lower-scoring "
                f"combination{'s' if below_floor_withheld != 1 else ''} withheld). "
                "Unlock a piece, reset viewed history, or browse all ranked alternatives below."
            )
        elif len(eligible_outfits) == 1:
            exhaustion_message = (
                "Only 1 valid outfit matches your current locks and available wardrobe."
            )
        else:
            exhaustion_message = (
                f"You have viewed all {len(eligible_outfits)} qualifying outfits for this "
                "configuration. "
                "Reset viewed history, unlock a piece, or add garments for new combinations."
            )
        return {
            "outfit": None,
            "alternatives": [],
            "occasion": occasion,
            "occasion_label": occasion_label,
            "weather": clean_weather,
            "weather_note": _build_controlled_weather_note(clean_weather, eligible_items, None),
            "selection_policy_label": (
                "Studio v2 Controlled Regeneration (WARDIQ M3/M4 scores untouched)"
            ),
            "why_this_outfit": None,
            "pool_exhausted": True,
            "exhaustion_message": exhaustion_message,
            "quality_floor": round(quality_floor, 4),
            "below_floor_withheld_count": below_floor_withheld,
            "blocking_constraint": None,
            "relaxation_options": [
                "Reset viewed history",
                "Unlock one or more pieces",
                "Browse ranked alternatives",
            ],
            "locked_item_ids": locked,
            "excluded_item_ids": sorted(excluded),
            "candidate_pool_meta": {
                "available_items": len(eligible_items),
                "eligible_candidates": len(eligible_outfits),
                "pool_cap": 250,
                "is_pool_capped": is_capped,
            },
        }

    # Among strictly qualified unseen outfits, prefer changing an unlocked top/bottom or dress
    # (footwear may be reused),
    # then other unlocked non-bag core pieces, avoiding bag-only swaps while core alternatives
    # exist.
    if current_outfit is not None:
        current_body_ids = {p.id for p in current_outfit.pieces if p.category in BODY_CORE_ROLES}
        body_core_changed = [
            o
            for o in qualified_unseen
            if ({p.id for p in o.pieces if p.category in BODY_CORE_ROLES} - locked_set)
            != (current_body_ids - locked_set)
        ]
        any_core_changed = [
            o
            for o in qualified_unseen
            if ({p.id for p in o.pieces if p.category in CORE_ROLES} - locked_set)
            != (current_core_ids - locked_set)
        ]
        candidate_tier = body_core_changed or any_core_changed or qualified_unseen
    else:
        candidate_tier = qualified_unseen

    def _selection_key(o: RankedOutfitResponse) -> tuple[float, int, int, int, str]:
        unlocked_pieces = [p for p in o.pieces if p.id not in locked_set]
        core_pieces = [p for p in unlocked_pieces if p.category in CORE_ROLES]
        avg_exp = (
            sum(exposure_counts.get(p.id, 0) for p in unlocked_pieces) / len(unlocked_pieces)
            if unlocked_pieces
            else 0.0
        )
        core_overlap = 0.0
        if current_core_ids and core_pieces:
            c_ids = {p.id for p in core_pieces}
            prev_unlocked_core = current_core_ids - locked_set
            union = c_ids | prev_unlocked_core
            core_overlap = (len(c_ids & prev_unlocked_core) / len(union)) if union else 0.0

        recent_wear_pen = 0.12 if o.outfit_id in recent_worn else 0.0
        avoided_pen = 0.06 * sum(
            1 for p in o.pieces if p.dominant_color_name.lower() in avoided_lower
        )
        w_ratio, w_matched, w_mismatched = _outfit_weather_stats(o, items_by_id, clean_weather)
        weather_bonus = (STUDIO_WEATHER_BONUS * w_ratio) if w_ratio is not None else 0.0

        # Studio display policy: untouched ML score + weather bonus - overlap/exposure/recent-wear
        # penalties
        policy_score = (
            float(o.scores.final)
            + weather_bonus
            - (0.12 * core_overlap)
            - (0.04 * min(avg_exp, 3.0))
            - recent_wear_pen
            - avoided_pen
        )
        return (-policy_score, -w_matched, w_mismatched, o.rank, o.outfit_id)

    ordered = sorted(candidate_tier, key=_selection_key)
    picked = ordered[0]
    alternatives = ordered[1 : 1 + limit_alternatives]
    picked_weather_ratio, _, _ = _outfit_weather_stats(picked, items_by_id, clean_weather)
    weather_note = _build_controlled_weather_note(
        clean_weather, eligible_items, picked_weather_ratio
    )

    why_parts = [
        f"WARDIQ Model Rank #{picked.model_rank or picked.rank} "
        f"({round(picked.scores.final * 100)}% final · "
        f"{round(picked.scores.compatibility * 100)}% compatibility)"
    ]
    if locked:
        why_parts.append(f"keeps {len(locked)} locked piece{'s' if len(locked) != 1 else ''}")
    if current_core_ids and (
        {p.id for p in picked.pieces if p.category in CORE_ROLES} - locked_set
    ) != (current_core_ids - locked_set):
        why_parts.append("changes unlocked core garments")
    if clean_weather:
        if picked_weather_ratio is not None:
            why_parts.append(
                f"{round(picked_weather_ratio * 100)}% {clean_weather} weather tag match"
            )
        else:
            why_parts.append(f"{clean_weather} weather: no tag evidence")
    if picked.scores.context is not None:
        why_parts.append(f"{occasion_label} context {round(picked.scores.context * 100)}%")
    else:
        why_parts.append("occasion context: no evidence")
    if picked.scores.preference is not None:
        why_parts.append(f"preference {round(picked.scores.preference * 100)}%")

    return {
        "outfit": picked,
        "alternatives": alternatives,
        "occasion": occasion,
        "occasion_label": occasion_label,
        "weather": clean_weather,
        "weather_note": weather_note,
        "selection_policy_label": (
            "Studio v2 Quality-Safeguarded Diversity (WARDIQ M3/M4 scores untouched)"
        ),
        "why_this_outfit": " · ".join(why_parts) + ".",
        "pool_exhausted": pool_exhausted,
        "exhaustion_message": exhaustion_message,
        "quality_floor": round(quality_floor, 4),
        "below_floor_withheld_count": below_floor_withheld,
        "blocking_constraint": None,
        "relaxation_options": ["Unlock pieces", "Clear exclusions"] if (locked or excluded) else [],
        "locked_item_ids": locked,
        "excluded_item_ids": sorted(excluded),
        "candidate_pool_meta": {
            "available_items": len(eligible_items),
            "eligible_candidates": len(eligible_outfits),
            "pool_cap": 250,
            "is_pool_capped": is_capped,
        },
    }


def replace_single_piece(
    *,
    adapter: WardiqPipelineAdapter,
    user_id: str,
    items: list[dict[str, Any]],
    occasion: str,
    feedback_events: list[dict[str, Any]],
    saved_outfit_map: dict[str, str],
    outfit_item_ids: list[str],
    replace_item_id: str,
    locked_item_ids: list[str] | None = None,
    excluded_item_ids: list[str] | None = None,
    weather: str | None = None,
    max_alternatives: int = 3,
) -> dict[str, Any]:
    """Keep all other items unchanged and rank up to 3 valid same-role replacements via WARDIQ
    M3/M4.

    Enforces ALL hard constraints on EVERY current outfit piece and replacement candidate:
    ownership, availability, locks (never silently unlocks), exclusions, no duplicates,
    non-deleted wardrobe membership, and structural template validity.
    """
    from wardiq.compatibility.candidate_generator import (
        CandidateItem,
        evaluate_candidate_combination,
    )

    clean_weather = _clean_weather(weather)
    items_by_id = {it["id"]: it for it in items}
    locked = list(dict.fromkeys(locked_item_ids or []))
    locked_set = set(locked)
    excluded = set(excluded_item_ids or [])

    def _conflict(msg: str, role: str | None = None) -> dict[str, Any]:
        return {
            "status": "conflict",
            "replace_item_id": replace_item_id,
            "role": role,
            "weather": clean_weather,
            "weather_note": None,
            "alternatives": [],
            "blocking_constraint": msg,
            "message": msg,
        }

    # 1. Duplicate IDs in current outfit
    if len(outfit_item_ids) != len(set(outfit_item_ids)):
        return _conflict("Current outfit contains duplicate garment IDs and cannot be modified.")

    # 2. Target must be part of the current outfit and owned by user
    if replace_item_id not in outfit_item_ids:
        return _conflict("The garment selected for replacement is not part of the current outfit.")
    if replace_item_id not in items_by_id:
        return _conflict(
            "The selected garment was not found in your wardrobe (it may have been deleted)."
        )

    orig_item = items_by_id[replace_item_id]
    target_role = orig_item["category"]

    # 3. NEVER silently unlock a locked target piece!
    if replace_item_id in locked_set:
        return _conflict(
            f"Cannot replace '{orig_item['name']}' because it is locked. Unlock it first to "
            "choose a replacement.",
            role=target_role,
        )

    # 4. Validate every locked piece (ownership, availability, not excluded, present in kept pieces)
    keep_ids = [iid for iid in outfit_item_ids if iid != replace_item_id]
    keep_set = set(keep_ids)
    for lid in locked:
        if lid not in items_by_id:
            return _conflict(
                f"Locked garment '{lid}' was not found in your wardrobe.", role=target_role
            )
        l_item = items_by_id[lid]
        if l_item.get("availability", "available") != "available":
            return _conflict(
                f"Locked garment '{l_item['name']}' is currently marked "
                f"{l_item.get('availability')}.",
                role=target_role,
            )
        if lid in excluded:
            return _conflict(
                f"Conflict: locked garment '{l_item['name']}' is also excluded for this session.",
                role=target_role,
            )
        if lid not in keep_set:
            return _conflict(
                f"Locked garment '{l_item['name']}' is missing from the current outfit. "
                "Regenerate with active locks first.",
                role=target_role,
            )

    # 5. Validate EVERY kept garment in the current outfit (ownership/deleted, availability,
    # exclusions)
    for kid in keep_ids:
        if kid not in items_by_id:
            return _conflict(
                "One or more garments in this outfit were deleted from your wardrobe. Regenerate "
                "a fresh outfit first.",
                role=target_role,
            )
        k_item = items_by_id[kid]
        if k_item.get("availability", "available") != "available":
            return _conflict(
                f"Cannot keep '{k_item['name']}' because it is currently marked "
                f"{k_item.get('availability')}. "
                "Generate a new outfit or mark it Available first.",
                role=target_role,
            )
        if kid in excluded:
            return _conflict(
                f"Cannot keep '{k_item['name']}' because it is excluded for this session. "
                "Generate a new outfit or clear exclusions first.",
                role=target_role,
            )

    # 6. Candidate replacements: same structural role, available, not excluded, not original piece,
    # not already kept
    same_role_candidates = [
        it
        for it in items
        if it["category"] == target_role
        and it["id"] != replace_item_id
        and it["id"] not in keep_set
        and it["id"] not in excluded
        and it.get("availability", "available") == "available"
    ]

    if not same_role_candidates:
        role_label = CATEGORY_LABELS.get(target_role, target_role)
        return {
            "status": "no_alternatives",
            "replace_item_id": replace_item_id,
            "role": target_role,
            "weather": clean_weather,
            "weather_note": None,
            "alternatives": [],
            "blocking_constraint": None,
            "message": (
                f"No other available {role_label} exists in your wardrobe to replace "
                f"'{orig_item['name']}'. "
                "Clear exclusions, check Laundry items, or upload another garment in this category."
            ),
        }

    # Build a focused subset: kept items + candidate replacements (guarantees candidate generator
    # never drops them!)
    focused_items = [items_by_id[iid] for iid in keep_ids] + same_role_candidates
    rec = adapter.recommend(
        user_id=user_id,
        items=focused_items,
        occasion=occasion,
        feedback_events=feedback_events,
        saved_outfit_map=saved_outfit_map,
        limit=50,
        view_mode="model_rank",
    )

    # Keep ONLY outfits whose piece set equals keep_set ∪ {one replacement}
    cand_lookup = {
        it["id"]: CandidateItem(
            item_id=it["id"],
            common_category=it["category"],
            mapping_status="direct",
            source_category_id=it["category"],
            source_label=it["name"],
            target_split="inference",
        )
        for it in focused_items
    }

    scored_swaps: list[tuple[tuple[float, int, int, str], dict[str, Any]]] = []
    tagged_alt_count = 0
    matched_alt_count = 0
    for o in rec.outfits:
        piece_ids = {p.id for p in o.pieces}
        if (
            len(piece_ids) == len(keep_set) + 1
            and keep_set.issubset(piece_ids)
            and locked_set.issubset(piece_ids)
        ):
            rep_id = next(iter(piece_ids - keep_set))
            if rep_id != replace_item_id and rep_id in items_by_id and rep_id not in excluded:
                rep_item = items_by_id[rep_id]
                if (
                    rep_item["category"] != target_role
                    or rep_item.get("availability", "available") != "available"
                ):
                    continue
                struct_check = evaluate_candidate_combination(
                    list(piece_ids), cand_lookup, adapter.candidate_rules
                )
                if not struct_check.structurally_valid:
                    continue

                rep_tags = [str(t) for t in (rep_item.get("season_tags") or [])]
                weather_bonus = 0.0
                weather_tier = 1
                weather_suffix = ""
                if clean_weather:
                    if rep_tags:
                        tagged_alt_count += 1
                        if clean_weather in rep_tags:
                            matched_alt_count += 1
                            weather_bonus = STUDIO_WEATHER_BONUS
                            weather_tier = 0
                            weather_suffix = f" · matches {clean_weather} weather tag"
                        else:
                            weather_tier = 2
                            tags_txt = ", ".join(rep_tags)
                            weather_suffix = f" · tagged {tags_txt} (not {clean_weather})"
                    else:
                        weather_suffix = " · no weather tag evidence"

                policy_score = float(o.scores.final) + weather_bonus
                sort_key = (-policy_score, weather_tier, o.rank, o.outfit_id)
                scored_swaps.append(
                    (
                        sort_key,
                        {
                            "replacement_item_id": rep_id,
                            "replacement_item_name": rep_item["name"],
                            "replacement_color_name": rep_item["dominant_color_name"],
                            "replacement_subcategory": rep_item.get("subcategory"),
                            "outfit": o,
                            "reason": (
                                f"Replaces {orig_item['name']} with {rep_item['name']} "
                                f"({rep_item['dominant_color_name']}) · "
                                f"{round(o.scores.final * 100)}% final "
                                f"({round(o.scores.compatibility * 100)}% compatibility)"
                                f"{weather_suffix}."
                            ),
                        },
                    )
                )

    scored_swaps.sort(key=lambda pair: pair[0])
    valid_swaps = [entry for _, entry in scored_swaps[:max_alternatives]]

    weather_note: str | None = None
    if clean_weather:
        if tagged_alt_count == 0:
            weather_note = (
                f"Weather set to {clean_weather.title()}, but none of these replacement garments "
                "have season tags yet — no weather evidence available (WARDIQ ML scores untouched)."
            )
        else:
            weather_note = (
                f"Studio weather preference ({clean_weather.title()}): "
                f"{matched_alt_count} matching option{'s' if matched_alt_count != 1 else ''} "
                f"across {tagged_alt_count} tagged replacement"
                f"{'s' if tagged_alt_count != 1 else ''} (WARDIQ ML scores untouched)."
            )

    if not valid_swaps:
        return {
            "status": "no_alternatives",
            "replace_item_id": replace_item_id,
            "role": target_role,
            "weather": clean_weather,
            "weather_note": weather_note,
            "alternatives": [],
            "blocking_constraint": None,
            "message": (
                "No valid replacement outfit could be formed while keeping all other garments "
                "fixed."
            ),
        }

    return {
        "status": "ok",
        "replace_item_id": replace_item_id,
        "role": target_role,
        "weather": clean_weather,
        "weather_note": weather_note,
        "alternatives": valid_swaps,
        "blocking_constraint": None,
        "message": (
            f"Found {len(valid_swaps)} valid same-role replacement"
            f"{'s' if len(valid_swaps) != 1 else ''}."
        ),
    }
