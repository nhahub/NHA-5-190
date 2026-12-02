# M4 Validation: Personalization, Context, and WUS

**Repository:** https://github.com/nhahub/NHA-5-190  
**Scope:** Validate controlled personalization profiles, context evidence handling, wardrobe-addition utility scoring, and WUS weight sensitivity.  
**Evidence type:** Inspection of the repository's checked-in implementation/configuration plus synthetic examples. This is not a real-user evaluation.

## 1. Personalization and generic-vs-personalized ranking

Reviewed `configs/m4/rerank_scenarios.json`, `src/wardiq/personalization/rerank.py`, and `tests/test_rerank.py`.

The synthetic scenario file contains six candidate outfits and five profiles/context scenarios. The results recorded from the scenario validation are:

| Scenario | New order | Outfits moved | Mean absolute rank change | Spearman vs generic |
|---|---|---:|---:|---:|
| likes_red | o6, o5, o4, o2, o1, o3 | 6 | 3.000 | -0.829 |
| likes_black | o1, o3, o2, o4, o5, o6 | 2 | 0.333 | 0.943 |
| cold_start | o1, o2, o3, o4, o5, o6 | 0 | 0.000 | 1.000 |
| rainy_day_only | o1, o2, o4, o3, o5, o6 | 2 | 0.333 | 0.943 |
| likes_red_partial_context | o5, o6, o4, o2, o1, o3 | 6 | 3.000 | -0.771 |

**Finding:** Cold-start retains the original M3 order; preference and context signals can change ranking. Missing preference/context inputs are excluded and remaining weights renormalized by the reranker. These are synthetic directional checks, not evidence of improved real-user recommendation quality.

## 2. Context behavior

Reviewed `src/wardiq/personalization/context.py`, `configs/m4/context_scoring_v1.json`, and `docs/m4/context.md`.

Supported dimensions are `season`, `occasion`, `weather_condition`, `temperature_c`, and `formality`.

- A supported dimension with no item evidence is marked unavailable and excluded from aggregation.
- Available dimension weights are renormalized over dimensions with evidence.
- If no dimension has evidence, `context_score` is `null` and status is unavailable.
- Unknown context keys are rejected with `ValueError("Unsupported context fields")`; unsupported categorical values and unknown item-evidence dimensions are also rejected. This is strict schema validation, not silent dropping of unknown keys.
- Current config status is `provisional_pending_review`; all dimension weights are 1.0. They are not presented as tuned or approved.
- The documented M2 handoff does not supply validated season/formality predictions; other context dimensions also require validated evidence sources.

**Finding:** Missing supported dimensions are omitted from scoring as required. Unknown fields fail validation rather than being silently ignored; preserve this distinction in the acceptance note.

## 3. WUS scoring and sensitivity

Reviewed `src/wardiq/wardrobe/wus.py`, `configs/m4/wus.json`, `docs/m4/wus.md`, `tests/test_wus.py`, and `docs/m4/sample/candidates.json`.

Formula:

`WUS = w_n*delta_n + w_c*avg_ocs + w_p*preference + w_se*season - w_r*redundancy`

Config `0.1.0` uses proposed defaults:

| Component | Weight |
|---|---:|
| delta_n | 0.30 |
| avg_ocs | 0.30 |
| preference | 0.20 |
| season | 0.20 |
| redundancy penalty | 0.25 |

Positive weights are normalized to sum to 1; redundancy weight is capped at 1. `delta_n` is `min(new_outfits, 20)/20`. Missing values are excluded, positive weights redistributed over available positive components, and missing redundancy removes only the penalty. No usable positive component yields an unscorable `null` score. If `new_outfits=0`, `avg_ocs` is explicitly set to zero by the implementation.

### Baseline synthetic ranking

| Rank | Candidate | WUS | Status |
|---:|---|---:|---|
| 1 | white_sneakers | 0.7790 | complete |
| 2 | linen_shirt_no_season | 0.5725 | partial (season unavailable) |
| 3 | cozy_cardigan | 0.5550 | complete |
| 4 | denim_jacket | 0.4535 | complete |
| 5 | black_tee_again | -0.1300 | complete |
| — | unknown_item | null | unscorable |

### Sensitivity method and result

Each of the five weights was varied independently by factors `0.5` and `1.5` (10 runs). For a positive weight, the four positive weights were re-normalized to sum to 1 after the change; redundancy was varied independently. The candidate sample and all preference/season values are hand-made synthetic inputs.

