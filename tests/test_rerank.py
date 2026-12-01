"""Tests for personalized re-ranking: missing inputs, candidate preservation, determinism."""

import json
from pathlib import Path

import pytest

from wardiq.contracts import PersonalizedOutfit, RankedOutfit
from wardiq.personalization.preferences import run_bundle
from wardiq.personalization.rerank import (
    RerankConfig,
    compare,
    final_score,
    load_config,
    main,
    preferences_from_scores,
    rerank,
)

ROOT = Path(__file__).resolve().parents[1]
CONFIG = RerankConfig(0.6, 0.3, 0.1)
PROVENANCE = {"code_revision": "t", "config_ref": "t", "model_version": "t", "cache_version": "t"}


def outfit(outfit_id: str, ocs: float | None, rank: int | None, valid: bool = True) -> RankedOutfit:
    return {
        "schema_version": "wardiq.outfit.v1",
        "outfit_id": outfit_id,
        "item_ids": ["a", "b"],
        "structurally_valid": valid,
        "rejection_reasons": [] if valid else ["two_tops"],
        "pairwise_scores": [],
        "ocs": ocs,
        "rank": rank,
        "provenance": PROVENANCE,  # type: ignore[typeddict-item]
    }


M3 = [outfit("o1", 0.9, 1), outfit("o2", 0.8, 2), outfit("o3", 0.7, 3), outfit("o4", 0.6, 4)]


def ids(results: list[PersonalizedOutfit]) -> list[str]:
    return [r["original"]["outfit_id"] for r in results]


def test_final_score_follows_the_formula() -> None:
    assert final_score(0.8, 0.5, 1.0, CONFIG) == pytest.approx(0.6 * 0.8 + 0.3 * 0.5 + 0.1 * 1.0)


def test_without_preference_and_context_the_m3_order_is_unchanged() -> None:
    results = rerank(M3, config=CONFIG)
    assert ids(results) == ["o1", "o2", "o3", "o4"]
    assert [r["final_score"] for r in results] == [0.9, 0.8, 0.7, 0.6]
    assert [r["new_rank"] for r in results] == [1, 2, 3, 4]


def test_a_missing_component_is_left_out_not_counted_as_zero() -> None:
    left_out = final_score(0.8, None, 1.0, CONFIG)
    assert left_out == pytest.approx((0.6 * 0.8 + 0.1 * 1.0) / 0.7)
    assert left_out is not None and left_out > final_score(0.8, 0.0, 1.0, CONFIG)  # type: ignore[operator]


def test_a_preference_can_lift_a_lower_ranked_outfit() -> None:
    results = rerank(M3[:2], {"o1": 0.0, "o2": 1.0}, config=CONFIG)
    assert ids(results) == ["o2", "o1"]
    assert results[0]["original"]["rank"] == 2  # the M3 rank is kept inside the result


def test_no_candidate_is_dropped_and_unusable_ones_are_carried_through() -> None:
    mixed = [outfit("o1", 0.9, 1), outfit("bad", None, None), outfit("inv", 0.99, 2, valid=False)]
    results = rerank(mixed, {"inv": 1.0, "bad": 1.0}, config=CONFIG)
    assert sorted(ids(results)) == ["bad", "inv", "o1"]
    assert results[0]["new_rank"] == 1 and results[0]["original"]["outfit_id"] == "o1"
    for carried in results[1:]:
        assert carried["final_score"] is None and carried["new_rank"] is None
        assert carried["original"] in mixed  # the original M3 record is untouched


def test_ties_are_broken_by_the_m3_rank_and_results_are_reproducible() -> None:
    tied = [outfit("b", 0.5, 2), outfit("a", 0.5, 1), outfit("c", 0.5, 3)]
    first = rerank(tied, config=CONFIG)
    assert ids(first) == ["a", "b", "c"]
    assert rerank(tied, config=CONFIG) == first
    assert rerank(list(reversed(tied)), config=CONFIG) == first


def test_results_follow_the_contract_and_can_be_recomputed() -> None:
    results = rerank(M3, {"o2": 0.4}, {"o3": 0.9}, "profile-1", "ctx-1", CONFIG)
    for record in results:
        assert set(record) == set(PersonalizedOutfit.__annotations__)
        assert record["schema_version"] == "wardiq.personalized-outfit.v1"
        again = final_score(
            record["original"]["ocs"], record["preference_score"], record["context_score"], CONFIG
        )
        assert record["final_score"] == again
        assert record["profile_version"] == "profile-1" and record["context_ref"] == "ctx-1"
        assert record["config_ref"] == "wardiq.rerank.v1:0.6/0.3/0.1"


def test_bad_inputs_are_rejected_instead_of_fixed_silently() -> None:
    with pytest.raises(ValueError, match="between 0 and 1"):
        rerank(M3, {"o1": 1.5}, config=CONFIG)
    with pytest.raises(ValueError, match="between 0 and 1"):
        rerank(M3, context={"o1": float("nan")}, config=CONFIG)
    with pytest.raises(ValueError, match="Duplicate"):
        rerank([outfit("o1", 0.5, 1), outfit("o1", 0.4, 2)], config=CONFIG)
    for weights in ((0.5, 0.5, 0.5), (0.0, 0.5, 0.5), (0.7, -0.1, 0.4)):
        with pytest.raises(ValueError, match="Weights"):
            RerankConfig(*weights)


def test_default_config_file_loads_and_documents_its_weights() -> None:
    config = load_config()
    assert (config.alpha, config.beta, config.gamma) == (0.6, 0.3, 0.1)


def test_preference_records_from_the_preference_module_are_used_by_outfit_id() -> None:
    bundle = json.loads((ROOT / "docs/m4/examples/preference_demo.json").read_text())
    scores, version = preferences_from_scores(run_bundle(bundle)["scores"])
    assert list(scores) == ["outfit"] and len(version) == 64  # the demo scores one outfit
    with pytest.raises(ValueError, match="more than one profile"):
        preferences_from_scores(
            [
                {
                    "profile_version": "x",
                    "target_type": "outfit",
                    "target_id": "a",
                    "preference_score": 1.0,
                },
                {
                    "profile_version": "y",
                    "target_type": "outfit",
                    "target_id": "b",
                    "preference_score": 1.0,
                },
            ]
        )


def test_comparison_metrics_on_a_known_reordering() -> None:
    results = rerank(M3, {"o1": 0.0, "o2": 0.0, "o3": 1.0, "o4": 1.0}, config=CONFIG)
    summary = compare(results)
    assert summary["outfits_reranked"] == 4 and summary["outfits_carried_through_unranked"] == 0
    assert summary["top_k_overlap"]["1"] == 0.0
    assert 0.0 < summary["outfits_that_moved"] <= 4 and summary["biggest_moves"]


def test_scenario_command_shows_personalization_and_leaves_a_cold_start_user_unchanged(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    scenarios = str(ROOT / "configs/m4/rerank_scenarios.json")
    monkeypatch.setattr("sys.argv", ["rerank", scenarios])
    assert main() == 0
    users = {u["user_id"]: u for u in json.loads(capsys.readouterr().out)["users"]}
    assert users["cold_start"]["comparison"]["outfits_that_moved"] == 0
    assert users["likes_red"]["personalized"][0]["original"]["outfit_id"] == "o6"
    assert users["rainy_day_only"]["comparison"]["outfits_that_moved"] > 0


@pytest.mark.parametrize("weight", [float("nan"), float("inf"), float("-inf")])
def test_non_finite_weights_are_rejected(weight: float) -> None:
    with pytest.raises(ValueError, match="finite"):
        RerankConfig(0.5, weight, 0.5)
