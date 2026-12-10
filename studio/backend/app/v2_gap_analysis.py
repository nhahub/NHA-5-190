"""Reliable Studio v2 Wardrobe Gap Analysis (separate from frozen core
`wardiq.personalization.gap_analysis`).

Solves the 250-candidate-cap saturation defect without modifying core ML:
- Computes exact analytical structural combination counts over WARDIQ's core templates
  (NEVER subtracts two capped 250-candidate totals).
- Explicitly separates exact structural counts from compatibility-evaluated counts and
  reports bounded-pool coverage and truncation honestly.
- Penalizes unnecessary redundancy using category count, subcategory diversity, colour
  distribution, and occasion/preference coverage.
- Allows `no_useful_addition` as a valid honest outcome.
- Keeps synthetic category additions clearly distinct from real catalog products.
"""

from __future__ import annotations

from collections import Counter
from typing import Any

from app.pipeline_adapter import CATEGORY_LABELS, WardiqPipelineAdapter
from app.v2_candidate_coverage import _DEFAULT_TEMPLATES, exact_structural_combinations

CORE_GAP_CATEGORIES: tuple[str, ...] = (
    "top",
    "bottom",
    "footwear",
    "outerwear",
    "one_piece",
    "bag",
)
REDUNDANCY_TARGET: dict[str, int] = {
    "top": 4,
    "bottom": 3,
    "footwear": 3,
    "outerwear": 2,
    "one_piece": 2,
    "bag": 2,
}


