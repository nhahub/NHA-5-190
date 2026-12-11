# Error Analysis and Limitations

**Project:** WARDIQ / NHA-5-190
**Task:** Perform error analysis and document limitations
**Prepared by:** Hana
**Status:** Evidence-based analysis of the artifacts currently available in the repository

---

## 1. Purpose and Scope

This report reviews the available evaluation artifacts for the WARDIQ pipeline, identifies observed error patterns, and documents limitations that affect how confidently the current results can be interpreted.

The analysis is limited to evidence recorded in the repository. It does not claim that components have been evaluated on a common dataset when they have not, and it does not treat synthetic scenarios, proxy labels, or small diagnostic samples as proof of real-user performance.

## 2. Visual Recognition: ResNet Classification

### 2.1 Observed performance

The ResNet Fashion-MNIST evaluation reports the following validation results on 6,000 examples:

| Model | Accuracy | Macro-F1 |
|---|---:|---:|
| Baseline | 83.47% | 0.8331 |
| Fine-tuned ResNet | 89.93% | 0.9002 |

The fine-tuned model improves both reported metrics. The class-level results also show improvement across all ten classes, although Shirt remains a comparatively difficult class, with an F1-score of 0.7378.

### 2.2 Error patterns

The recorded confusion counts show recurring confusion between visually similar clothing classes:

- Shirt was predicted as T-shirt/top 101 times by the baseline and 49 times by the fine-tuned model.
- Shirt was predicted as Coat 87 times by the baseline and 39 times by the fine-tuned model.
- Pullover was confused with Coat 71 times by the baseline and 48 times by the fine-tuned model.
- The fine-tuned model still shows some confusion in the reverse direction, including T-shirt/top to Shirt (72) and Coat to Shirt (47).

These patterns suggest that visually similar garment silhouettes and overlapping class appearance remain challenging. The confusion matrix identifies where mistakes occur, but it does not establish the cause of each individual prediction.

### 2.3 Limitations

- These results are from Fashion-MNIST, not from a representative real-garment evaluation.
- The validation metrics should not be interpreted as expected performance on user-uploaded wardrobe photographs.
- The available confusion matrix supports class-level error analysis, but does not provide explanations for individual errors.
- A separate real-garment test set and consistent evaluation protocol are needed before making claims about deployment performance.

## 3. Visual Recognition: CLIP Zero-Shot Classification

### 3.1 Observed performance

The available CLIP zero-shot diagnostic contains 18 garment examples:

- 12 correct predictions
- 6 incorrect predictions
- Accuracy: 66.7%
- Macro-F1: 0.599
- 8 of the 11 taxonomy categories are represented

All six recorded errors occur in the Fashionpedia examples; none of the five Polyvore examples is recorded as incorrect. Given the small sample, this difference should not be treated as evidence that performance is reliably better on Polyvore.

### 3.2 Error patterns

The recorded incorrect predictions include:

- Footwear predicted as `accessory_other` (two cases)
- `accessory_other` predicted as headwear
- Top predicted as `accessory_other`
- Outerwear predicted as eyewear
- Jewellery predicted as bottom

Some examples may contain more than one visible item or ambiguous crops. However, the available review does not establish that crop composition caused any specific error. Approximate mappings between source labels and the project taxonomy may also affect interpretation.

### 3.3 Limitations

- The sample contains only 18 examples and does not cover all taxonomy categories.
- The result is diagnostic rather than a robust estimate of generalization.
- Some source labels require approximate mapping to the project's taxonomy.
- The examples do not provide enough evidence to attribute errors to a single cause, such as crop quality, visual ambiguity, or prompt wording.
- A larger, stratified, manually reviewed evaluation set is required.

## 4. Attribute Prediction

The attribute documentation describes a provisional vocabulary of 35 labels, but the available handoff does not establish a trained attribute-prediction model with a checkpoint, decision thresholds, or empirical evaluation metrics.

The reviewed Fashionpedia validation annotations contain:

