import math
from pathlib import Path

import pytest

from wardiq.wardrobe.wus import (
    check_config,
    load_config,
    rank_candidates,
    score_candidate,
    sensitivity,
)

CONFIG = load_config(Path(__file__).parents[1] / "configs" / "m4" / "wus.json")
FULL = {
    "candidate_id": "x",
    "new_outfits": 10,  # cap 20 -> delta_n 0.5
    "avg_ocs": 0.8,
    "preference": 0.6,
    "season": 0.5,
    "redundancy": 0.2,
}


def test_normal_case_exact_value():
    # 0.3*0.5 + 0.3*0.8 + 0.2*0.6 + 0.2*0.5 - 0.25*0.2 = 0.56
    result = score_candidate(FULL, CONFIG)
    assert result["wus"] == pytest.approx(0.56)
    assert result["status"] == "complete" and result["improves"] is True
    assert sum(result["contributions"].values()) == pytest.approx(result["wus"])


def test_delta_n_is_capped():
    result = score_candidate({**FULL, "new_outfits": 500}, CONFIG)
    assert result["components"]["delta_n"] == 1.0


def test_missing_signal_is_dropped_not_zeroed():
    # season missing: (0.3*0.5 + 0.3*0.8 + 0.2*0.6) / 0.8 - 0.05 = 0.5875
    result = score_candidate({**FULL, "season": None}, CONFIG)
    assert result["wus"] == pytest.approx(0.5875)
    assert result["status"] == "partial"
    assert result["missing"] == [{"component": "season", "reason": "unavailable"}]


def test_missing_redundancy_removes_only_the_penalty():
    result = score_candidate({**FULL, "redundancy": None}, CONFIG)
    assert result["wus"] == pytest.approx(0.61)
    assert result["status"] == "partial"


@pytest.mark.parametrize(
    ("field", "bad"),
    [
        ("avg_ocs", 1.5),
        ("preference", -0.1),
        ("season", math.nan),
        ("redundancy", "high"),
        ("new_outfits", -3),
        ("new_outfits", math.inf),
    ],
)
def test_invalid_value_is_flagged_not_used(field, bad):
    result = score_candidate({**FULL, field: bad}, CONFIG)
    assert {"component": "delta_n" if field == "new_outfits" else field, "reason": "invalid"} in (
        result["missing"]
    )
    assert result["status"] == "partial"


def test_redundant_candidate_does_not_improve():
    redundant = {
        "candidate_id": "dup",
        "new_outfits": 0,
        "preference": 0.3,
        "season": 0.3,
        "redundancy": 1.0,
    }
    result = score_candidate(redundant, CONFIG)
    assert result["components"]["avg_ocs"] == 0.0  # no new outfits, no compatibility value
    assert result["wus"] < 0 and result["improves"] is False


def test_no_signals_is_unscorable_not_zero():
    result = score_candidate({"candidate_id": "empty"}, CONFIG)
    assert result["wus"] is None and result["status"] == "unscorable"
    assert len(result["missing"]) == 5


def test_ranking_ties_and_unscorable():
    ranked = rank_candidates(
        [{**FULL, "candidate_id": "b"}, {**FULL, "candidate_id": "a"}, {"candidate_id": "z"}],
        CONFIG,
    )
    assert [r["candidate_id"] for r in ranked["ranked"]] == ["a", "b"]
    assert [r["rank"] for r in ranked["ranked"]] == [1, 2]
    assert [r["candidate_id"] for r in ranked["unscorable"]] == ["z"]


def test_empty_input_and_duplicate_ids():
    assert rank_candidates([], CONFIG)["ranked"] == []
    with pytest.raises(ValueError):
        rank_candidates([FULL, FULL], CONFIG)


def test_same_result_regardless_of_input_order():
    a, b = {**FULL, "candidate_id": "a"}, {**FULL, "candidate_id": "b", "season": 0.9}
    assert rank_candidates([a, b], CONFIG) == rank_candidates([b, a], CONFIG)


def test_bad_weights_are_rejected():
    for bad in ({"delta_n": 0.5}, {"avg_ocs": 0.5}, {"redundancy": 2.0}, {"season": -0.2}):
        with pytest.raises(ValueError):
            check_config({**CONFIG, "weights": {**CONFIG["weights"], **bad}})


def test_sensitivity_covers_every_weight_and_keeps_inputs_unchanged():
    candidates = [
        {**FULL, "candidate_id": "a"},
        {**FULL, "candidate_id": "b", "avg_ocs": 0.4, "season": 1.0},
    ]
    weights_before = dict(CONFIG["weights"])
    rows = sensitivity(candidates, CONFIG)
    assert len(rows) == 10  # 5 weights x 2 factors
    assert {r["weight"] for r in rows} == set(weights_before)
    assert CONFIG["weights"] == weights_before
