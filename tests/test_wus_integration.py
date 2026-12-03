from __future__ import annotations

from wardiq.personalization import analyze_wardrobe_gaps
from wardiq.personalization.wus_integration import score_gap_candidates


def _item(item_id: str, category: str) -> dict[str, str]:
    return {
        "item_id": item_id,
        "common_category": category,
        "mapping_status": "direct",
        "target_split": "train",
        "source_dataset": "wus_integration_test",
    }


def test_gap_candidates_are_mapped_to_wus_without_imputing_preference_or_season():
    gap = analyze_wardrobe_gaps(
        [_item("top", "top"), _item("bottom", "bottom")], wardrobe_ref="wardrobe-1"
    ).to_dict()
    result = score_gap_candidates(gap)
    assert result["records"]
    record = result["records"][0]
    assert record["candidate_item_id"] == gap["product_matching_records"][0]["candidate_item_id"]
    assert record["gain"] == float(
        gap["product_matching_records"][0]["incremental_useful_combinations"]
    )
    assert record["preference"] is None and record["context"] is None
    assert (
        record["wus"] is not None
    )  # gap gain, OCS if available, and redundancy are real producer fields
    assert record["config_ref"].startswith("configs/m4/wus.json@")


def test_season_comes_from_context_season_dimension_not_aggregate_context():
    gap = analyze_wardrobe_gaps(
        [_item("top", "top"), _item("bottom", "bottom")], wardrobe_ref="wardrobe-2"
    ).to_dict()
    candidate_id = gap["product_matching_records"][0]["candidate_item_id"]
    contexts = {
        candidate_id: {
            "context_score": 0.99,
            "dimensions": {"season": {"status": "available", "score": 0.25}},
        }
    }
    result = score_gap_candidates(gap, context_scores=contexts)
    record = result["records"][0]
    assert record["context"] == 0.99
    assert record["wus_components"]["season"] == 0.25


def test_scored_wus_joins_product_matching_with_independent_config_refs():
    from wardiq.personalization.product_matching import build_product_matching_records

    gap = analyze_wardrobe_gaps(
        [_item("top", "top"), _item("bottom", "bottom")], wardrobe_ref="wardrobe-3"
    ).to_dict()
    scored = score_gap_candidates(gap)
    records = build_product_matching_records(gap, wus_records=scored["records"])
    assert records[0]["wus_evidence"]["config_ref"].startswith("configs/m4/wus.json@")
    assert records[0]["config_ref"].startswith("configs/m4/gap_analysis_v1.json@")
    assert set(records[0]["wus_evidence"]) == {
        "schema_version",
        "wardrobe_ref",
        "candidate_item_id",
        "gain",
        "avg_ocs",
        "preference",
        "context",
        "redundancy",
        "wus",
        "config_ref",
    }
