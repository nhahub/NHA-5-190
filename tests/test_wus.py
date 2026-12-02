from __future__ import annotations

import math

import pytest

from wardiq.wardrobe.wus import (
    check_config,
    load_config,
    rank_candidates,
    score_candidate,
    sensitivity,
)

CONFIG = load_config()
FULL = {
    "candidate_id": "x",
    "new_outfits": 10,
    "avg_ocs": 0.8,
    "preference": 0.6,
    "season": 0.5,
    "redundancy": 0.2,
}


def test_normal_case_exact_value_and_explainability():
    result = score_candidate(FULL, CONFIG)
    assert result["wus"] == pytest.approx(0.56)
    assert result["status"] == "complete" and result["improves"] is True
    assert sum(result["contributions"].values()) == pytest.approx(result["wus"])


def test_missing_signal_is_not_zeroed():
    result = score_candidate({**FULL, "season": None}, CONFIG)
    assert result["wus"] == pytest.approx(0.5875)
    assert result["status"] == "partial"
    assert result["missing"] == [{"component": "season", "reason": "unavailable"}]


def test_zero_new_outfits_defines_ocs_as_zero():
    result = score_candidate(
        {
            "candidate_id": "dup",
            "new_outfits": 0,
            "preference": 0.3,
            "season": 0.3,
            "redundancy": 1.0,
        },
        CONFIG,
    )
    assert result["components"]["avg_ocs"] == 0.0
    assert result["wus"] < 0 and result["improves"] is False


@pytest.mark.parametrize(
    "field,value",
    [
        ("avg_ocs", 1.5),
        ("preference", -0.1),
        ("season", math.nan),
        ("redundancy", "high"),
        ("new_outfits", -1),
        ("new_outfits", math.inf),
    ],
)
def test_invalid_inputs_are_reported(field, value):
    result = score_candidate({**FULL, field: value}, CONFIG)
    component = "delta_n" if field == "new_outfits" else field
    assert {"component": component, "reason": "invalid"} in result["missing"]


def test_unscorable_and_deterministic_ranking():
    result = rank_candidates(
        [{**FULL, "candidate_id": "b"}, {**FULL, "candidate_id": "a"}, {"candidate_id": "z"}],
        CONFIG,
    )
    assert [r["candidate_id"] for r in result["ranked"]] == ["a", "b"]
    assert [r["candidate_id"] for r in result["unscorable"]] == ["z"]


def test_duplicate_ids_and_invalid_config_are_rejected():
    with pytest.raises(ValueError):
        rank_candidates([FULL, FULL], CONFIG)
    bad = {**CONFIG, "weights": {**CONFIG["weights"], "season": -0.1}}
    with pytest.raises(ValueError):
        check_config(bad)


def test_sensitivity_is_deterministic_and_does_not_mutate_config():
    before = dict(CONFIG["weights"])
    rows = sensitivity([FULL, {**FULL, "candidate_id": "y", "avg_ocs": 0.4}], CONFIG)
    assert len(rows) == 10
    assert CONFIG["weights"] == before


def test_delta_n_is_capped():
    assert score_candidate({**FULL, "new_outfits": 500}, CONFIG)["components"]["delta_n"] == 1.0


def test_missing_redundancy_removes_only_the_penalty():
    result = score_candidate({**FULL, "redundancy": None}, CONFIG)
    assert result["wus"] == pytest.approx(0.61)
    assert result["status"] == "partial"


def test_ranking_is_independent_of_input_order():
    a = {**FULL, "candidate_id": "a"}
    b = {**FULL, "candidate_id": "b", "season": 0.9}
    assert rank_candidates([a, b], CONFIG) == rank_candidates([b, a], CONFIG)