- 46 validation annotations
- 87 positive label positions
- 1,523 unknown or masked positions
- 0 known negative positions
- 0 training-supported labels in the reviewed handoff

Unknown or masked labels must not be treated as negative examples. With no known negatives and no training-supported labels in this handoff, conventional precision, recall, and F1 evaluation cannot be meaningfully established from these records.

**Limitation:** Attribute prediction should be considered an incomplete evaluation area until a suitable training/evaluation dataset, trained model, and explicit treatment of unknown labels are available.

## 5. Color Extraction

### 5.1 Available sample review

The color sample review covers 56 input rows:

- 18 successful palette extractions
- 38 exclusions
- 0 extraction failures

The successful sample includes 13 Fashionpedia crops and 5 Polyvore product photos.

### 5.2 Observed limitations

The qualitative review identifies possible contamination from:

- Background pixels
- Skin or other non-garment regions
- Images or crops containing multiple garments
- Bounding boxes that include accessories or unrelated objects
- Product-photo backgrounds

All 18 successful sample outputs are marked as having possible background contamination. This means that successful numerical extraction does not necessarily mean the extracted palette represents only the garment.

**Limitation:** The current checks demonstrate that palette values can be extracted for the reviewed examples, but semantic garment isolation remains uncertain. Better garment segmentation or tighter reviewed crops, followed by a larger human-reviewed sample, would improve confidence.

## 6. CLIP Embedding and Retrieval Diagnostics

### 6.1 Available diagnostic

The retrieval diagnostic records 23 embeddings:

- 18 real-garment examples: 13 Fashionpedia and 5 Polyvore
- 5 Fashion-MNIST smoke-test examples

For 18 queries, three neighbors were inspected per query, giving 54 query-neighbor pairs. The reported cosine similarity statistics are:

| Measure | Value |
|---|---:|
| Mean cosine similarity | 0.7742 |
| Minimum | 0.5522 |
| Maximum | 0.9106 |
| Same raw category label | 5 / 54 (9.3%) |

### 6.2 Interpretation and limitations

These values are descriptive diagnostics, not retrieval precision, recall, or accuracy. Raw category labels are not necessarily aligned to one shared taxonomy, and no human relevance judgments are available.

The examples also show that high cosine similarity does not guarantee a category match; visually related but categorically different items can appear among the nearest neighbors.

Further evaluation should use a clearly defined retrieval relevance criterion, a larger candidate collection, and human judgments or reliable shared labels. Fashion-MNIST smoke-test examples should be reported separately from real-garment examples.

## 7. Compatibility Prediction: Rule Baseline vs. Logistic Regression

The M3 evaluation protocol defines a paired comparison between the rule baseline and Logistic Regression, but the protocol explicitly records that the comparison has no result yet. A completed paired comparison requires feature exports and predictions for the same validation rows.

The Logistic Regression handoff reports the following metrics on 67,869 validation pairs:

| Metric | Reported value |
|---|---:|
| ROC-AUC | 0.6628 |
| Precision | 0.5266 |
| Recall | 0.9361 |
| F1-score | 0.6740 |
| Threshold | 0.3168 |
| Brier score | 0.2295 |

These are handoff-reported metrics and must not be presented as the result of the missing paired rule-versus-Logistic-Regression comparison. They are also not evidence of calibrated probabilities without a calibration analysis.

Additional limitations documented in the protocol:

- Labels are proxy labels based on source-outfit co-occurrence and category-preserving replacement negatives, rather than direct human compatibility judgments.
- Near-duplicate leakage has not been ruled out.
- The rule baseline is a hand-set heuristic, not a probability model.
- No numeric acceptance target is specified.
- The test split must not be used for tuning.

**Conclusion for M3:** The available evidence is insufficient to state which method performs better in the intended paired comparison. The comparison should remain marked as pending until both methods are evaluated on the same rows under the documented protocol.

## 8. Personalized Reranking

The M4 reranker combines outfit compatibility, preference, and context scores:

