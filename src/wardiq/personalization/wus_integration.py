"""Bridge gap-analysis, context and preference evidence into the WUS contract.

The WUS season component is sourced only from the explicit season dimension of
ContextScorer output. The aggregate context score is retained in the handoff's
`context` field for traceability but is not substituted for season.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from wardiq.wardrobe.wus import load_config, score_candidate


def score_gap_candidates(
    gap_analysis: Mapping[str, Any],
    *,
    preference_scores: Mapping[str, float | None] | None = None,
    context_scores: Mapping[str, Mapping[str, Any]] | None = None,
    season_scores: Mapping[str, float | None] | None = None,
    config: Mapping[str, Any] | None = None,
) -> dict[str, Any]:
    """Score gap candidates and emit `WardrobeUtility`-shaped evidence.

    `preference_scores`, `context_scores`, and `season_scores` are keyed by
    candidate_item_id. No missing score is imputed. If `season_scores` is not
    supplied, the season dimension is read from the corresponding context
    scorer record. The aggregate context score is stored separately.
    """
    config = dict(config or load_config())
    product_records = gap_analysis.get("product_matching_records")
    if not isinstance(product_records, list):
        raise ValueError("gap_analysis must contain product_matching_records")
    preferences = preference_scores or {}
    contexts = context_scores or {}
    seasons = season_scores or {}
    seen: set[str] = set()
    records: list[dict[str, Any]] = []
    ranked_input: list[dict[str, Any]] = []
    for item in product_records:
        candidate_id = item.get("candidate_item_id")
        if not isinstance(candidate_id, str) or not candidate_id:
            raise ValueError("gap candidate is missing candidate_item_id")
        if candidate_id in seen:
            raise ValueError(f"duplicate gap candidate: {candidate_id}")
        seen.add(candidate_id)
        context_record = contexts.get(candidate_id, {})
        season = seasons.get(candidate_id)
        if candidate_id not in seasons:
            dimension = context_record.get("dimensions", {}).get("season", {})
            season = dimension.get("score") if dimension.get("status") == "available" else None
        count = item.get("incremental_useful_combinations")
        ranked_input.append(
            {
                "candidate_id": candidate_id,
                "new_outfits": count,
                "avg_ocs": item.get("avg_ocs"),
                "preference": preferences.get(candidate_id),
                "season": season,
                "redundancy": item.get("redundancy_score"),
            }
        )
        result = score_candidate(ranked_input[-1], config)
        # `config_ref` here identifies WUS configuration, not the gap config.
        wus_config_ref = f"configs/m4/wus.json@{config['config_version']}"
        records.append(
            {
                "schema_version": "wardiq.wardrobe-utility.v1",
                "wardrobe_ref": item["wardrobe_ref"],
                "candidate_item_id": candidate_id,
                "gain": float(count) if count is not None else None,
                "avg_ocs": item.get("avg_ocs"),
                "preference": preferences.get(candidate_id),
                "context": context_record.get("context_score"),
                "redundancy": item.get("redundancy_score"),
                "wus": result["wus"],
                "config_ref": wus_config_ref,
                "wus_status": result["status"],
                "wus_improves": result["improves"],
                "wus_components": result["components"],
                "wus_contributions": result["contributions"],
                "wus_missing": result["missing"],
            }
        )
    return {
        "config_version": config["config_version"],
        "config_ref": f"configs/m4/wus.json@{config['config_version']}",
        "weights": dict(config["weights"]),
        "records": records,
    }