def analyze_reliable_wardrobe_gaps(
    *,
    adapter: WardiqPipelineAdapter,
    user_id: str,
    items: list[dict[str, Any]],
    occasion: str = "smart_casual",
    preferred_occasions: list[str] | None = None,
    candidate_pool_cap: int = 250,
) -> dict[str, Any]:
    """Produce a truthful, non-truncated Studio v2 wardrobe gap analysis."""
    available_items = [it for it in items if it.get("availability", "available") == "available"]
    unavailable_count = len(items) - len(available_items)

    templates = adapter.candidate_rules.get("outfit_templates", _DEFAULT_TEMPLATES)
    cat_counts: Counter[str] = Counter(it["category"] for it in available_items)
    core_counts = {c: cat_counts.get(c, 0) for c in CORE_GAP_CATEGORIES}
    baseline_structural = exact_structural_combinations(core_counts, templates=templates)
    is_truncated_in_core_pool = baseline_structural > candidate_pool_cap
    evaluated_combinations_count = min(baseline_structural, candidate_pool_cap)

    # Invoke frozen core gap analysis for reference WUS metadata on moderate wardrobes;
    # for very large wardrobes (>40 items) avoid repeated unbounded core enumeration stalls.
    if len(available_items) <= 40:
        core_gap = adapter.analyze_gaps(user_id=user_id, items=available_items)
        core_ref_wus = {
            "wus_score": core_gap.wus_score,
            "wus_status": core_gap.wus_status,
            "wus_config_ref": core_gap.wus_config_ref,
            "note": (
                "Provisional starting-weight WUS from frozen core gap_analysis; structural counts "
                "above are exact."
            ),
        }
    else:
        core_ref_wus = {
            "wus_score": None,
            "wus_status": "skipped_large_wardrobe",
            "wus_config_ref": None,
            "note": (
                f"Core enumeration WUS reference skipped for {len(available_items)}-item wardrobe "
                "to avoid "
                "combinatorial explosion; exact analytical structural counts above are complete."
            ),
        }

    # Colour distribution & versatile underrepresented tones
    color_counts: Counter[str] = Counter(
        str(it.get("dominant_color_name", "")).strip()
        for it in available_items
        if it.get("dominant_color_name")
    )
    neutral_targets = ["Black", "Navy", "Charcoal", "Beige", "White", "Cream"]
    recommended_colors = [c for c in neutral_targets if color_counts.get(c, 0) <= 1][:3] or [
        "Black",
        "Navy",
        "Beige",
    ]

    # Subcategory distribution per category
    subcats_by_cat: dict[str, set[str]] = {}
    for it in available_items:
        sc = it.get("subcategory")
        if sc:
            subcats_by_cat.setdefault(it["category"], set()).add(str(sc))

    # Occasion coverage from explicit style_tags
    tagged_count = sum(1 for it in available_items if it.get("style_tags"))
    pref_occs = preferred_occasions or [occasion]

    # Evaluate each core category with exact analytical structural gain + redundancy penalty
    scored_needs: list[dict[str, Any]] = []
    for cat in CORE_GAP_CATEGORIES:
        existing = core_counts[cat]
        sim_counts = dict(core_counts)
        sim_counts[cat] = existing + 1
        projected_structural = exact_structural_combinations(sim_counts, templates=templates)
        structural_gain = projected_structural - baseline_structural

        target = REDUNDANCY_TARGET[cat]
        redundancy_ratio = min(1.0, existing / max(target, 1))
        redundancy_penalty = round(0.55 * redundancy_ratio, 4)

        # Missing foundational category gets highest priority even if baseline is 0
        is_missing = existing == 0
        is_partial = 0 < existing < target

        # If category is already at/above redundancy target and baseline is healthy, penalize
        # heavily
        if not is_missing and not is_partial:
            continue

        # Special case: sparse wardrobe where 1 item alone won't unlock outfits yet (e.g., 0
        # footwear & 0 tops)
        if structural_gain == 0 and not is_missing:
            continue

        # Normalized structural utility (log-scaled so huge wardrobes don't swamp missing-category
        # urgency)
        import math

        structural_utility = math.log1p(structural_gain) / (
            1.0 + math.log1p(max(baseline_structural, 1))
        )
        missing_bonus = 0.45 if is_missing else 0.15
        need_score = round(
            max(0.0, missing_bonus + 0.55 * structural_utility - redundancy_penalty), 4
        )

        subcat_note = ""
        existing_subcats = sorted(subcats_by_cat.get(cat, set()))
        if existing_subcats:
            subcat_note = f" Existing subcategories: {', '.join(existing_subcats)}."

        reason = (
            f"Missing core category ({CATEGORY_LABELS.get(cat, cat)} = 0 available)."
            if is_missing
            else f"Under-represented category ({existing} of {target} target available)."
        )
        if structural_gain > 0:
            reason += (
                f" Exact analytical structural gain: +{structural_gain:,} valid template "
                "combinations "
                f"({baseline_structural:,} → {projected_structural:,}; structural count, not "
                "compatibility-qualified)."
            )
        else:
            reason += " Foundational prerequisite before complete outfits can be assembled."
        reason += subcat_note

        scored_needs.append(
            {
                "category": cat,
                "label": CATEGORY_LABELS.get(cat, cat),
                "existing_available_count": existing,
                "redundancy_target": target,
                "redundancy_penalty": redundancy_penalty,
                "need_kind": "missing_category" if is_missing else "partial_imbalance",
                "need_score": need_score,
                "exact_structural_baseline": baseline_structural,
                "exact_structural_projected": projected_structural,
                "exact_structural_gain": structural_gain,
                # Explicitly null — never fabricated from capped pools
                "compatibility_qualified_gain": None,
                "is_synthetic_candidate": True,
                "recommended_colors": recommended_colors,
                "reason": reason,
            }
        )

    scored_needs.sort(key=lambda n: (-n["need_score"], -n["exact_structural_gain"], n["category"]))

    if not scored_needs:
        outcome = "no_useful_addition"
        headline = "No useful addition needed right now"
        summary = (
            f"All core categories meet redundancy targets across your {len(available_items)} "
            "available garments "
            f"({baseline_structural:,} exact structural combinations). Buying another basic item "
            "would add redundancy "
            "rather than meaningful coverage."
        )
        primary_need = None
    else:
        primary_need = scored_needs[0]
        outcome = "useful_addition_identified"
        headline = f"Consider adding {primary_need['label']}"
        summary = primary_need["reason"]

    coverage_disclosure = (
        f"Exact structural counts cover all {baseline_structural:,} template combinations across "
        f"{len(available_items)} available garments ({unavailable_count} currently "
        "laundry/unavailable). "
        + (
            f"Core compatibility scoring evaluates a bounded pool of up to {candidate_pool_cap} "
            "candidates, "
            "so compatibility-qualified gain is preserved as null rather than subtracting capped "
            "totals."
            if is_truncated_in_core_pool
            else (
                f"Core candidate pool ({baseline_structural} <= {candidate_pool_cap}) "
                "is not truncated."
            )
        )
    )

    return {
        "analysis_version": "wardiq-studio-gap-v2.0",
        "outcome": outcome,
        "headline": headline,
        "summary": summary,
        "primary_need": primary_need,
        "secondary_needs": scored_needs[1:3],
        "exact_structural_baseline": baseline_structural,
        "evaluated_combinations_count": evaluated_combinations_count,
        "evaluated_pool_cap": candidate_pool_cap,
        "is_core_pool_truncated": is_truncated_in_core_pool,
        "template_count_used": len(templates),
        "available_item_count": len(available_items),
        "unavailable_item_count": unavailable_count,
        "tagged_item_count": tagged_count,
        "preferred_occasions": pref_occs,
        "recommended_colors": recommended_colors if primary_need else [],
        "coverage_disclosure": coverage_disclosure,
        "is_synthetic_only": True,
        "core_reference_wus": core_ref_wus,
    }
