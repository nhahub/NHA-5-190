# Wardrobe Utility Score (WUS)

Owner: Hana. Hand-off to: Hayat and the integration team. Version: config `0.1.0` (proposed).

## Purpose
WUS answers one question: **how much does adding this item improve the user's wardrobe?**
Higher is better. `0` means nothing gained; below `0` means the redundancy penalty is bigger than the benefit. An addition "improves" the wardrobe when `WUS > min_wus` (default `0`, i.e. net positive).

```
WUS(x) = w_n*delta_n + w_c*avg_ocs + w_p*preference + w_se*season - w_r*redundancy
```

## Components (each scaled to 0..1 before use)
| Component | Meaning | Where it comes from | Scaling |
|---|---|---|---|
| `delta_n` (ΔN) | New outfits the item makes possible with what the user owns | `new_outfits` count from Omar's gap analysis | `min(new_outfits, cap) / cap`, `cap = 20` |
| `avg_ocs` | Average OCS of those new outfits | M3 (mean OCS), already 0..1 | none |
| `preference` | How well the item matches the user's taste | Personalization signal, 0..1 | none |
| `season` | How well it fits the current season | Season signal, 0..1 | none |
| `redundancy` | How much it duplicates something already owned (1 = a copy) | e.g. highest similarity to an owned item, 0..1 | none |

If `new_outfits = 0`, `avg_ocs` is set to `0` (nothing new, so no compatibility value). This is a definition, not a guess.

## Weights (in `configs/m4/wus.json`)
| Weight | Default | Why |
|---|---|---|
| `delta_n` | 0.30 | Core value: more usable outfits |
| `avg_ocs` | 0.30 | Core value: the new outfits should also be good |
| `preference` | 0.20 | Context, matters less than outfit value |
| `season` | 0.20 | Context |
| `redundancy` | 0.25 | Moderate penalty |

The four positive weights must sum to 1 and the redundancy weight must be at most 1 (checked on load). Then **WUS is between `-w_r` and `1`**.
These are proposed starting values, not tuned: there is no data to tune them on. Final values are a team decision.

## Missing or invalid signals
- A missing signal is **never turned into 0**. It is dropped and listed in `missing` (`unavailable`).
- A value outside 0..1, NaN, or a negative count is also dropped and listed (`invalid`).
- Positive weights are re-spread over the signals that remain, so they still sum to 1. A missing `redundancy` just removes the penalty.
- Any missing signal makes `status: partial`; all present is `complete`. A partial score is less comparable, so check `status`.
- No usable positive signal at all: `wus: null`, `status: unscorable` (listed separately, never ranked).

## Output (`rank_candidates`)
```
config_version, weights
ranked:     [{rank, candidate_id, wus, improves, status, components, contributions, missing}]
unscorable: [{candidate_id, wus: null, status, missing, ...}]
```
`contributions` are the signed per-component parts and add up to `wus`, which is what makes a score explainable. Ranking is by WUS, then `candidate_id`, so it is deterministic.

The integration adapter maps Omar’s gap-analysis records to the scorer. The scorer expects a candidate ID and accepts missing values for the scoring inputs. Season comes from an explicit season score. Aggregate context is retained separately. Preference and season remain null when their inputs are unavailable.

## Commands
```bash
pytest tests/test_wus.py
python scripts/run_wus_example.py   # scores docs/m4/sample/candidates.json, writes docs/m4/example_output.json
```

## Example (default weights, hand-made candidates)
| Rank | Candidate | WUS | Status | Reading |
|---|---|---|---|---|
| 1 | white_sneakers | +0.779 | complete | many new outfits, good OCS, low redundancy |
| 2 | linen_shirt_no_season | +0.572 | partial | season unavailable, dropped and re-spread |
| 3 | cozy_cardigan | +0.555 | complete | liked and in season, but few new outfits |
| 4 | denim_jacket | +0.454 | complete | moderate everywhere |
| 5 | black_tee_again | -0.130 | complete | enables 0 new outfits, a copy: does not improve |
| - | unknown_item | null | unscorable | no signals |

## Sensitivity
Each weight was multiplied by 0.5 and 1.5 (positive weights re-normalised) and the candidates re-ranked:
- The **top item and the redundant item stay first and last** in every run.
- Only the **close middle pair (linen_shirt 0.572 vs cozy_cardigan 0.555)** swaps. It swaps when `delta_n` or `avg_ocs` is halved, or `preference` or `season` is raised by 50%.
- Even at 0x and 3x, the first and last places did not change.

## Assumptions and limitations
1. Defaults are not tuned, and the sample candidates are hand-made, so the sensitivity result only shows the behaviour of the formula, not real wardrobes. The examples use synthetic preference and season values.
2. `season` (and formality) are `null` in the M1/M2 item contract, so `season` will often be missing in practice and many scores will be `partial`.
3. `delta_n` uses a fixed cap of 20, so it does not depend on the other candidates, but 20 is a guess to adjust once real counts are known.
4. How `preference` and `redundancy` are computed is outside this task; WUS only combines them.
5. Partial scores are re-spread, not imputed, which can make them look better or worse than complete ones. Compare by `status`.
6. `min_wus = 0` only means net positive; a stricter threshold is a team decision, not set here.