`FinalScore = alpha * OCS + beta * Pref + gamma * Context`

The documented default weights are 0.6, 0.3, and 0.1 respectively.

### Observed limitations

- The weights are hand-set defaults and have not been tuned using held-out user feedback.
- The available scenarios are synthetic; they do not establish performance with real users.
- Rank changes, Spearman correlation, and top-k overlap describe how rankings change, not whether the new rankings are better.
- There are no held-out relevance labels or a validated candidate universe for computing meaningful ranking-quality metrics such as NDCG or Precision@K.
- Preference and context information may be missing for some outfits. Scores with different available components may not be directly comparable.

**Recommended follow-up:** Evaluate the reranker on a held-out set with explicit relevance judgments or user feedback, compare it against the original ordering, and tune weights only on development data.

## 9. Wardrobe Utility Score (WUS)

The WUS documentation describes a score combining factors such as change in novelty, average outfit compatibility, preference, season, and redundancy.

### Observed limitations

- The weights are proposed values rather than empirically tuned parameters.
- The cap of 20 for the novelty-change term is explicitly a guess.
- The documented sensitivity exercise uses hand-made sample candidates.
- The top and bottom candidates remain stable in the sample, while a close middle pair can swap under some weight changes.
- Some inputs, especially season, may be missing.
- Partial scores may not be directly comparable with complete scores.
- Real wardrobe data has not been used to establish user-facing utility.

**Recommended follow-up:** Validate WUS with representative wardrobe data and user judgments, report the impact of missing components, and perform sensitivity analysis on a held-out development set before treating the weights as established.

## 10. Cross-Component and Reproducibility Risks

The reproducibility audit identifies several issues relevant to interpreting the overall system:

1. **Image near-duplicate leakage:** Dataset checks report no duplicate IDs, missing assignments, or group leakage in the checked records, but image-level near-duplicate leakage has not been verified.
2. **Polyvore feature cache:** The first audit found producer hash mismatches in the active checkout. The recovered original scripts matched the recorded hashes, and the archived verifier validated all 14,657 validation cache records. Approval and separate train/test feature artifacts are still pending.
3. **Integrated evaluation:** Component-level artifacts do not, by themselves, demonstrate a complete end-to-end evaluation on real users or a common held-out population.
4. **Test environment:** An earlier preparation environment could not collect the full suite. A later run at main revision `69ca731` passed 344 tests, 38 subtests, and six supplementary M2 tests.

These issues should be tracked separately from model prediction errors because they affect reproducibility and confidence in the evaluation pipeline.

## 11. Recommended Next Steps

Prioritize the following work:

1. **Complete missing paired evaluations.** Run the M3 rule baseline and Logistic Regression on exactly the same validation rows and publish the paired results.
2. **Expand and stratify visual evaluation.** Include more real-garment images across all taxonomy categories, with manual review of labels and crops.
3. **Separate diagnostic and benchmark results.** Keep Fashion-MNIST smoke tests, small CLIP diagnostics, and real-garment evaluations clearly distinguished.
4. **Improve garment isolation for color extraction.** Review segmentation/crop quality and measure how often non-garment pixels affect the palette.
5. **Complete attribute-model evidence.** Provide a trained checkpoint, supported labels, thresholds, and an evaluation protocol that correctly handles unknown annotations.
6. **Validate retrieval with relevance judgments.** Use a larger candidate set and human-judged relevance rather than raw cosine similarity alone.
7. **Evaluate reranking and WUS with real feedback.** Use held-out users or explicit relevance judgments and report ranking-quality metrics where the data supports them.
8. **Resolve reproducibility issues.** Rebuild or version-match the Polyvore cache and verify image-level near-duplicate handling.
9. **Run the full test suite in a documented environment.** Record dependency versions and distinguish focused test success from full-suite completion.

## 12. Overall Conclusion

The available artifacts show useful component-level progress: the fine-tuned ResNet improves on its Fashion-MNIST baseline, and the CLIP, color, and retrieval diagnostics expose concrete areas requiring further review. They also show important evidence gaps.

