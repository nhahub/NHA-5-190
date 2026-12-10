"""Studio v2 Realistic, Constraint-Based Trip Planning Policy.

Operates strictly at the Studio layer on top of untouched WARDIQ M3/M4 candidate
generation and scoring (`WardiqPipelineAdapter`). Never modifies core ML weights
or scores, never invents garments, and never silently violates hard constraints.

Planning rules are explicitly disclosed as configurable Studio planning assumptions
(not medical or hygiene rules):
- Tops & one-piece dresses: 1 wear per wash cycle by default (0 reuse without laundry,
  unless the user explicitly enables `allow_top_reuse`).
- Bottoms, footwear, outerwear, and bags: configurable per-cycle reuse limits
  differentiated between Balanced (default) and Light packing modes.
- Laundry availability: resets wear counters cleanly after `laundry_after_day`.
- Bag-only swaps never count as distinct core outfits when core alternatives exist.
- Insufficient wardrobes are reported honestly as `incomplete` / `empty` / `conflict`
  with exact missing counts and explicit relaxation options.
"""

from __future__ import annotations

import hashlib
from typing import Any

from app.pipeline_adapter import OCCASION_LABELS, WardiqPipelineAdapter
from app.schemas import GarmentItem, RankedOutfitResponse, TripDayPlan, TripPlanResponse
from app.v2_candidate_coverage import TEMPLATE_ACTIVE_CATEGORIES

STUDIO_TRIP_WEATHER_BONUS = 0.14
BODY_TOP_CATEGORIES = frozenset({"top", "one_piece"})
CORE_NON_BAG_CATEGORIES = frozenset({"top", "bottom", "one_piece", "footwear", "outerwear"})

# Explicit per-wash-cycle wear caps (planning assumptions, not medical/hygiene claims)
PACKING_MODE_CAPS: dict[str, dict[str, int]] = {
    "balanced": {
        "top": 1,
        "one_piece": 1,
        "bottom": 2,
        "footwear": 3,
        "outerwear": 4,
        "bag": 5,
    },
    "light": {
        "top": 1,
        "one_piece": 1,
        "bottom": 3,
        "footwear": 5,
        "outerwear": 6,
        "bag": 7,
    },
}


def _core_signature(outfit: RankedOutfitResponse) -> tuple[str, ...]:
    """Canonical signature over non-bag core garments so bag-only swaps are detected."""
    return tuple(sorted(p.id for p in outfit.pieces if p.category in CORE_NON_BAG_CATEGORIES))


def _weather_match_ratio(
    outfit: RankedOutfitResponse,
    item_by_id: dict[str, dict[str, Any]],
    weather: str | None,
) -> float | None:
    if not weather:
        return None
    tagged = [
        item_by_id[p.id]
        for p in outfit.pieces
        if p.id in item_by_id and item_by_id[p.id].get("season_tags")
    ]
    if not tagged:
        return None
    return sum(1 for it in tagged if weather in (it.get("season_tags") or [])) / len(tagged)


def _deterministic_jitter(seed: int, day_num: int, outfit_id: str) -> float:
    """Deterministic [0, 1] tie-break signal for controlled alternative trip regeneration."""
    digest = hashlib.sha256(f"{seed}:{day_num}:{outfit_id}".encode()).digest()
    return int.from_bytes(digest[:4], "big") / float(0xFFFFFFFF)


def _compute_plan_signature(daily_plan: list[TripDayPlan]) -> str:
    payload = "|".join(f"{d.day}:{d.outfit.outfit_id}" for d in daily_plan)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]


