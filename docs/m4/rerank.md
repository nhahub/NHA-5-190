# M4 personalized re-ranking

**Status:** implemented and tested on synthetic scenarios. Real inputs are still pending: the
context scores (Ziad) are not in the repository yet, and there is no real user feedback. Nothing
below is a result on real users.

## What it does

It takes the valid outfits that M3 ranked, adds a user preference score and a context score to each
outfit, and orders them again with

```text
FinalScore = alpha x OCS + beta x Pref + gamma x Context
```

Every M3 outfit appears in the output, and the original M3 record is kept inside each result.

## Interface

| | |
|---|---|
| In: M3 outfits | `RankedOutfit` records (`outfit_id`, `ocs`, `rank`, `structurally_valid`, ...) |
| In: preference | Preference score records from [the preference module](preferences.md), matched by outfit ID; `preferences_from_scores` reads them |
| In: context | One 0-to-1 score per outfit ID plus a `context_ref` label. Producer: Ziad; the format is a proposal until agreed |
| Out | `PersonalizedOutfit` (shared contract): `original`, `profile_version`, `context_ref`, `preference_score`, `context_score`, `final_score`, `new_rank`, `config_ref` |

`rerank(outfits, preferences, context, profile_version, context_ref, config)` in
`src/wardiq/personalization/rerank.py`. Each `final_score` can be recomputed from the fields in its
own record and the weights named by `config_ref`.

## Weights

Set in `configs/m4/rerank_v1.json`. They must be non-negative and sum to 1, and alpha must be above 0.

| Weight | Default | Meaning |
|---|---|---|
| alpha | 0.6 | M3 compatibility (OCS). The anchor: the outfit must still work as an outfit. |
| beta | 0.3 | User preference. Moves an outfit up or down, but cannot override a large OCS gap alone. |
| gamma | 0.1 | Context. A small adjustment until the context scores are validated. |

The defaults are hand-set starting values, not tuned. Choosing the final weights is a team decision.
All three components must be between 0 and 1; a value outside that range is an error, never clipped.

## Missing inputs

- A missing preference or context score is **left out** and the remaining weights are renormalised.
  It is never replaced by 0 or by a neutral value.
- With neither, the final score is exactly the OCS, so the order is exactly the M3 order.
- A candidate is never dropped. One without an OCS, or not structurally valid, is carried through
  with `final_score` and `new_rank` empty, after the re-ranked ones.
- Ties are broken by the M3 rank, then by `outfit_id`, so the result is the same on every run.

## Generic versus personalized (synthetic scenarios)

`python -m wardiq.personalization.rerank docs/m4/examples/rerank_scenarios.json` re-ranks six
synthetic outfits for five synthetic users. A run twice gives identical output.

| User | New order (M3 order was o1 to o6) | Outfits moved | Spearman vs M3 | Top-3 overlap |
|---|---|---|---|---|
| likes_red | o6, o5, o4, o2, o1, o3 | 6 | -0.83 | 0.00 |
| likes_black | o1, o3, o2, o4, o5, o6 | 2 | 0.94 | 1.00 |
| cold_start (no feedback) | o1, o2, o3, o4, o5, o6 | 0 | 1.00 | 1.00 |
| rainy_day_only (context only) | o1, o2, o4, o3, o5, o6 | 2 | 0.94 | 0.67 |
| likes_red_partial_context | o5, o6, o4, o2, o1, o3 | 6 | -0.77 | 0.00 |

What moved, and why:

- **likes_red:** o6 (OCS 0.65) rises from 6th to 1st because its red top and shoes are liked
  (preference 1.0); o1 (OCS 0.90) falls from 1st to 5th because its black items are disliked
  (preference 0.0, final 0.60).
- **likes_black:** almost nothing changes. M3's top outfits are already black. o3 and o2 swap
  because o3's items are all liked (1.0) and o2's are partly liked (0.83).
- **cold_start:** nothing changes. No feedback gives no preference, so the order falls back to M3.
- **rainy_day_only:** o4 (OCS 0.75) rises above o3 (OCS 0.80) because its context score is 0.9
  against 0.4.
- **likes_red_partial_context:** o5 has a context score and moves to 1st. The other outfits have
  none, so their scores use fewer components (see limitations).

Metrics: the number of outfits that moved, mean absolute rank change, Spearman correlation with the
M3 order, and top-K overlap. They measure *how much* personalization changes the ranking. They do
**not** measure whether the change is better.

## Why there is no precision or NDCG

Those need relevance labels (which outfits the user actually wants). There are none, and defining
relevance from the same feedback the preference score uses would be circular. A real evaluation
needs held-out feedback from real users.

## Run and test

```text
python -m wardiq.personalization.rerank docs/m4/examples/rerank_scenarios.json
python -m pytest tests/test_rerank.py
```

The scenario file is synthetic (`"synthetic": true`). The tests check missing inputs, that no
candidate is dropped, determinism and independence from input order, the contract shape, and that
every final score can be recomputed.

## Limitations

- Synthetic data only. No real users, no real context scores.
- Preference scores come from the preference baseline. With only likes, every item of a liked
  category gets the same score (colors without evidence are ignored), so the scenarios also include
  dislikes.
- If preference or context exists for some outfits and not others, their final scores are built
  from different components and are not strictly comparable. The record shows which scores are
  present. A real run should report how many outfits lack each.
- Weights are not tuned and the effect of changing them has not been studied.
- Only 6 candidates per user, so the ranking metrics are coarse.

## Handoff requirements

- Ziad: the context score format above (one 0-to-1 value per outfit, plus a `context_ref`), or a
  change request.
- Eyad: confirm that preference scores keyed by outfit ID are the intended input.
- Team: approve the weights, and say which M3 outfits count as valid candidates.
- Downstream (gap analysis, utility score): consume `new_rank`, `final_score` and the original M3
  record from the same `PersonalizedOutfit`.