In particular, the small CLIP sample is not a reliable estimate of generalization; attribute prediction lacks a complete trained-model evaluation; color extraction may include non-garment pixels; retrieval similarity is not a relevance metric; the paired M3 comparison remains pending; and M4 reranking/WUS are supported mainly by synthetic or hand-made scenarios rather than real-user validation.

Accordingly, the current evidence supports documenting observed errors and limitations, but it does **not** support claiming that the complete WARDIQ pipeline has been validated end to end with real users.

---

## 13. Source Artifacts Reviewed

- `docs/m5/ziad_cv_evaluation.md`
- `docs/m2/clip_zero_shot_error_analysis.md`
- `docs/m2/clip_retrieval_diagnostic.md`
- `docs/m2/attributes.md`
- `docs/m2/color_sample_review.md`
- `docs/m3/evaluation_protocol.md`
- `docs/m4/rerank.md`
- `docs/m4/wus.md`
- `reports/m5/reproducibility_audit.md`
- `reports/m5/hayat_evaluation.md`

---

## 14. Cross-Check Against the M5 Final Report and End-to-End Demo (PR #41)

A cross-check was performed against Omar's M5 final report and the committed end-to-end demonstration notebook in PR #41.

### 14.1 Color Extraction: Evidence Discrepancy

The final report describes a separate 56-row sample verification with:
- 18 valid palettes (13 Fashionpedia and 5 Polyvore).
- 38 eligibility or mask exclusions.
- 0 execution errors.

However, the committed end-to-end notebook reports:
- 56 garment sample rows.
- 0 usable derivatives and 56 excluded rows.
- Dataset breakdown: `unknown: 56`.
- 0 frozen M2 item examples loaded.

These outputs are not directly interchangeable because they come from different verification paths. The notebook does not reproduce the successful sample-verification result. The discrepancy remains unresolved until the manifest paths, source metadata, masks, and frozen example files are reconciled.

**Limitation:** The end-to-end demo does not currently demonstrate successful loading of the frozen garment representations or usable color derivatives.

### 14.2 Product-Matching Handoff

The end-to-end notebook executes the wardrobe-gap, WUS scoring, product-matching construction, and Draft 2020-12 validation flow.

Its recorded output is:

`Validated Draft 2020-12 Product-Matching Records (0 emitted)`

This means the demonstration produced no product-matching records to inspect. It does not establish that the schema validator failed; rather, there were no emitted records in this run.

**Limitation:** Successful record generation and validation with representative non-empty inputs remain to be demonstrated.

### 14.3 Integration Test Evidence

Omar's final report records 131 passing focused integration tests plus 32 subtests for the integrated pipeline.

This is reported evidence from the M5 handoff, not a test execution performed as part of this error-analysis change. The same report distinguishes focused test success from full pytest collection, which remains affected by environment dependencies and a scripts namespace issue.

### 14.4 Acceptance and Remaining Blockers

The final report identifies the following acceptance boundaries:
- The verified Polyvore validation cache still requires approval. Confirm the separate train/test artifacts and record the inputs used in the integrated run.
- Context and WUS weights remain provisional and require empirical validation or approval.
- Upstream context and preference producers require validation before real-world signals can be treated as reliable.
- Dataset-backed end-to-end acceptance and real-user evaluation remain incomplete.

### 14.5 Overall Interpretation

The M5 report demonstrates substantial integration and component-level verification, but the committed notebook exposes reproducibility and data-loading gaps that must remain visible in the final assessment.

The 18-palette sample verification must not be presented as a successful reproduction by the notebook. Likewise, schema validation must not be described as successful product-matching output when zero records were emitted.

These findings should be resolved before claiming complete dataset-backed end-to-end acceptance.

**Reference:** `WARDIQ_DOCUMENTATION.md`, `notebooks/wardiq_m5_demo.ipynb`, PR #41.
