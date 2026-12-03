import math

import pytest

from wardiq.evaluation.m2_metrics import (
    attribute_report,
    category_report,
    color_error,
    embedding_checks,
    pair_flip_rate,
    retrieval_report,
)


def test_category_report_exact():
    report = category_report(["a", "a", "b", "b"], ["a", "b", "b", "b"])
    assert report["accuracy"] == 0.75
    assert report["per_class"]["b"]["precision"] == pytest.approx(2 / 3)
    assert report["per_class"]["a"]["recall"] == 0.5
    assert report["macro_f1"] == pytest.approx((2 / 3 + 0.8) / 2)
    with pytest.raises(ValueError):
        category_report([], [])


def test_attributes_skip_unannotated_items():
    report = attribute_report([{"x", "y"}, set()], [{"x"}, {"z"}], [True, False])
    assert report["n_evaluated"] == 1 and report["n_skipped_not_annotated"] == 1
    assert (report["precision"], report["recall"]) == (1.0, 0.5)  # the unannotated "z" is ignored


def test_color_error_uses_dominant_colour():
    pred = [
        {"L": 10, "a": 0, "b": 0, "proportion": 0.8},
        {"L": 90, "a": 0, "b": 0, "proportion": 0.2},
    ]
    ref = [{"L": 13, "a": 4, "b": 0, "proportion": 1.0}]
    assert color_error(pred, ref) == 5.0


def test_embedding_checks():
    vectors = [[1.0, 0.0], [0.6, 0.8], [1.0], [math.nan, 0.0], [2.0, 0.0]]
    assert embedding_checks(vectors, 2) == {
        "n": 5,
        "wrong_dim": 1,
        "non_finite": 1,
        "not_normalized": 1,
    }


def test_retrieval_hits_and_cross_group():
    vectors = [[1, 0], [0.9, 0.1], [0, 1], [0.1, 0.9]]
    labels = ["a", "a", "b", "b"]
    same = retrieval_report(vectors, labels, ["d1", "d1", "d1", "d1"], k=1)
    assert same["hit_rate"] == 1.0 and same["cross_group_share"] == 0.0
    mixed = retrieval_report(vectors, labels, ["d1", "d2", "d1", "d2"], k=1)
    assert mixed["cross_group_share"] == 1.0
    assert set(mixed["hit_rate_by_group"]) == {"d1", "d2"}


def test_pair_flip_rate():
    pairs = frozenset({frozenset(("top", "bottom"))})
    # one top + one bottom, 3 categories: a wrong top is "bottom" or "bag"
    rates = pair_flip_rate([["top", "bottom"]], pairs, ["top", "bottom", "bag"])
    # top wrong -> "bottom": (bottom,bottom) not relevant (flips); "bag": (bag,bottom) not relevant (flips)
    assert rates["top"] == 1.0
    assert rates["bottom"] == 1.0
    assert pair_flip_rate([["bag", "bag"]], pairs, ["top", "bottom", "bag"])["bag"] == 0.0