- 4 of 10 runs changed the ranking order.
- 0 of 10 runs changed the top-1 candidate.
- The top candidate (`white_sneakers`) and bottom candidate (`black_tee_again`) remained stable.
- Only the close middle pair (`linen_shirt_no_season`, `cozy_cardigan`) swapped.

This reproduces the checked-in example's qualitative sensitivity statement. It shows formula behavior only, not real wardrobe behavior or tuned weights.

## 4. Gap-analysis to WUS integration

Reviewed `src/wardiq/personalization/gap_analysis.py`, `src/wardiq/personalization/wus_integration.py`, and `tests/test_wus_integration.py`.

- `gain` is sourced from the raw `incremental_useful_combinations` count and passed to WUS as `new_outfits` / `delta_n` input. It is not the gap record's `normalized_gain`.
- `season` is sourced only from the explicit `season` dimension in the ContextScorer record (or an explicit `season_scores` mapping).
- Aggregate `context_score` is retained separately in the handoff `context` field and is not substituted for season.
- Missing preference and season remain `None`; the scorer records missing components rather than fabricating values.

**Finding:** The current adapter resolves the earlier field-name ambiguity. Do not map aggregate context to WUS season.

## 5. Test and execution status

- The repository contains focused tests in `tests/test_wus.py`, `tests/test_wus_integration.py`, and `tests/test_rerank.py`.
- A prior focused validation in this workstream reported 21 rerank/gap tests and 4 isolated context contract checks passing (25 focused checks total).
- In this turn, GitHub source files were inspected and the WUS sample was recalculated using a local copy of the checked-in WUS algorithm, config, and sample input. The complete repository test suite was not rerun because a full checkout was unavailable in the execution environment.
- A previous full-suite collection attempt was blocked by missing optional dependency `pyarrow`; therefore, do not state that the full suite passed.

## 6. Overall status and limitations

**Validated behavior (synthetic/code-level):** cold-start ranking preservation; feedback/context-driven ranking changes; context missing-evidence exclusion and no-evidence null behavior; strict rejection of unknown context fields; WUS normalization, missing-signal handling, unscorable output, deterministic ranking, and one-at-a-time weight sensitivity; gap-to-WUS field mapping.

**Not established:** real-user personalization quality, real wardrobe WUS utility, tuned/approved weights, a data-validated `delta_n` cap, or validated upstream season/preference signals.

**Conclusion:** The core code-level and synthetic behavior checks are documented. The WUS sensitivity portion is now computable using the checked-in proposed defaults, but its results must be labelled exploratory because the weights and cap are provisional and the sample is synthetic.


## Verification update ? 2 December 2026

This section records the additional verification performed after the
original report was prepared. It supersedes any earlier focused-test count.

### Focused automated tests

The following focused test files were run together:

- `tests/test_rerank.py`
- `tests/test_context_scoring.py`
- `tests/test_wus.py`
- `tests/test_wus_integration.py`

Result: **37 passed, 0 failed**.

This is a focused test run, not a claim that the full repository test suite passed.

### Personalization scenario reproduction

The five synthetic scenarios in
`configs/m4/rerank_scenarios.json` were executed using the repository's
`wardiq.personalization.rerank` implementation.

| Scenario | Moved | Mean absolute rank change | Spearman |
|---|---:|---:|---:|
| likes_red | 6 | 3.000 | -0.828571 |
| likes_black | 2 | 0.333 | 0.942857 |
| cold_start | 0 | 0.000 | 1.000000 |
| rainy_day_only | 2 | 0.333 | 0.942857 |
| likes_red_partial_context | 6 | 3.000 | -0.771429 |

All five reproduced results match the values recorded in the original report.
The scenarios are explicitly synthetic and are not real-user evaluation.

Machine-readable output: `personalization_validation_results.json`.

### WUS execution

The validation script was executed against the checked-in implementation.
It reported:

- Base order: `white_sneakers`, `linen_shirt_no_season`,
  `cozy_cardigan`, `denim_jacket`, `black_tee_again`
- Unscorable candidate: `unknown_item`
- Sensitivity scenarios: 10
- Ranking changes: 4
- Top-1 changes: 0

Machine-readable output: `wus_validation_results.json`.

### Evidence limitations

These results establish focused code-level and synthetic-behavior checks.
They do not establish real-user effectiveness, approved/tuned production
weights, or completion of the full repository test suite.
