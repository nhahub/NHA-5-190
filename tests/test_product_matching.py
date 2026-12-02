"""Integration tests for the Hayat M4 product-matching handoff."""

from __future__ import annotations

import pytest

from wardiq.personalization import analyze_wardrobe_gaps
from wardiq.personalization.product_matching import build_product_matching_records


def _item(item_id: str, category: str) -> dict[str, str]:
    return {
        "item_id": item_id,
        "common_category": category,
        "mapping_status": "direct",
        "target_split": "train",
        "source_dataset": "integration_test",
    }


def _gap_output() -> dict:
    result = analyze_wardrobe_gaps(
        [_item("top_1", "top"), _item("bottom_1", "bottom")],
        wardrobe_ref="wardrobe_integration_test",
    )
    return result.to_dict()


def test_product_matching_joins_gap_and_wus_without_fabricating_values() -> None:
    gap = _gap_output()
    records = build_product_matching_records(gap)

    assert records
    assert records[0]["schema_version"] == "wardiq.m4.gap-candidate-product-record.v1"
    assert records[0]["target_category"] == "footwear"
    assert records[0]["applicable_constraints"]
    assert records[0]["wus_evidence"]["schema_version"] == "wardiq.wardrobe-utility.v1"
    assert records[0]["wus_evidence"]["wus"] is None
    assert records[0]["wus_evidence"]["context"] is None


def test_product_matching_adds_optional_m2_attributes() -> None:
    gap = _gap_output()
    candidate_id = gap["product_matching_records"][0]["candidate_item_id"]
    attributes = {
        "attributes": {
            "vocabulary_source": "wardiq-attribute-vocabulary",
            "vocabulary_version": "1.0.0",
            "scores": {"sleeve_long": 0.8},
            "mask": {"sleeve_long": "present"},
        },
        "color": None,
        "embedding": None,
        "formality": None,
        "season": None,
    }

    records = build_product_matching_records(
        gap, candidate_attributes={candidate_id: attributes}
    )
    assert records[0]["candidate_attributes"] == attributes


def test_product_matching_rejects_unmatched_wus_records() -> None:
    gap = _gap_output()
    with pytest.raises(ValueError, match="no matching gap candidate"):
        build_product_matching_records(
            gap,
            wus_records=[
                {
                    "schema_version": "wardiq.wardrobe-utility.v1",
                    "wardrobe_ref": "wardrobe_integration_test",
                    "candidate_item_id": "not_a_gap_candidate",
                    "gain": None,
                    "avg_ocs": None,
                    "preference": None,
                    "context": None,
                    "redundancy": None,
                    "wus": None,
                    "config_ref": "configs/m4/gap_analysis_v1.json@1.0.0",
                }
            ],
        )
