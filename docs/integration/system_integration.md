# M4/M5 Integration Handoff — Gap, Context, WUS and Product Matching

## Status

This handoff implements the local integration interfaces and focused tests. It does **not** claim that upstream teammate branches or PRs were merged, that weights were approved/tuned, or that a live product catalog exists.

## Data flow

1. `analyze_wardrobe_gaps(...).to_dict()` produces `product_matching_records` and provisional `wus_handoff` records.
2. `ContextScorer.score(...)` scores only explicitly supplied, source-labelled context and item evidence. Missing evidence is excluded. The result includes per-dimension coverage and a `contains_synthetic` flag.
3. `score_gap_candidates(...)` adapts the actual gap-analysis fields to WUS:
   - `candidate_item_id` → `candidate_id`
   - `incremental_useful_combinations` → `new_outfits`
   - `redundancy_score` → `redundancy`
   - `avg_ocs` is preserved
   - preference is supplied by a validated preference producer or remains null
   - season is read only from the explicit `dimensions.season.score` output or an explicit `season_scores` mapping
   - aggregate `context_score` is retained separately in `WardrobeUtility.context`; it is **not** substituted for season
4. `build_product_matching_records(...)` joins WUS records and optional M2 attributes by stable `candidate_item_id`, verifies wardrobe identity, and validates the final record against the Draft 2020-12 product-matching schema.

## Configuration provenance

Gap analysis and WUS are independent components and use independent configurations. The product-matching record's `config_ref` identifies gap analysis. The nested `wus_evidence.config_ref` identifies WUS. A join must verify candidate and wardrobe identity, not force these distinct configuration references to be equal.

## WUS formula and policy

`WUS = w_n*delta_n + w_c*avg_ocs + w_p*preference + w_se*season - w_r*redundancy`

- `delta_n = min(new_outfits, delta_n_cap) / delta_n_cap`.
- The current proposed defaults are `delta_n=0.30`, `avg_ocs=0.30`, `preference=0.20`, `season=0.20`, `redundancy=0.25`; `delta_n_cap=20`, `min_wus=0`.
- Positive weights must sum to 1; redundancy weight is in [0,1].
- Missing/invalid components are not imputed as zero. Missing positive components are omitted and remaining positive weights are renormalized. Missing redundancy removes only the penalty.
- If `new_outfits == 0`, `avg_ocs` is defined as 0, matching the WUS design rationale that no new outfit has no compatibility value.
- No available positive component means `wus=null` and `status=unscorable`.
- The weights and cap are proposed defaults, not empirically tuned or team-approved.

## Context scoring policy

Context input must identify its source and timezone-aware observation timestamp. Supported dimensions are season, occasion, weather condition, temperature range and formality. Each available dimension is scored as the mean item-level match over items with evidence for that dimension. Dimensions without evidence are omitted and weights renormalized. If no dimension has evidence, the score is null. Synthetic provenance is surfaced; synthetic evidence must not be reported as measured real-world results.

## Product matching scope

The product-matching module assembles and validates structured records only. It does not query retailers, rank purchasable products, invent size/brand/price, or create product URLs. Optional candidate attributes must come from the M2 handoff and are joined by candidate ID.

## Reproduction

From repository root:

```bash
python -m pytest -q tests/test_product_matching.py tests/test_gap_analysis.py tests/test_wus.py tests/test_context_scoring.py tests/test_wus_integration.py tests/test_rerank.py tests/test_preferences.py tests/test_candidate_generator.py tests/test_ocs.py tests/test_data_loaders.py tests/test_m1_integration.py
```

The focused integration suite in the preparation environment passed **131 tests (plus 32 subtests)**. A full repository `pytest -q` collection was not clean in this environment: `tests/test_links.py` and `tests/test_m1_handoff.py` could not import the `scripts` namespace under the invocation used, and `tests/test_m3_compatibility_data.py` requires the missing `pyarrow` dependency. This is an environment/collection limitation, not a full-suite pass.

## Remaining external approvals / evidence gates

- Ziad's context implementation was reviewed and integrated locally, but his branch is not merged. The code's own documentation notes that validated season/formality and validated occasion/weather item evidence are not currently supplied by M2. Do not activate real-world context ranking until those evidence producers are approved.
- Hana's WUS proposal was reviewed and adapted locally. PR #36 remains upstream and unmerged; GitHub review submission was blocked by repository integration permissions. Proposed weights/cap require owner/team approval and real-wardrobe sensitivity evaluation before being called final.
- No real user preference/season scores are supplied by the M4 gap analysis itself. They remain null unless an explicit evidence mapping is provided.
- Product catalog matching is out of scope for this contract implementation.
- M5 dataset/cache/model evaluation blockers documented in `reports/m5/hayat_evaluation.md` remain; this handoff does not turn exploratory M2 results into accepted model metrics.