def plan_realistic_trip(
    *,
    adapter: WardiqPipelineAdapter,
    user_id: str,
    items: list[dict[str, Any]],
    days: int,
    occasions: list[str],
    feedback_events: list[dict[str, Any]],
    saved_outfit_map: dict[str, str] | None = None,
    weather: str | None = None,
    packing_mode: str = "balanced",
    laundry_available: bool = False,
    laundry_after_day: int | None = None,
    allow_top_reuse: bool = False,
    must_pack_item_ids: list[str] | None = None,
    excluded_item_ids: list[str] | None = None,
    avoided_colors: list[str] | None = None,
    plan_seed: int = 0,
    avoid_plan_signature: str | None = None,
) -> TripPlanResponse:
    """Plan a realistic multi-day trip schedule and packing list using Studio policy rules."""
    mode = packing_mode if packing_mode in PACKING_MODE_CAPS else "balanced"
    valid_occs = [o for o in occasions if o in OCCASION_LABELS] or ["smart_casual"]
    clean_weather = weather.strip().lower() if weather and weather.strip() else None
    must_pack = list(dict.fromkeys(must_pack_item_ids or []))
    excluded_list = list(dict.fromkeys(excluded_item_ids or []))
    excluded_set = set(excluded_list)
    avoided_lower = {c.strip().lower() for c in (avoided_colors or []) if c.strip()}

    effective_laundry_day: int | None = None
    if laundry_available and days >= 2:
        if laundry_after_day is not None:
            effective_laundry_day = max(1, min(days - 1, int(laundry_after_day)))
        else:
            effective_laundry_day = max(1, days // 2)

    caps = dict(PACKING_MODE_CAPS[mode])
    if allow_top_reuse:
        caps["top"] = 2
        caps["one_piece"] = 2

    assumptions = [
        (
            "Planning assumptions (not medical/hygiene rules): "
            f"{mode.title()} packing allows up to {caps['top']} wear(s) per top/dress, "
            f"{caps['bottom']} per bottom, {caps['footwear']} per footwear, "
            f"{caps['outerwear']} per outerwear, and {caps['bag']} per bag per wash cycle."
        ),
        (
            f"Laundry scheduled after Day {effective_laundry_day}: garments worn in Days "
            f"1–{effective_laundry_day} are eligible again from Day {effective_laundry_day + 1}."
            if effective_laundry_day is not None
            else "No mid-trip laundry scheduled: tops/dresses are not reused by default."
        ),
        "Original WARDIQ M3/M4 outfit compatibility scores are preserved untouched.",
    ]

    all_items_by_id = {it["id"]: it for it in items}

    def _error_response(
        *,
        status: str,
        coverage_note: str,
        missing_note: str,
        missing_reqs: list[str],
        relaxations: list[dict[str, str]],
    ) -> TripPlanResponse:
        return TripPlanResponse(
            days=days,
            weather=clean_weather,
            packing_items=[],
            daily_plan=[],
            total_packing_items=0,
            total_outfits_planned=0,
            reuse_ratio=0.0,
            coverage_note=coverage_note,
            missing_note=missing_note,
            status=status,
            packing_mode=mode,
            laundry_available=bool(effective_laundry_day is not None),
            laundry_after_day=effective_laundry_day,
            allow_top_reuse=allow_top_reuse,
            must_pack_item_ids=must_pack,
            excluded_item_ids=excluded_list,
            uncovered_days=list(range(1, days + 1)),
            missing_requirements=missing_reqs,
            unavoidable_reuse_notes=[],
            relaxation_options=relaxations,
            garment_usage=[],
            planning_assumptions=assumptions,
            diversity_metrics={
                "unique_outfits": 0,
                "unique_core_outfits": 0,
                "exact_outfit_repeats": 0,
                "top_dress_reuses": 0,
                "consecutive_top_repeats": 0,
                "bag_only_swaps": 0,
                "avg_compatibility": None,
                "weather_match_ratio": None,
            },
            plan_signature="",
            weather_note=None,
            plan_seed=plan_seed,
        )

    # 1. Hard-constraint validation on must-pack garments (NEVER silently drop must-pack!)
    for mpid in must_pack:
        if mpid not in all_items_by_id:
            return _error_response(
                status="conflict",
                coverage_note="Must-pack garment could not be found in your wardrobe.",
                missing_note=f"Must-pack item '{mpid}' does not exist or was deleted.",
                missing_reqs=[f"Remove deleted or unknown must-pack item '{mpid}'."],
                relaxations=[{"action": "clear_must_pack", "label": "Clear must-pack selection"}],
            )
        mp_item = all_items_by_id[mpid]
        if mp_item.get("availability", "available") != "available":
            return _error_response(
                status="conflict",
                coverage_note=(
                    f"Cannot pack '{mp_item['name']}' because it is marked "
                    f"{mp_item.get('availability')}."
                ),
                missing_note=(
                    "Unavailable or laundry garments are excluded from trip plans. "
                    "Mark it Available in Wardrobe or remove it from must-pack."
                ),
                missing_reqs=[f"'{mp_item['name']}' is currently {mp_item.get('availability')}."],
                relaxations=[{"action": "clear_must_pack", "label": "Clear must-pack selection"}],
            )
        if mpid in excluded_set:
            return _error_response(
                status="conflict",
                coverage_note=(f"Conflict: '{mp_item['name']}' is both must-pack and excluded."),
                missing_note="Remove the item from either must-pack or exclusions.",
                missing_reqs=[f"'{mp_item['name']}' cannot be both required and excluded."],
                relaxations=[
                    {"action": "clear_exclusions", "label": "Clear excluded garments"},
                    {"action": "clear_must_pack", "label": "Clear must-pack selection"},
                ],
            )
        if mp_item["category"] not in TEMPLATE_ACTIVE_CATEGORIES:
            return _error_response(
                status="conflict",
                coverage_note=(
                    f"Cannot require '{mp_item['name']}' ({mp_item['category']}) in outfit "
                    "scheduling."
                ),
                missing_note=(
                    "WARDIQ outfit templates only schedule Top, Bottom, One-Piece, Footwear, "
                    "Outerwear, and Bag categories."
                ),
                missing_reqs=[f"'{mp_item['name']}' is outside WARDIQ outfit templates."],
                relaxations=[{"action": "clear_must_pack", "label": "Clear must-pack selection"}],
            )

    # 2. Eligible inventory strictly excludes laundry/unavailable/excluded pieces
    eligible_items = [
        it
        for it in items
        if it.get("availability", "available") == "available" and it["id"] not in excluded_set
    ]
    item_by_id = {it["id"]: it for it in eligible_items}

    # Weather note (honest missing-evidence handling)
    tagged_count = sum(1 for it in eligible_items if it.get("season_tags"))
    weather_note: str | None = None
    if clean_weather:
        if tagged_count == 0:
            weather_note = (
                f"Weather set to {clean_weather.title()}, but none of your eligible garments "
                "have season tags yet — no weather evidence available (WARDIQ ML scores untouched)."
            )
        else:
            weather_note = (
                f"Prioritizing garments tagged for {clean_weather.title()} weather "
                f"({tagged_count}/{len(eligible_items)} eligible items tagged; "
                "WARDIQ ML scores untouched)."
            )

    # 3. Build bounded fair candidate pools per occasion (+ anchored pools for must-pack items!)
    pools: dict[str, list[RankedOutfitResponse]] = {}
    for occ in dict.fromkeys(valid_occs):
        rec = adapter.recommend(
            user_id=user_id,
            items=eligible_items,
            occasion=occ,
            feedback_events=feedback_events,
            saved_outfit_map=saved_outfit_map,
            limit=250,
            view_mode="model_rank",
            include_gap=False,
        )
        merged: dict[str, RankedOutfitResponse] = {o.outfit_id: o for o in rec.outfits}
        for mpid in must_pack:
            anc = adapter.recommend(
                user_id=user_id,
                items=eligible_items,
                occasion=occ,
                feedback_events=feedback_events,
                saved_outfit_map=saved_outfit_map,
                limit=60,
                view_mode="model_rank",
                anchor_item_id=mpid,
                include_gap=False,
            )
            for o in anc.outfits:
                merged.setdefault(o.outfit_id, o)
        pools[occ] = sorted(merged.values(), key=lambda o: (o.rank, o.outfit_id))

    # Verify every must-pack item appears in at least one valid outfit across the trip
    all_pool_piece_ids = {p.id for pool in pools.values() for o in pool for p in o.pieces}
    unreachable_mp = [mpid for mpid in must_pack if mpid not in all_pool_piece_ids]
    if unreachable_mp:
        names = ", ".join(item_by_id[m]["name"] for m in unreachable_mp if m in item_by_id)
        return _error_response(
            status="conflict",
            coverage_note=f"Must-pack garment(s) cannot form any valid outfit: {names}.",
            missing_note=(
                "Ensure your available wardrobe contains complementary garments "
                "(e.g. Footwear + Top & Bottom, or One-Piece + Footwear)."
            ),
            missing_reqs=[f"No valid outfit includes must-pack garment(s): {names}."],
            relaxations=[
                {"action": "clear_must_pack", "label": "Clear must-pack selection"},
                {"action": "clear_exclusions", "label": "Clear excluded garments"},
            ],
        )

    def _run_schedule(
        attempt_seed: int,
    ) -> tuple[
        list[TripDayPlan],
        list[int],
        dict[str, list[int]],
        set[str],
        int,
    ]:
        cycle_wears: dict[int, dict[str, int]] = {0: {}, 1: {}}
        total_wears: dict[str, int] = {}
        days_worn_map: dict[str, list[int]] = {}
        packed_ids: set[str] = set()
        used_outfit_ids: set[str] = set()
        used_core_sigs: set[tuple[str, ...]] = set()
        remaining_mp: set[str] = set(must_pack)
        daily_plan_local: list[TripDayPlan] = []
        uncovered_local: list[int] = []
        bag_only_swaps = 0
        prev_day_piece_ids: set[str] = set()
        prev_day_top_ids: set[str] = set()

        for day_idx in range(days):
            day_num = day_idx + 1
            day_occ = valid_occs[day_idx % len(valid_occs)]
            cycle = (
                1 if (effective_laundry_day is not None and day_num > effective_laundry_day) else 0
            )
            c_wears = cycle_wears[cycle]
            pool = pools.get(day_occ) or []

            # Hard cap filter: every garment in outfit must remain within its per-cycle wear cap
            within_caps = [
                o
                for o in pool
                if all(c_wears.get(p.id, 0) < caps.get(p.category, 5) for p in o.pieces)
            ]
            if not within_caps:
                uncovered_local.append(day_num)
                continue

            # Must-pack feasibility guard: when remaining_days <= remaining_mp, prioritize
            # outfits containing at least one unscheduled must-pack garment!
            remaining_days = days - day_idx
            cand_pool = within_caps
            if remaining_mp and remaining_days <= len(remaining_mp):
                mp_covering = [o for o in cand_pool if ({p.id for p in o.pieces} & remaining_mp)]
                if mp_covering:
                    cand_pool = mp_covering

            # Prefer outfits with genuinely fresh core (non-bag) combinations!
            fresh_core = [o for o in cand_pool if _core_signature(o) not in used_core_sigs]
            if fresh_core:
                cand_pool = fresh_core
            else:
                unused_exact = [o for o in cand_pool if o.outfit_id not in used_outfit_ids]
                if unused_exact:
                    cand_pool = unused_exact

            # Avoid consecutive-day reuse of the same top/dress when alternatives exist
            if prev_day_top_ids:
                non_consec_top = [
                    o
                    for o in cand_pool
                    if not (
                        {p.id for p in o.pieces if p.category in BODY_TOP_CATEGORIES}
                        & prev_day_top_ids
                    )
                ]
                if non_consec_top:
                    cand_pool = non_consec_top

            def _score_candidate(o: RankedOutfitResponse) -> tuple[float, int, str]:
                pids = {p.id for p in o.pieces}
                w_ratio = _weather_match_ratio(o, item_by_id, clean_weather)
                w_bonus = (STUDIO_TRIP_WEATHER_BONUS * w_ratio) if w_ratio is not None else 0.0
                mp_hits = len(pids & remaining_mp)
                mp_bonus = 0.35 * mp_hits
                avoided_pen = 0.06 * sum(
                    1 for p in o.pieces if p.dominant_color_name.lower() in avoided_lower
                )

                non_top_ids = {p.id for p in o.pieces if p.category not in BODY_TOP_CATEGORIES}
                new_non_top = len(non_top_ids - packed_ids)
                prev_core_overlap = len(
                    {p.id for p in o.pieces if p.category in CORE_NON_BAG_CATEGORIES}
                    & prev_day_piece_ids
                )
                reuse_load = sum(total_wears.get(p.id, 0) for p in o.pieces)

                if mode == "light":
                    # Light mode: minimize non-top luggage (never penalizing fresh tops)
                    pack_term = -0.055 * new_non_top - 0.06 * prev_core_overlap
                else:
                    # Balanced mode: prioritize compatibility + daily variety over minimal luggage
                    pack_term = -0.012 * new_non_top - 0.09 * prev_core_overlap - 0.025 * reuse_load

                jitter = (
                    0.055 * _deterministic_jitter(attempt_seed, day_num, o.outfit_id)
                    if attempt_seed > 0
                    else 0.0
                )
                obj = float(o.scores.final) + w_bonus + mp_bonus + pack_term - avoided_pen + jitter
                return (-obj, o.rank, o.outfit_id)

            chosen = min(cand_pool, key=_score_candidate)
            chosen_core = _core_signature(chosen)
            if chosen_core in used_core_sigs and chosen.outfit_id not in used_outfit_ids:
                bag_only_swaps += 1

            used_outfit_ids.add(chosen.outfit_id)
            used_core_sigs.add(chosen_core)
            prev_day_piece_ids = {
                p.id for p in chosen.pieces if p.category in CORE_NON_BAG_CATEGORIES
            }
            prev_day_top_ids = {p.id for p in chosen.pieces if p.category in BODY_TOP_CATEGORIES}
            for p in chosen.pieces:
                packed_ids.add(p.id)
                c_wears[p.id] = c_wears.get(p.id, 0) + 1
                total_wears[p.id] = total_wears.get(p.id, 0) + 1
                days_worn_map.setdefault(p.id, []).append(day_num)
                remaining_mp.discard(p.id)

            daily_plan_local.append(
                TripDayPlan(
                    day=day_num,
                    occasion=day_occ,
                    occasion_label=OCCASION_LABELS.get(day_occ, day_occ),
                    outfit=chosen,
                )
            )
        return daily_plan_local, uncovered_local, days_worn_map, remaining_mp, bag_only_swaps

    # Attempt scheduling; if avoid_plan_signature matches, try up to 4 alternate seeds for variety
    chosen_seed = max(0, int(plan_seed))
    daily_plan, uncovered_days, days_worn_map, unplaced_mp, bag_only_swaps = _run_schedule(
        chosen_seed
    )
    sig = _compute_plan_signature(daily_plan)
    if avoid_plan_signature and sig == avoid_plan_signature and daily_plan:
        for alt_offset in range(1, 5):
            cand_seed = chosen_seed + alt_offset
            alt_plan, alt_uncov, alt_usage, alt_unplaced, alt_bag = _run_schedule(cand_seed)
            alt_sig = _compute_plan_signature(alt_plan)
            if (
                alt_sig != avoid_plan_signature
                and len(alt_plan) >= len(daily_plan)
                and len(alt_unplaced) <= len(unplaced_mp)
            ):
                chosen_seed = cand_seed
                daily_plan, uncovered_days, days_worn_map, unplaced_mp, bag_only_swaps = (
                    alt_plan,
                    alt_uncov,
                    alt_usage,
                    alt_unplaced,
                    alt_bag,
                )
                sig = alt_sig
                break

    # 4. Build deduplicated packing list & garment-to-day usage
    category_order = {
        "outerwear": 0,
        "one_piece": 1,
        "top": 2,
        "bottom": 3,
        "footwear": 4,
        "bag": 5,
    }
    packed_ids = set(days_worn_map.keys())
    packing_items = [GarmentItem(**item_by_id[pid]) for pid in packed_ids if pid in item_by_id]
    packing_items.sort(key=lambda it: (category_order.get(it.category, 9), it.name.lower()))

    garment_usage = []
    for it in packing_items:
        d_list = days_worn_map.get(it.id, [])
        reused_post_laundry = bool(
            effective_laundry_day is not None
            and any(d <= effective_laundry_day for d in d_list)
            and any(d > effective_laundry_day for d in d_list)
        )
        garment_usage.append(
            {
                "item_id": it.id,
                "name": it.name,
                "category": it.category,
                "wear_count": len(d_list),
                "days_worn": d_list,
                "reused_after_laundry": reused_post_laundry,
            }
        )

    # 5. Compute honest diversity & reuse metrics
    unique_outfits = len({d.outfit.outfit_id for d in daily_plan})
    unique_core_outfits = len({_core_signature(d.outfit) for d in daily_plan})
    exact_repeats = max(0, len(daily_plan) - unique_outfits)
    top_dress_reuses = sum(
        max(0, len(days_worn_map.get(it.id, [])) - 1)
        for it in packing_items
        if it.category in BODY_TOP_CATEGORIES
    )
    consec_top_repeats = 0
    for i in range(1, len(daily_plan)):
        prev_tops = {
            p.id for p in daily_plan[i - 1].outfit.pieces if p.category in BODY_TOP_CATEGORIES
        }
        curr_tops = {p.id for p in daily_plan[i].outfit.pieces if p.category in BODY_TOP_CATEGORIES}
        if prev_tops & curr_tops:
            consec_top_repeats += 1

    avg_compat = (
        round(sum(float(d.outfit.scores.compatibility) for d in daily_plan) / len(daily_plan), 4)
        if daily_plan
        else None
    )
    w_ratios = [
        r
        for d in daily_plan
        if (r := _weather_match_ratio(d.outfit, item_by_id, clean_weather)) is not None
    ]
    avg_weather = round(sum(w_ratios) / len(w_ratios), 4) if w_ratios else None

    total_piece_slots = sum(len(d.outfit.pieces) for d in daily_plan)
    reuse_ratio = round(total_piece_slots / len(packing_items), 2) if packing_items else 0.0

    # 6. Honest status, missing requirements, unavoidable reuse notes & relaxation options
    missing_reqs: list[str] = []
    unavoidable_notes: list[str] = []
    relaxations: list[dict[str, str]] = []

    if unplaced_mp:
        names = ", ".join(item_by_id[m]["name"] for m in unplaced_mp if m in item_by_id)
        missing_reqs.append(
            f"Could not fit all must-pack garment(s) within {days} day(s) "
            f"and reuse limits: {names}."
        )
        relaxations.append({"action": "clear_must_pack", "label": "Adjust must-pack selection"})

    if uncovered_days:
        avail_tops = sum(1 for it in eligible_items if it["category"] in BODY_TOP_CATEGORIES)
        avail_bottoms = sum(1 for it in eligible_items if it["category"] == "bottom")
        avail_shoes = sum(1 for it in eligible_items if it["category"] == "footwear")
        cycles = 2 if effective_laundry_day is not None else 1
        max_top_days = avail_tops * caps["top"] * cycles
        if max_top_days < days:
            shortfall = days - max_top_days
            missing_reqs.append(
                f"Need {shortfall} more available Top/Dress wear(s) to cover all {days} days "
                f"(you have {avail_tops} available top/dress item(s); cap is {caps['top']} wear "
                f"per wash cycle)."
            )
            if not effective_laundry_day and days >= 2:
                relaxations.append(
                    {
                        "action": "enable_laundry",
                        "label": f"Enable mid-trip laundry (after Day {max(1, days // 2)})",
                    }
                )
            if not allow_top_reuse:
                relaxations.append(
                    {
                        "action": "allow_top_reuse",
                        "label": "Allow wearing tops/dresses up to 2× per cycle",
                    }
                )
        if avail_shoes == 0:
            missing_reqs.append(
                "No available Footwear in your wardrobe (required for every outfit)."
            )
        if (
            avail_bottoms == 0
            and sum(1 for it in eligible_items if it["category"] == "one_piece") == 0
        ):
            missing_reqs.append("No available Bottoms or One-Piece Dresses in your wardrobe.")
        if avail_bottoms > 0 and avail_bottoms * caps["bottom"] * cycles < days:
            missing_reqs.append(
                f"Bottoms reached the {mode} reuse cap ({caps['bottom']} wears/cycle across "
                f"{avail_bottoms} bottom(s))."
            )
            if mode == "balanced":
                relaxations.append(
                    {
                        "action": "switch_light",
                        "label": "Switch to Light packing (higher bottom/shoe reuse)",
                    }
                )
        if excluded_list:
            relaxations.append(
                {"action": "clear_exclusions", "label": f"Clear exclusions ({len(excluded_list)})"}
            )
        if not missing_reqs:
            missing_reqs.append(
                f"Day(s) {', '.join(str(d) for d in uncovered_days)} could not be covered "
                "under current wardrobe availability and reuse constraints."
            )

    if effective_laundry_day is not None and top_dress_reuses > 0:
        unavoidable_notes.append(
            f"{top_dress_reuses} top/dress reuse(s) scheduled cleanly after Day "
            f"{effective_laundry_day} laundry."
        )
    elif allow_top_reuse and top_dress_reuses > 0:
        unavoidable_notes.append(
            f"{top_dress_reuses} top/dress reuse(s) included because top reuse was "
            "explicitly enabled."
        )
    if bag_only_swaps > 0:
        unavoidable_notes.append(
            f"{bag_only_swaps} day(s) reused a core garment combination with a different bag due "
            "to limited core alternatives."
        )

    if not daily_plan:
        status = "empty"
        coverage_note = (
            f"0 of {days} trip day(s) could be planned with your current available "
            "wardrobe and rules."
        )
        missing_note = " ".join(missing_reqs) or (
            "Upload Footwear plus either a Top & Bottom or a One-Piece / Dress first."
        )
    elif uncovered_days or unplaced_mp:
        status = "incomplete"
        coverage_note = (
            f"Limited plan: covered {len(daily_plan)} of {days} days using "
            f"{len(packing_items)} piece{'s' if len(packing_items) != 1 else ''} "
            f"({unique_core_outfits} distinct core look{'s' if unique_core_outfits != 1 else ''})."
        )
        missing_note = (
            f"Uncovered day(s): {', '.join(f'Day {d}' for d in uncovered_days)}. "
            + " ".join(missing_reqs)
        ).strip()
    else:
        status = "complete"
        coverage_note = (
            f"Pack {len(packing_items)} piece{'s' if len(packing_items) != 1 else ''} "
            f"for {days} day{'s' if days != 1 else ''} ({mode.title()} mode · "
            f"{unique_core_outfits} distinct core look{'s' if unique_core_outfits != 1 else ''}, "
            f"{reuse_ratio}× avg reuse)."
        )
        missing_note = " ".join(unavoidable_notes) if unavoidable_notes else None

    return TripPlanResponse(
        days=days,
        weather=clean_weather,
        packing_items=packing_items,
        daily_plan=daily_plan,
        total_packing_items=len(packing_items),
        total_outfits_planned=len(daily_plan),
        reuse_ratio=reuse_ratio,
        coverage_note=coverage_note,
        missing_note=missing_note,
        status=status,
        packing_mode=mode,
        laundry_available=bool(effective_laundry_day is not None),
        laundry_after_day=effective_laundry_day,
        allow_top_reuse=allow_top_reuse,
        must_pack_item_ids=must_pack,
        excluded_item_ids=excluded_list,
        uncovered_days=uncovered_days,
        missing_requirements=missing_reqs,
        unavoidable_reuse_notes=unavoidable_notes,
        relaxation_options=relaxations,
        garment_usage=garment_usage,
        planning_assumptions=assumptions,
        diversity_metrics={
            "unique_outfits": unique_outfits,
            "unique_core_outfits": unique_core_outfits,
            "exact_outfit_repeats": exact_repeats,
            "top_dress_reuses": top_dress_reuses,
            "consecutive_top_repeats": consec_top_repeats,
            "bag_only_swaps": bag_only_swaps,
            "avg_compatibility": avg_compat,
            "weather_match_ratio": avg_weather,
        },
        plan_signature=sig,
        weather_note=weather_note,
        plan_seed=chosen_seed,
    )
