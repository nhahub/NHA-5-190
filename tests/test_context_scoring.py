from __future__ import annotations

import pytest

from wardiq.personalization.context import ContextScorer, load_context_config

CONTEXT = {
    "schema_version": "wardiq.context-input.v1",
    "context_id": "ctx-1",
    "source": "test",
    "observed_at": "2026-12-02T10:00:00+02:00",
    "season": "winter",
    "occasion": "work",
    "weather_condition": None,
    "temperature_c": 12.0,
    "formality": None,
}


def test_scores_only_available_evidence_and_tracks_coverage():
    scorer = ContextScorer(load_context_config())
    evidence = {
        "top": {
            "season": {"source": "validated_catalog", "values": ["winter"]},
            "occasion": {"source": "validated_catalog", "values": ["casual"]},
            "temperature_c": {"source": "weather_tag", "min": 5, "max": 18},
        },
        "bottom": {
            "season": {"source": "validated_catalog", "values": ["winter"]},
            "occasion": {"source": "validated_catalog", "values": ["work"]},
        },
    }
    result = scorer.score("outfit-1", ["top", "bottom"], CONTEXT, evidence)
    assert result["context_score"] == pytest.approx((1.0 + 0.5 + 1.0) / 3)
    assert result["dimensions"]["season"]["coverage"] == 1.0
    assert result["dimensions"]["occasion"]["score"] == 0.5
    assert result["dimensions"]["temperature_c"]["coverage"] == 0.5


def test_no_evidence_returns_null_not_zero():
    result = ContextScorer().score("outfit-1", ["item"], CONTEXT, {})
    assert result["context_score"] is None
    assert result["status"] == "unavailable"


def test_synthetic_provenance_is_propagated():
    context = {**CONTEXT, "source": "synthetic"}
    result = ContextScorer().score("outfit-1", ["item"], context, {})
    assert result["contains_synthetic"] is True


def test_rejects_timezone_naive_context_and_invalid_evidence_values():
    with pytest.raises(ValueError, match="timezone"):
        ContextScorer().score("o", ["i"], {**CONTEXT, "observed_at": "2026-12-02T10:00:00"}, {})
    with pytest.raises(ValueError, match="Unsupported season evidence"):
        ContextScorer().score(
            "o", ["i"], CONTEXT, {"i": {"season": {"source": "x", "values": ["monsoon"]}}}
        )
