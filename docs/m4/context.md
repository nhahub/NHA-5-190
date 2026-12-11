# WARDIQ M4 Context Scoring

`ContextScorer` calculates an outfit's fit to explicitly supplied context and item evidence. It does not infer season, formality, occasion, weather or temperature suitability from category, color or embeddings.

Context records use `wardiq.context-input.v1` and require `context_id`, `source`, and timezone-aware ISO-8601 `observed_at`. Item evidence is source-labelled. Categorical evidence uses a nonempty list of allowed values; temperature evidence uses finite min/max Celsius bounds.

Each available dimension is the mean item-level match among items with evidence for that dimension. A match is 1 and a mismatch is 0. The dimension weights are renormalized over dimensions with evidence. A dimension with no evidence is unavailable; no evidence across all dimensions yields `context_score: null`.

The output preserves per-dimension score, evidence count, coverage, context reference, config version and synthetic provenance. The current M2 handoff does not supply validated season/formality predictions; occasion/weather evidence also requires a validated source. Synthetic test fixtures are not real model results.
