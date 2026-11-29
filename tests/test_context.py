import pytest

from wardiq.personalization.context import ContextScorer, load_context_config


def make_context(**kwargs):
    context = {
        "schema_version": "wardiq.context-input.v1",
        "context_id": "test-context",
        "source": "user",
        "observed_at": "2026-11-29T12:00:00Z",
    }
    context.update(kwargs)
    return context


def test_season_and_occasion_scoring():
    scorer = ContextScorer(load_context_config())
    context = make_context(season="winter", occasion="work")
    evidence = {
        "shirt": {
            "season": {"values": ["winter"], "source": "synthetic"},
            "occasion": {"values": ["work"], "source": "synthetic"},
        },
        "shoes": {
            "season": {"values": ["summer"], "source": "synthetic"},
            "occasion": {"values": ["work"], "source": "synthetic"},
        },
    }

    result = scorer.score("outfit-1", ["shirt", "shoes"], context, evidence)

    assert result["context_score"] == pytest.approx(0.75)
    assert result["dimensions"]["season"]["score"] == 0.5
    assert result["dimensions"]["occasion"]["score"] == 1.0
    assert result["contains_synthetic"] is True


def test_missing_evidence_returns_none():
    scorer = ContextScorer()
    result = scorer.score(
        "outfit-1",
        ["shirt"],
        make_context(season="winter"),
        {},
    )

    assert result["context_score"] is None
    assert result["status"] == "unavailable"


def test_missing_context_dimensions_are_not_scored():
    scorer = ContextScorer()
    result = scorer.score(
        "outfit-1",
        ["shirt"],
        make_context(),
        {},
    )

    assert result["context_score"] is None
    assert result["dimensions"] == {}


def test_temperature_range():
    scorer = ContextScorer()
    evidence = {
        "coat": {
            "temperature_c": {
                "min": -5,
                "max": 15,
                "source": "synthetic",
            }
        }
    }

    result = scorer.score(
        "outfit-1",
        ["coat"],
        make_context(temperature_c=10),
        evidence,
    )

    assert result["context_score"] == 1.0


def test_invalid_context_is_rejected():
    scorer = ContextScorer()
    with pytest.raises(ValueError):
        scorer.score(
            "outfit-1",
            ["shirt"],
            make_context(season="monsoon"),
            {},
        )


def test_naive_timestamp_is_rejected():
    scorer = ContextScorer()
    with pytest.raises(ValueError):
        scorer.score(
            "outfit-1",
            ["shirt"],
            make_context(observed_at="2026-11-29T12:00:00"),
            {},
        )
