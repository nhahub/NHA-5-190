# M5 final evaluation evidence and acceptance

Owner: Ziad Nasser. Reviewed baseline: `d1340c8`, including Asmaa’s PR #38 and Hana’s PR #39. This companion report covers the five evaluation areas requested in Notion. The dataset-backed integrated acceptance run is pending.

| Area | Evidence available | What it establishes |
|---|---|---|
| Clothing classification | Fine-tuned ResNet-50: 89.93% accuracy and 0.9002 macro-F1 on 6,000 Fashion-MNIST validation images. Baseline: 83.47% and 0.8331. | Improvement on the shared Fashion-MNIST validation split. CLIP’s 12/18 correct on real-garment samples is exploratory and uses a different population. See [CV evaluation](ziad_cv_evaluation.md) and [M2 evidence](../../reports/m5/hayat_evaluation.md). |
| Compatibility | LR handoff reports 0.6628 ROC-AUC and 0.6740 F1 on 67,869 validation pairs at threshold 0.3168. | Previously reported validation result. The threshold was selected on validation. Matched rule/LR comparison and reloaded-model equivalence are pending. See [compatibility protocol](../m3/evaluation_protocol.md) and [LR handoff](../../M3_LOGISTIC_REGRESSION_HANDOFF.md). |
| Ranking | Replayed the six-candidate scenarios. The cold-start rank was identical. The red-preference scenario moved all six outfits and changed the top result. | The ranking responds to available signals. Top-K overlap here measures order changes. A relevance-labelled candidate universe is needed for NDCG or Precision@K. |
| Personalization and context | Five synthetic scenarios replayed below, including missing context and cold start. | Controlled behavior. Real-user recommendation quality remains unevaluated. See [Asmaa’s validation](../../reports/m5_validation/validation_report_verified.md). |
| Wardrobe utility | Replayed the five scorable and one unscorable synthetic additions. White sneakers ranked first at 0.7790, and the redundant black tee scored −0.1300. Of 10 weight perturbations, four changed order and zero changed the top item. | Proposed WUS configuration 0.1.0 behaves as expected on this fixture. Real-wardrobe utility and weight approval are pending. See [Hana’s WUS report](../m4/wus.md). |

## Controlled ranking replay

| Scenario | Outfits moved | Top-3 overlap with generic ranking | Spearman vs generic |
|---|---:|---:|---:|
| Likes red | 6 | 0/3 | −0.829 |
| Likes black | 2 | 3/3 | 0.943 |
| Cold start | 0 | 3/3 | 1.000 |
| Rainy day only | 2 | 2/3 | 0.943 |
| Likes red with partial context | 6 | 0/3 | −0.771 |

Reproduce from the checkout with the repository package installed:

```powershell
python -m wardiq.personalization.rerank configs/m4/rerank_scenarios.json
python scripts/run_wus_example.py
python -m pytest tests/test_compare_rule_vs_lr.py tests/test_rerank.py tests/test_context_scoring.py tests/test_gap_analysis.py tests/test_wus.py tests/test_wus_integration.py
```

The WUS example script regenerates its example output file. Use a clean checkout when reproducing it.

## Integrated evaluation acceptance

- **Pipeline input and identity.** Obtain Hayat’s runnable end-to-end entry point and recorded revision, configuration, checkpoint and cache identities. The [integration handoff](../integration/system_integration.md) documents component interfaces. Final run evidence still needs a trace from approved input through Top-K, reranking, and wardrobe additions.
- **Data isolation.** Match the run inputs to Eyad’s [reproducibility audit](../../reports/m5/reproducibility_audit.md). The audit checked split membership and pair replay hashes. The recovered producer scripts and all 14,657 validation cache records passed checksum and integrity checks. Confirm that the integrated run uses the audited cache, identify the separate train and test artifacts, and verify which data were used for fitting or tuning before using held-out labels.
- **Paired comparison.** Run the rule and learned model on identical approved validation pairs, report scoring coverage and exclusions, and confirm checkpoint reload equivalence. Select settings on validation. Keep final test evidence separate.
- **Run record.** Report run ID, source and artifact hashes, populations, denominators, exclusions, metrics, and limitations. Include cold-start and missing-evidence behavior, scored and unscorable utility outputs, and failure cases. Leave metrics unavailable when labels or validated evidence are missing.

Repository tests and the synthetic replays verify implementation behavior. The final dataset-backed M5 acceptance remains open until the recorded end-to-end run is available.
