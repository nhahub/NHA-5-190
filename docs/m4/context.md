# WARDIQ M4 Context Scoring

## Scope
This component scores context compatibility using explicitly supplied context
and item-level evidence. It does not infer item properties from category, color,
or embeddings.

## Context input
Required metadata: schema_version, context_id, source, observed_at.
Optional dimensions: season, occasion, weather_condition, temperature_c,
and formality.

## Item evidence
Each evidence dimension must include a source. Categorical evidence uses a
nonempty values list. Temperature evidence uses min/max Celsius bounds.

## Scoring
Each available dimension receives the mean compatibility across items that
provide evidence for that dimension. A match scores 1; a mismatch scores 0.
Available dimensions are combined using configurable weights, renormalized
over dimensions with evidence.

Missing dimensions are excluded. If no dimension has evidence, context_score
is null and status is unavailable.

## Limitations
The current M2 handoff does not provide validated season or formality
predictions. Occasion and weather item evidence must also come from a
validated source. Synthetic fixtures in tests are not real model results.

## Integration
The score output exposes context_score, per-dimension scores, evidence
coverage, context_ref, config_version, and synthetic provenance.
The M4 integration owner can consume this output without changing M3 OCS.
